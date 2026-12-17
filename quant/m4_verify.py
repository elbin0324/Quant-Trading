"""Audit Model 4 release files and normal-cost ledgers offline.

Requires the matching source checkout. Hashes detect changes relative to the
supplied manifest, not authorship. Without the research tapes and action panels
we cannot verify the action digest, refit, replay signals and fills, or reproduce
the stress simulations and bootstrap intervals.
"""

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date
from itertools import groupby
from math import isclose, isfinite
from pathlib import Path
from statistics import median

from .m4_freeze import MODULES, digest

POLICIES = ("blend", "learned", "analogs", "agree", "opening", "raw", "chart", "clock", "revision")
HALVES = [f"{y}-{m}-01" for y in range(2021, 2027) for m in ("01", "07")]
VERSIONS = {
    "analogs": "mes-conditional-payoffs-1",
    "chart": "mes-conditional-net-4",
    "learned": "mes-conditional-net-4",
}
FITS = {f"fits/{q}-{name}.json" for q in HALVES for name in VERSIONS}
REQUIRED = FITS | {
    "development.csv",
    "validation.json",
    "selection.json",
    "final.csv",
    "final.json",
}
NUMBERS = (
    "s side mark stop target horizon risk entry_s entry exit_s exit gross score cost net balance"
)
START = 30_000
FEE = 3.72


def check(ok, where):
    if not ok:
        raise ValueError(f"Verification failed at {where}")


def read(path):
    return json.loads(path.read_bytes())


def manifest(root):
    path = root / "sha256.json"
    check(not path.is_symlink() and not (root / "fits").is_symlink(), "manifest path")
    hashes = read(path)
    check(isinstance(hashes, dict) and REQUIRED <= hashes.keys(), "manifest coverage")
    for name, expected in hashes.items():
        # Additional dashboard assets are hashed only. Ignore unlisted local caches.
        check(name in FITS or (name and Path(name).name == name and name != ".."), "unsafe path")
        path = root / name
        check(not path.is_symlink() and path.is_file(), name)
        with path.open("rb") as f:
            check(hashlib.file_digest(f, "sha256").hexdigest() == expected, name)
    return hashes


def frozen(root, hashes, decision):
    source = Path(__file__).resolve().parent
    mirror = source.parent / "docs" / "m4-selection.json"
    check(mirror.read_bytes() == (root / "selection.json").read_bytes(), "selection mirror")
    check(decision["through"] == "2024-12-31", "decision cutoff")
    check(decision["source"] == {k: digest(source / f"{k}.py") for k in MODULES}, "frozen code")
    first = {Path(k).name: hashes[k] for k in FITS if k < "fits/2025"}
    check(decision["fits"] == first, "frozen fits")


def models(root):
    previous, count = "2020-07-01", 0
    for q in HALVES:
        samples = set()
        for name, version in VERSIONS.items():
            path = root / "fits" / f"{q}-{name}.json"
            fit = read(path)
            last = date.fromisoformat(fit["trained_through"]).isoformat()
            check(
                fit["asof"] == q
                and fit["version"] == version
                and previous <= last < q
                and fit["n_train"] > count,
                path.name,
            )
            samples.add((last, fit["n_train"]))
        check(len(samples) == 1, f"training sample {q}")
        previous, count = q, samples.pop()[1]


def attempt(row):
    """Check one contract against the signal-time bracket and realizable timing bounds."""
    s, end, side = row["s"], row["exit_s"], row["side"]
    reason = row["reason"]
    limit = 80100 if 0 <= s < 80100 else 82800 if 81000 <= s < 82800 else 0
    check(s == int(s) and end == int(end) and s < end <= limit and limit - s >= 90, "session")
    check(side in (-1, 1) and row["score"] > 0, "decision")
    check(row["family"] in ("break", "reject", "retest"), "reaction")
    plan, horizon = row["plan"], row["horizon"]
    bounds = {"scalp": (5, 10), "structure": (20, 45), "clock": (60, 120), "runner": (60, 120)}
    check(plan in bounds and horizon % 60 == 0, "exit plan")
    lo, hi = bounds[plan]
    check(lo * 60 <= horizon <= hi * 60, "horizon")
    for key in ("mark", "stop", "target", "entry", "exit"):
        price = row[key]
        check(price is None or (price > 0 and price % 0.25 == 0), key)
    target = row["target"]
    check((target is not None) == (plan in ("scalp", "structure")), "limit order")
    if target is not None:
        check(side * (target - row["mark"]) > 0, "target direction")
    check(row["risk"] == round(5 * side * (row["mark"] - row["stop"]) + FEE, 2) > FEE, "risk")
    if reason == "cancel":
        check(row["entry_s"] is row["entry"] is row["exit"] is None, "cancel prices")
        check(row["gross"] == row["net"] == row["cost"] == 0, "cancel cash")
        return
    start = row["entry_s"]
    # The continuous path tolerates at most ten seconds between prints.
    check(
        start is not None and start == int(start) and s + 6 <= start <= s + 15 and start < end,
        "entry delay",
    )
    check(row["entry"] is not None, "entry price")
    if reason == "unresolved":
        check(end == limit and row["exit"] is row["gross"] is row["net"] is None, "unresolved")
        check(row["cost"] == 0, "unresolved cost")
        return
    check(reason in ("time", "stop", "target", "gap") and end < limit, "closed exit")
    # The triggering print is absent. A stop must allow at least three seconds after entry.
    due = min(start + horizon, limit - 20)
    if reason != "gap":
        check(end <= due + 9, "continuous exit")
    if reason == "stop":
        check(start + 3 <= end, "stop delay")
    if reason == "time":
        check(due <= end, "time exit")
    if reason == "target":
        check(target is not None and row["exit"] == target, "target fill")
    check(row["exit"] is not None, "exit price")
    gross = side * 5 * (row["exit"] - row["entry"])
    check(
        row["gross"] == gross and row["cost"] == FEE and row["net"] == round(gross - FEE, 2), "cash"
    )


def account(rows):
    balance = START
    previous = ""
    for day, group in groupby(rows, lambda r: r["date"]):
        check(day > previous, "session order")
        previous = day
        released = fills = daily = 0
        locked = False
        for i, row in enumerate(group, 1):
            check(
                not locked
                and i <= 5
                and fills < 3
                and released <= row["s"]
                and balance >= 20_000
                and daily > -300
                and 0 < row["risk"] <= min(120, round(300 + daily, 2)),
                f"account limits {day}",
            )
            attempt(row)
            locked = row["reason"] in ("gap", "unresolved")
            released = row["exit_s"] + 1
            if row["reason"] not in ("unresolved", "cancel"):
                fills += 1
                released = row["exit_s"] + 300
                daily = round(daily + row["net"], 2)
                balance = round(balance + row["net"], 2)
            check(row["balance"] == balance, f"balance {day}")


def totals(rows, reported, label):
    daily = Counter()
    gross = net = wins = peak = drawdown = 0
    holds = []
    for r in rows:
        if r["reason"] in ("cancel", "unresolved"):
            continue
        gross += r["gross"]
        net += r["net"]
        peak = max(peak, net)
        drawdown = max(drawdown, peak - net)
        daily[r["date"]] += r["net"]
        wins += r["net"] > 0
        holds.append(r["exit_s"] - r["entry_s"])
    n, sessions = len(holds), reported["sessions"]
    check(sessions >= len(daily) and sessions > 0, label)
    days = list(daily.values())
    if len(days) < sessions:
        days.append(0)
    computed = dict(
        n=n,
        attempts=len(rows),
        active=len(daily),
        unresolved=sum(r["reason"] == "unresolved" for r in rows),
        gaps=sum(r["reason"] == "gap" for r in rows),
        gross=gross,
        cost=n * FEE,
        net=net,
        ending=START + net,
        drawdown=drawdown,
        per_day=net / sessions,
        hit=wins / n if n else None,
        hold=median(holds) if n else None,
        frequency=n / sessions,
        per_fill=net / n if n else None,
        worst_day=min(days),
        net_without_best_day=net - max(days),
    )
    for k, v in computed.items():
        actual = reported[k]
        check(
            actual == v
            or (
                actual is not None and v is not None and isclose(actual, v, rel_tol=0, abs_tol=1e-7)
            ),
            f"{label} {k}",
        )


def ledger(path, table, years):
    check(set(table) == set(POLICIES), "policy coverage")
    # The exchange calendar itself is a research dependency. Check that the
    # reported session counts agree across policies and sum to the full period.
    sessions = [table["blend"][str(y)]["sessions"] for y in years]
    groups = {k: [] for k in POLICIES}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            day = date.fromisoformat(row["date"])
            check(
                day.isoformat() == row["date"]
                and day.year in years
                and row["date"] <= "2026-12-11",
                "ledger dates",
            )
            check(row["policy"] in groups, "policy")
            for k in NUMBERS.split():
                row[k] = float(row[k]) if row[k] else None
                if row[k] is None:
                    check(k in ("target", "entry", "entry_s", "exit", "gross", "net"), k)
                else:
                    check(isfinite(row[k]), k)
            groups[row["policy"]].append(row)
    for k, rows in groups.items():
        check(
            [table[k][str(y)]["sessions"] for y in years] == sessions
            and table[k]["normal"]["sessions"] == sum(sessions),
            f"{k} sessions",
        )
        account(rows)
        totals(rows, table[k]["normal"], f"{path.name} {k}")
        for year in years:
            part = [r for r in rows if r["date"].startswith(str(year))]
            totals(part, table[k][str(year)], f"{k} {year}")


def verify(folder):
    root = Path(folder)
    hashes = manifest(root)
    decision = read(root / "selection.json")
    frozen(root, hashes, decision)
    models(root)
    final = read(root / "final.json")
    check(final["selection"] == decision, "final selection")
    ledger(root / "development.csv", read(root / "validation.json")["all"], range(2021, 2025))
    ledger(root / "final.csv", final["table"], range(2025, 2027))
    chosen = final["table"][decision["chosen"]]
    normal = chosen["normal"]
    gates = dict(
        sample=normal["n"] >= 100,
        consistent=all(chosen[y]["net"] > 0 for y in ("2025", "2026")),
        stress=all(chosen[k]["net"] > 0 for k in ("delay", "fees", "both")),
        interval=normal["ci"][0] > 0,
        drawdown=normal["drawdown"] < 3000,
        resolved=all(chosen[k]["unresolved"] == 0 for k in ("normal", "delay", "fees", "both")),
    )
    check(final["hurdles"] == gates, "final hurdles")
    check(final["passed"] == (decision["qualified"] and all(gates.values())), "final verdict")
    return normal


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model4"))
    result = verify(parser.parse_args().folder)
    print("Verified release hashes, selection, 36 fit cutoffs and normal ledger accounting.")
    print(
        f"Selected policy, final period: {result['n']} closed trades, USD {result['net']:,.2f} net."
    )
    print("No raw-data replay, action digest check, refit, stress or bootstrap replication.")
