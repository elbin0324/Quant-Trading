"""Read-only replay of Model 6B from private scored offers and original paths.

DuckDB only reads the Parquet inputs. Selection and ledger checks use the
standard library. Forecast fitting and the underlying tape are not replayed.
"""

import argparse
import csv
import gzip
from collections import deque
from dataclasses import dataclass
from itertools import groupby, product
from math import ceil, isfinite
from pathlib import Path

from quant.m6_verify import EV, EXECUTION, PERIODS, PLANS, SCENARIOS, START, attempt, check

META = "date s level price lo hi mark d atr pts quality".split()
PATH = ["side", "exit_s", "reason", *EXECUTION]
FIELDS = META + PATH + "policy scenario plan trigger_mark score risk cost net balance".split()


def rows(db, filename, columns, sort=False):
    fields = ",".join('CAST("date" AS VARCHAR)' if k == "date" else f'"{k}"' for k in columns)
    order = " ORDER BY date, s" if sort else ""
    db.execute(f"SELECT {fields} FROM read_parquet(?){order}", [str(filename)])
    while block := db.fetchmany(512):
        yield from block


def index(db, filename, fields):
    lookup = {}
    for day, s, plan, trigger, *values in rows(
        db, filename, ["date", "s", "plan", "trigger", *fields]
    ):
        key = (day, s, plan, trigger)
        check(key not in lookup and all(isfinite(v) for v in values), f"duplicate or invalid {key}")
        lookup[key] = values
    return lookup


@dataclass(frozen=True)
class Offer:
    contact: dict
    plan: str
    trigger: int
    mark: float
    score: float
    prior: float
    risk: int  # cents before costs


def offers(db, folder, year):
    """Match every observable trigger one-to-one, including negative scores."""
    marks = index(db, folder / f"{year}-offers.parquet", ["trigger_mark"])
    scores = index(db, folder / f"{year}-scored.parquet", ["score", "prior"])
    columns = META + [f"{pre}{k}_{f}" for pre in ("", "slow_") for k in PLANS for f in PATH]
    previous = ("", -1)
    for values in rows(db, folder / f"{year}-events.parquet", columns, sort=True):
        r = dict(zip(columns, values, strict=True))
        day, s = r["date"], r["s"]
        check(day[:4] == str(year) and previous < (day, s), "contact order")
        previous = day, s
        ticks = max(12, ceil(8 * r["atr"]))
        check(0 < r["atr"] <= 10 and r["pts"] == ticks / 4, "contact risk")
        check(r["touch_trigger_s"] == s, "missing touch")
        for plan in PLANS:
            t = r[plan + "_trigger_s"]
            check(t == r["slow_" + plan + "_trigger_s"], "trigger changes with latency")
            if t is None:
                continue
            key = day, s, plan, t
            check(t >= s and t == int(t) and key in marks and key in scores, f"trigger {key}")
            (mark,) = marks.pop(key)
            score, prior = scores.pop(key)
            yield Offer(r, plan, t, mark, score, prior, ticks * 125)
    check(not marks and not scores, f"unmatched offers in {year}")


def orders(batches, policy, scenario, cash):
    """One session. Filter each simultaneous batch before ranking its positive offers."""
    fee = 622 if scenario in ("fees", "both") else 372
    prefix = "slow_" if scenario in ("delay", "both") else ""
    floor, ready, fills = cash - 30_000, 0, 0

    def value(o):
        if policy == "unshrunk":
            return o.prior + 2 * (o.score - o.prior)
        return o.score if policy == "joint" else o.prior

    def priority(o):
        return -value(o), o.contact["s"], PLANS.index(o.plan)

    for batch in batches:
        if cash < 2_000_000 or fills >= 3:
            break
        limit = min(12_000, cash - floor)
        # Contact, not trigger, must be fresh after the last release.
        feasible = (
            o for o in batch if o.contact["s"] >= ready and o.risk + fee <= limit and value(o) > 0
        )
        selected = min(feasible, key=priority, default=None)
        if selected is None:
            continue
        r, plan = selected.contact, selected.plan
        out = {k: r[k] for k in META}
        out.update({k: r[f"{prefix}{plan}_{k}"] for k in PATH})
        reason = out["reason"]
        check(out["trigger_s"] == selected.trigger and reason != "skip", "submitted order")
        cost = 0 if reason in ("cancel", "unresolved") else fee
        cents = None if reason == "unresolved" else round(out["gross"] * 100) - cost
        cash += cents or 0
        out.update(
            plan=plan,
            scenario=scenario,
            trigger_mark=selected.mark,
            risk=(selected.risk + fee) / 100,
            cost=cost / 100,
            net=None if cents is None else cents / 100,
            balance=cash / 100,
        )
        # Validate the frozen single-plan path separately from the trigger policy.
        attempt(dict.fromkeys(EV) | out | dict(policy=plan, score=None))
        yield out | dict(policy=policy, score=value(selected))
        if reason in ("gap", "cancel", "unresolved"):
            break
        fills += 1
        ready = out["exit_s"] + 300


def ledger(path, policies):
    pending = {key: deque() for key in product(policies, SCENARIOS)}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        data = csv.DictReader(handle)
        fields = data.fieldnames or []
        check(len(set(fields)) == len(fields) and set(FIELDS) <= set(fields), "ledger columns")
        for row in data:
            key = row["policy"], row["scenario"]
            check(key in pending and None not in row, "ledger group")
            pending[key].append(row)
    return pending


def compare(expected, pending):
    label = " ".join(str(expected[k]) for k in ("policy", "scenario", "date", "s", "plan"))
    check(pending, f"missing order {label}")
    actual = pending.popleft()
    for k, v in expected.items():
        field = actual[k]
        actual_value = field if isinstance(v, str) else float(field) if field else None
        check(actual_value == v, f"{label} {k}, expected {v}, found {field}")


def verify(db, folder, ledger_path, years, unshrunk=None):
    pending = ledger(ledger_path, ("joint", "prior"))
    if unshrunk:
        pending.update(ledger(unshrunk, ("unshrunk",)))
    cash = dict.fromkeys(pending, START)
    count = submitted = 0
    for year in years:
        for _, day in groupby(offers(db, folder, year), key=lambda o: o.contact["date"]):
            ordered = sorted(day, key=lambda o: o.trigger)
            count += len(ordered)
            batches = [list(g) for _, g in groupby(ordered, key=lambda o: o.trigger)]
            for key in pending:
                for expected in orders(batches, *key, cash[key]):
                    compare(expected, pending[key])
                    submitted += 1
                    cash[key] = round(100 * expected["balance"])
    check(count > 0 and not any(pending.values()), "no offers or extra ledger entries")
    return count, submitted


if __name__ == "__main__":
    import duckdb

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--unshrunk", action="store_true", help="Also verify the unshrunk diagnostic.")
    flags = cli.parse_args()
    root = Path("artifacts/model6")
    with duckdb.connect(config={"threads": 1}) as db:
        for period, (first, last) in PERIODS.items():
            ledger_path = root / f"joint-{period}.csv.gz"
            extra = root / f"unshrunk-{period}.csv.gz" if flags.unshrunk else None
            years = range(int(first), int(last) + 1)
            n, k = verify(db, Path("artifacts/m6panels"), ledger_path, years, extra)
            print(
                f"{period}  {n:,} offers, {k:,} orders matched across {12 if extra else 8} accounts."
            )
