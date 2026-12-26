"""Check the Model 6 release offline with Python 3.11+ and the matching checkout.

Verify relative to the supplied hashes, then recompute account arithmetic, monthly
bootstrap intervals and decision gates from published attempts. This cannot prove
the feed, reproduce private fits or paths, or detect an omitted signal.
"""

import argparse
import csv
import gzip
import re
from collections import Counter
from datetime import date
from functools import cache
from itertools import islice
from math import ceil, isfinite
from pathlib import Path
from statistics import median

from .m5_verify import DAYS, check, digest, read, same

ROOT = Path(__file__).resolve().parents[1]
PERIODS = {
    "development": ("2021", "2023"),
    "validation": ("2024", "2024"),
    "final": ("2025", "2026"),
}
HALVES = [f"{y}-{m}-01" for y in range(2020, 2027) for m in ("01", "07")][1:]
FITS = {f"fits/{q}.json" for q in HALVES}
FILES = {f"{part}.{ext}" for part in PERIODS for ext in ("json", "csv.gz")}
REQUIRED = FITS | FILES | {"selection.json", "report.html"}
SOURCES = {"docs/m6-plan.md"} | {f"quant/m6_{k}.py" for k in ("exit", "learn", "levels", "study")}
PLANS = ("touch", "delay", "reject", "sweep", "break", "retest")
LEARNED = ("engine", "rank", "fast", "ridge", "trees")
CONTROLS = ("cash", "shadow", "put", "strike")
POLICIES = (*LEARNED, *PLANS, *CONTROLS)
SCENARIOS = ("normal", "fees", "delay", "both")
PAIRS = ("cash-shadow", "put-strike", "engine-touch", "engine-rank", "delay-touch", "reject-touch")
TEXT = "policy scenario date level quality plan reason".split()
NUMBERS = "s price lo hi mark d atr pts side exit_s risk cost balance".split()
EV = tuple("ev_" + k for k in PLANS)
EXECUTION = "trigger_s entry_s entry exit stop target stop_trigger_s target_trigger_s gross".split()
OPTIONAL = EXECUTION + ["net", "score", *EV]
START = 3_000_000  # cents


def file_hash(root, name):
    rel = Path(name)
    check(
        name
        and rel.as_posix() == name
        and not rel.is_absolute()
        and ".." not in rel.parts
        and "\\" not in name
        and ":" not in name,
        "unsafe path",
    )
    p = root
    for part in rel.parts:
        p = p / part
        check(not p.is_symlink(), name)
    check(p.is_file(), name)
    return digest(p)


def manifest(folder):
    path = folder / "sha256.json"
    check(path.is_file() and not path.is_symlink(), "manifest path")
    hashes = read(path)
    check(
        isinstance(hashes, dict) and REQUIRED <= hashes.keys() and path.name not in hashes,
        "manifest coverage",
    )
    for name, expected in hashes.items():
        check(file_hash(folder, name) == expected, name)
    check({f"fits/{p.name}" for p in (folder / "fits").glob("*.json")} == FITS, "fit inventory")
    mirror = ROOT / "docs/m6-selection.json"
    check(mirror.read_bytes() == (folder / "selection.json").read_bytes(), "selection mirror")
    record = read(mirror)
    check(SOURCES <= record["source"].keys(), "source coverage")
    for name, expected in record["source"].items():
        check(file_hash(ROOT, name) == expected, name)
    first = {k for k in FITS if k < "fits/2025"}
    evidence = {k for k in FILES if not k.startswith("final")}
    for key, names in (("fits", first), ("files", evidence)):
        check(record[key] == {k: hashes[k] for k in names}, f"frozen {key}")
    return record


def models(folder):
    prev, n = "2020-01-01", 0
    for q in HALVES:
        fit = read(folder / f"fits/{q}.json")
        day, count = fit["trained_through"], fit["n_train"]
        check(fit["asof"] == q and day in DAYS and prev <= day < q, f"fit cutoff {q}")
        check(type(count) is int and count > n, f"training count {q}")
        check(re.fullmatch("[0-9a-f]{64}", fit["pickle_sha256"]), f"fit digest {q}")
        cal = fit["calibration"]
        if q == HALVES[0]:
            check(cal is None, "initial calibration")
            initial = count
        else:
            check(
                cal["asof"] == q
                and cal["trained_through"] == day
                and cal["n_train"] == count - initial,
                f"calibration history {q}",
            )
            check(set(cal["plans"]) == set(PLANS), "calibration plans")
            for part in cal["plans"].values():
                beta = part["beta"]
                check(len(beta) == 2 and min(beta) >= 0 and sum(beta) <= 1 + 1e-12, f"weights {q}")
        prev, n = q, count


def _indices(n):
    """NumPy PCG64 after seeding with 4017, low 32 bits first, bounded rejection."""
    state = 143655938682660149371552247560191338299
    increment = 49767466032041133804465940489275038961
    threshold = 2**32 % n
    while True:
        state = (state * 47026247687942121848144207491837523525 + increment) % 2**128
        word, k = ((state >> 64) ^ state) % 2**64, state >> 122
        value = ((word >> k) | (word << (64 - k))) % 2**64
        for part in (value % 2**32, value >> 32):
            product = part * n
            if product % 2**32 >= threshold:
                yield product >> 32


@cache
def _draws(sizes):
    stream = _indices(len(sizes))
    blocks = [bytes(islice(stream, len(sizes))) for _ in range(5000)]
    return [(b, sum(sizes[i] for i in b)) for b in blocks]


def interval(days, pnl):
    """95% interval for mean daily USD. Resample whole months including idle dates."""
    if not any(pnl.values()):
        return 0.0, 0.0
    sizes, net = Counter(), Counter()
    for day in days:
        sizes[day[:7]] += 1
        net[day[:7]] += pnl.get(day, 0)
    sums = list(net.values())
    values = sorted(sum(sums[i] for i in b) / (100 * n) for b, n in _draws(tuple(sizes.values())))
    # Linear quantiles at indexes .025 and .975 times 4,999.
    return (values[124] * 0.025 + values[125] * 0.975, values[4874] * 0.975 + values[4875] * 0.025)


def compare(stats, days, pnl, label, **fields):
    total = sum(pnl.values()) / 100
    fields.update(net=total, per_day=total / len(days))
    for k, value in fields.items():
        actual = stats[k]
        check(type(actual) is not bool and same(actual, value), f"{label} {k}")
    expected = interval(days, pnl)
    check(
        len(stats["ci"]) == 2 and all(same(x, y) for x, y in zip(stats["ci"], expected)),
        f"{label} interval",
    )


def decision(r):
    name, plan = r["policy"], r["plan"]
    values = tuple(r[k] for k in EV)
    if name in LEARNED:
        check(None not in values, "missing forecasts")
        best = max(range(2 if name == "fast" else 6), key=values.__getitem__)
        check(PLANS[best] == plan and r["score"] == values[best], "forecast choice")
        check(name in ("rank", "fast") or r["score"] > 0, "forecast threshold")
    else:
        check(plan == ("touch" if name in CONTROLS else name), "fixed plan")
        check(r["score"] is None and all(v is None for v in values), "fixed scores")
    check(r["d"] in (-1, 1) and r["side"] == r["d"] * (1 if plan in PLANS[4:] else -1), "direction")


@cache
def session(day):
    d = date.fromisoformat(day)
    friday = 15 + (4 - d.replace(day=1).weekday()) % 7
    check(day in DAYS and not (d.month % 3 == 0 and 2 <= friday - d.day <= 8), "session calendar")
    return 80100 if day < "2021-06-28" else 82800


def attempt(r):
    """Check chronology, prices and economics independent of the tape replay."""
    decision(r)
    s, end, plan, key = r["s"], r["exit_s"], r["plan"], r["scenario"]
    limit = session(r["date"])
    delay, fee = (12 if key in ("delay", "both") else 6), (622 if key in ("fees", "both") else 372)
    check(
        1200 <= s <= limit - 1845 and s % 60 >= 2 and s < end <= limit,
        "session timing",
    )
    for k in ("s", "trigger_s", "entry_s", "exit_s", "stop_trigger_s", "target_trigger_s"):
        check(r[k] is None or r[k] % 1 == 0, f"clock {k}")
    for k in ("price", "mark", "lo", "hi", "entry", "exit", "stop", "target"):
        check(r[k] is None or r[k] > 0 and r[k] % 0.25 == 0, f"price {k}")
    check(r["lo"] <= r["price"] <= r["hi"] and r["lo"] <= r["mark"] <= r["hi"], "contact")
    check(r["quality"] in ("aligned", "unverified") and r["level"], "feed")
    if r["policy"] in ("put", "strike"):
        check(r["level"] == "put_wall" and 56700 <= s < 79200 and r["d"] == -1, "put map")
    if r["policy"] in ("cash", "shadow"):
        direction = {"prior_cash_high": 1, "prior_cash_low": -1}.get(r["level"])
        check(55800 <= s < 79200 and r["d"] == direction, "cash reference")
    pts = r["pts"]
    check(0 < r["atr"] <= 10 and pts == max(3, ceil(r["atr"] * 8) / 4), "stop distance")
    check(r["risk"] == (pts * 500 + fee) / 100, "planned risk")
    trigger, start, entry = r["trigger_s"], r["entry_s"], r["entry"]
    reason, side, stop, target = r["reason"], r["side"], r["stop"], r["target"]
    crossed = r["stop_trigger_s"]
    if r["target_trigger_s"] is not None:
        check(crossed is None and target is not None, "multiple exit signals")
        crossed = r["target_trigger_s"]
    expiry = s + (960 if plan == "retest" else 240)
    if plan == "touch":
        check(trigger == s, "immediate trigger")
    elif trigger is not None:
        if plan == "delay":
            check(s + 30 <= trigger <= s + 39, "delayed trigger")
        # A held rejection or acceptance needs 18 seconds outside the band.
        # A retest needs two such holds with an observed return between them.
        minimum = {"sweep": 2, "retest": 39}.get(plan, 19)
        check(s + minimum <= trigger <= expiry, "watch trigger")
    if reason in ("skip", "cancel"):
        check(start is entry is r["exit"] is crossed is target is stop is None, "unfilled attempt")
        check(r["gross"] == r["net"] == r["cost"] == 0, "no fill cash")
        if reason == "skip":
            check(trigger is None and plan != "delay" and end <= expiry, "watch expiry")
        elif trigger is not None:
            check(trigger < end, "cancel timing")
        else:
            check(plan == "delay" or end <= expiry, "cancel after expiry")
        return
    check(
        trigger is not None
        and start is not None
        and trigger + delay <= start < trigger + delay + 10,
        "entry delay",
    )
    check(entry is not None and stop is not None and start < end, "filled order")
    if plan in PLANS[:3]:
        check(stop == entry - side * pts, "protective stop")
    elif plan == "break":
        far = r["hi"] if side == 1 else r["lo"]
        check(side * stop == max(side * far - 0.25, side * entry - pts), "break stop")
    else:
        check(side * (entry - stop) <= pts, "structural stop")
    multiple = {"sweep": 1.5, "break": 3, "retest": 2}.get(plan)
    check(target == (entry + side * ceil(multiple * pts * 4) / 4 if multiple else None), "target")
    due = s + (600 if plan in PLANS[:3] else 900 if plan == "sweep" else 1800)
    if crossed is not None:
        check(start <= crossed < min(due, end), "exit trigger")
        check(
            r["target_trigger_s"] != start and not (reason == "trail" and start == crossed),
            "entry barrier",
        )
    check((side * (entry - stop) <= 0) == (r["stop_trigger_s"] == start), "entry stop")
    if reason == "unresolved":
        check(
            end == limit and r["exit"] is r["gross"] is r["net"] is None and r["cost"] == 0,
            "unresolved",
        )
        return
    check(end < limit and r["exit"] is not None, "closed trade")
    if reason == "time":
        check(
            due <= end < due + 10 and (crossed is None or crossed + delay // 2 > due), "time exit"
        )
    elif reason != "gap":
        check(reason in ("stop", "trail", "target") and crossed is not None, "exit reason")
        check((reason == "target") == (r["target_trigger_s"] is not None), "barrier")
        check(reason != "trail" or plan == "break", "trailing stop")
        when = crossed + delay // 2
        check(when <= due and when <= end < when + 10, "exit delay")
    gross = side * (r["exit"] - entry) * 500
    check(
        r["gross"] == gross / 100 and r["cost"] == fee / 100 and r["net"] == (gross - fee) / 100,
        "trade cash",
    )


def account(rows, stats, days, label):
    balance = peak = START
    gross = costs = drawdown = wins = unresolved = gaps = 0
    previous, holds, pnl = "", [], Counter()
    for r in rows:
        day = r["date"]
        if day != previous:
            check(day > previous, "date order")
            previous, fills, ready = day, 0, 0
        check(balance >= 2_000_000 and r["s"] >= ready and fills < 3, f"availability {day}")
        check(0 < round(r["risk"] * 100) <= min(12000, 30000 + pnl[day]), f"budget {day}")
        attempt(r)
        reason = r["reason"]
        unresolved += reason == "unresolved"
        gaps += reason == "gap"
        ready = 82800
        if reason == "skip":
            ready = r["exit_s"] + 1
        elif reason not in ("cancel", "unresolved"):
            if reason != "gap":
                ready = r["exit_s"] + 300
            fills += 1
            holds.append(r["exit_s"] - r["entry_s"])
            gross += round(r["gross"] * 100)
            costs += round(r["cost"] * 100)
            cents = round(r["net"] * 100)
            wins += cents > 0
            pnl[day] += cents
            balance += cents
            peak = max(peak, balance)
            drawdown = max(drawdown, peak - balance)
        check(r["balance"] == balance / 100, f"balance {day}")
    n = len(holds)
    compare(
        stats,
        days,
        pnl,
        label,
        sessions=len(days),
        attempts=len(rows),
        n=n,
        active=len(pnl),
        gaps=gaps,
        unresolved=unresolved,
        hit=wins / n if n else None,
        hold=median(holds) if holds else None,
        drawdown=drawdown / 100,
        ending=balance / 100,
        gross=gross / 100,
        cost=costs / 100,
        frequency=n / len(days),
        per_fill=(gross - costs) / (100 * n) if n else None,
        worst_day=min(pnl[d] for d in days) / 100,
        net_without_best_day=(gross - costs - max(pnl[d] for d in days)) / 100,
    )
    return pnl


def ledger(path, days):
    groups = {(p, k): [] for p in POLICIES for k in SCENARIOS}
    calendar = set(days)
    seen = {}
    references = set()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        data = csv.DictReader(f)
        fields = TEXT + NUMBERS + OPTIONAL
        check(
            data.fieldnames
            and len(data.fieldnames) == len(fields)
            and set(data.fieldnames) == set(fields),
            "ledger columns",
        )
        for row in data:
            p, k, day = row["policy"], row["scenario"], row["date"]
            check(None not in row and day in calendar and (p, k) in groups, "ledger scope")
            if p in CONTROLS:
                ref = (day, p, k, row["level"])
                check(ref not in references, "duplicate reference")
                references.add(ref)
            for field in NUMBERS + OPTIONAL:
                v = row[field]
                if v == "" and field in OPTIONAL:
                    row[field] = None
                else:
                    row[field] = float(v)
                    check(isfinite(row[field]), field)
            # Shared decisions and executions must not change with policy or fees.
            identity = (day, row["s"], p if p in CONTROLS else "main")
            contact = tuple(
                row[key] for key in ("level", "quality", "price", "mark", "lo", "hi", "atr", "d")
            )
            check(seen.setdefault(identity, contact) == contact, "different contact")
            if p in LEARNED:
                key = (*identity, p if p in ("ridge", "trees") else "calibrated")
                forecasts = tuple(row[x] for x in EV)
                check(seen.setdefault(key, forecasts) == forecasts, "different forecasts")
            key = (*identity, row["plan"], k in ("delay", "both"))
            path_values = tuple(row[x] for x in ("reason", "exit_s", *EXECUTION))
            check(seen.setdefault(key, path_values) == path_values, "different path")
            groups[p, k].append(row)
    return groups


def stage(root, period):
    first, last = PERIODS[period]
    days = sorted(d for d in DAYS if first <= d[:4] <= last)
    report = read(root / f"{period}.json")
    check(days == report["days"], f"{period} calendar")
    table, pairs = report["table"], report["paired"]
    check(set(table) == set(POLICIES) and set(PAIRS) <= pairs.keys(), f"{period} policies")
    runs = ledger(root / f"{period}.csv.gz", days)
    normal = {}
    for policy, by_scenario in table.items():
        check(set(by_scenario) == set(SCENARIOS), f"{policy} scenarios")
        for name, stats in by_scenario.items():
            pnl = account(runs[policy, name], stats, days, f"{period} {policy} {name}")
            if name == "normal":
                normal[policy] = pnl
    for pair in PAIRS:
        left, right = pair.split("-")
        delta = {d: normal[left][d] - normal[right][d] for d in days}
        compare(pairs[pair], days, delta, pair)
    return report, normal["engine"]


def gates(record, dev, val, final, pnl):
    a, b, c = (x["table"]["engine"] for x in (dev, val, final))
    qualified = (
        a["normal"]["n"] >= 150
        and b["normal"]["n"] >= 50
        and min(a["normal"]["net"], b["normal"]["net"]) > 0
        and a["both"]["net"] + b["both"]["net"] > 0
        and all(v["unresolved"] == 0 for table in (a, b) for v in table.values())
    )
    check(record["qualified"] is qualified, "qualification")
    main = c["normal"]
    passed = (
        qualified
        and main["n"] >= 100
        and main["drawdown"] < 3000
        and main["ci"][0] > 0
        and all(v["net"] > 0 and v["unresolved"] == 0 for v in c.values())
        and all(sum(net for d, net in pnl.items() if d.startswith(y)) > 0 for y in ("2025", "2026"))
        and final["paired"]["engine-touch"]["ci"][0] > 0
    )
    check(final["passed"] is passed, "final verdict")
    return main


def verify(folder):
    root = Path(folder)
    record = manifest(root)
    models(root)
    dev, _ = stage(root, "development")
    val, _ = stage(root, "validation")
    final, net = stage(root, "final")
    return gates(record, dev, val, final, net)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model6"))
    try:
        result = verify(cli.parse_args().folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, csv.Error) as exc:
        cli.error(str(exc))
    print(
        "Verified release hashes, fit cutoffs, all account ledgers, monthly intervals and verdict."
    )
    print(f"Final engine closed {result['n']} trades for USD {result['net']:,.2f} net.")
    print("Private market data, model fitting and signal generation were not reproduced.")
