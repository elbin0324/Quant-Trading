"""Offline Model 6C audit with Python 3.11+ and the matching checkout.

Replay selection and rolling thresholds from published triggers and scores.
This checks the supplied hashes, decisions and accounting. It cannot authenticate
the release, detect omitted contacts or reproduce fits or market data.
"""

import argparse
import csv
import gzip
from collections import Counter, defaultdict, deque
from datetime import date
from itertools import groupby
from math import isclose, isfinite
from pathlib import Path
from statistics import quantiles

from .m6_verify import (
    DAYS,
    EV,
    EXECUTION,
    NUMBERS,
    PERIODS,
    PLANS,
    SCENARIOS,
    START,
    TEXT,
    account,
    check,
    file_hash,
    read,
    session,
)

FILES = {"summary.json", "offers.csv.gz", "ledger.csv.gz", "calibration.csv.gz"}
CALIBRATION = "year date s plan trigger score window".split()
OFFERS = "date s plan trigger pts score threshold window".split()
LEDGER = TEXT + NUMBERS + EXECUTION + "trigger_mark score threshold window net".split()
DELAYS = dict(zip(PLANS, [(0, 0), (30, 39), (19, 240), (2, 240), (19, 240), (39, 960)]))
CALENDAR = sorted(day for day in DAYS if day >= "2021")


def rows(path, fields):
    numeric = set(fields) - set(TEXT)
    optional = {*EXECUTION, "net"} - {"trigger_s"}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        data = csv.DictReader(handle)
        columns = data.fieldnames or []
        check(len(columns) == len(set(columns)) and set(fields) <= set(columns), path.name)
        for row in data:
            check(None not in row and None not in row.values(), f"ragged row in {path.name}")
            for key in numeric:
                if row[key] == "" and key in optional:
                    row[key] = None
                else:
                    row[key] = float(row[key])
                    check(isfinite(row[key]), f"invalid {key} in {path.name}")
            yield row


def validate_clock(r):
    day, s, plan, t = r["date"], r["s"], r["plan"], r["trigger"]
    check(plan in PLANS, "offer plan")
    check(1200 <= s <= session(day) - 1845 and s % 1 == 0 and s % 60 >= 2, "contact")
    lo, hi = DELAYS[plan]
    check(t % 1 == 0 and lo <= t - s <= hi, "trigger clock")
    check(r["window"] == (t >= 55800) + (t >= 66600), "trigger window")


def verify_thresholds(path, peaks, thresholds):
    """Seed each refit with its preceding quarter, then append one daily max per active window."""
    seen = set()
    for r in rows(path, CALIBRATION):
        validate_clock(r)
        year, day = int(r["year"]), r["date"]
        check(
            2021 <= year <= 2026 and r["year"] == year and f"{year - 1}-10-01" <= day < str(year),
            "calibration scope",
        )
        key = day, r["s"], r["plan"]
        check(key not in seen, "duplicate calibration")
        seen.add(key)
        key = year, r["window"], day
        peaks[key] = max(peaks.get(key, r["score"]), r["score"])
    history = defaultdict(lambda: deque(maxlen=63))
    for (year, window, day), maximum in sorted(peaks.items()):
        prior = history[year, window]
        if day.startswith(str(year)):
            check(len(prior) >= 20, "insufficient calibration")
            expected = max(0, quantiles(prior, n=4, method="inclusive")[0])
            actual = thresholds[day, window]
            check(isclose(expected, actual, rel_tol=0, abs_tol=1e-12), f"threshold {day} {window}")
        prior.append(maximum)


def candidates(path, days, calibration=None):
    """Validate every offer, retaining only above-threshold triggers for ranking."""
    check([d["date"] for d in days] == CALENDAR, "scheduled sessions")
    counts = Counter()
    contacts, thresholds, peaks = {}, {}, {}
    pool = defaultdict(list)
    for r in rows(path, OFFERS):
        day, s, plan = r["date"], r["s"], r["plan"]
        check(day >= "2021", "offer scope")
        validate_clock(r)
        key = int(day[:4]), r["window"], day
        peaks[key] = max(peaks.get(key, r["score"]), r["score"])
        cutoff = r["threshold"]
        check(
            cutoff >= 0 and thresholds.setdefault((day, r["window"]), cutoff) == cutoff,
            "window threshold",
        )
        pts = r["pts"]
        check(3 <= pts <= 20 and pts % 0.25 == 0, "offer risk")
        risk, plans = contacts.setdefault((day, s), (pts, set()))
        check(pts == risk and plan not in plans, "inconsistent or duplicate offer")
        plans.add(plan)
        counts[day] += 1
        if r["score"] > r["threshold"]:
            pool[day].append(r)
    check(all("touch" in plans for _, plans in contacts.values()), "missing touch")
    if calibration is not None:
        verify_thresholds(calibration, peaks, thresholds)
    for d in days:
        day, status = d["date"], d["status"]
        check(counts[day] == d["offers"], f"offer count {day}")
        check(status in {"eligible", "roll", "missing", "no_signal"}, f"status {day}")
        check((status == "eligible") == bool(counts[day]), f"eligibility {day}")
        current = date.fromisoformat(day)
        friday = 15 + (4 - current.replace(day=15).weekday()) % 7
        roll = current.month % 3 == 0 and 2 <= friday - current.day <= 8
        check((status == "roll") == roll, f"roll status {day}")
        pool[day].sort(key=lambda r: (r["trigger"], -r["score"], r["s"], PLANS.index(r["plan"])))
    return pool


def ledger(path):
    groups = defaultdict(list)
    contacts, paths = {}, {}
    for r in rows(path, LEDGER):
        day, scenario = r["date"], r["scenario"]
        check(r["policy"] == "pace" and scenario in SCENARIOS and day in CALENDAR, "ledger scope")
        check(r["reason"] != "skip" and r["trigger_s"] < r["exit_s"], "unsubmitted attempt")
        mark = r["trigger_mark"]
        check(mark > 0 and mark % 0.25 == 0, "trigger price")
        check(r["plan"] != "touch" or mark == r["mark"], "touch price")
        key = day, r["s"], r["plan"]
        setup = tuple(r[k] for k in "level price lo hi mark d atr quality trigger_mark".split())
        check(contacts.setdefault(key, setup) == setup, "different contact across scenarios")
        key = (*key, scenario in ("delay", "both"))
        path_values = tuple(r[k] for k in ("side", "reason", "exit_s", *EXECUTION))
        check(paths.setdefault(key, path_values) == path_values, "different path across fees")
        period = next(p for p, (a, b) in PERIODS.items() if a <= day[:4] <= b)
        groups[period, scenario].append(r)
    return groups


def replay(days, pool, attempts, scenario):
    """Consume one outcome only after finding the earliest feasible trigger."""
    pending = iter(attempts)
    cash = START
    fee = 622 if scenario in ("fees", "both") else 372
    histogram = [0] * 4
    for day in days:
        used = set()
        floor, ready = cash - 30_000, 0
        for _, simultaneous in groupby(pool[day], key=lambda o: o["trigger"]):
            if cash < 2_000_000 or len(used) == 3:
                break
            choice = next(
                (
                    o
                    for o in simultaneous
                    if o["window"] not in used
                    and o["s"] >= ready
                    and o["pts"] * 500 + fee <= min(12_000, cash - floor)
                ),
                None,
            )
            if choice is None:
                continue
            row = next(pending, None)
            label = f"{scenario} {day} {choice['trigger']} {choice['plan']}"
            check(row is not None, f"missing order {label}")
            for field in OFFERS:
                key = "trigger_s" if field == "trigger" else field
                check(row[key] == choice[field], f"selection {label} {field}")
            reason = row["reason"]
            if reason in ("cancel", "unresolved"):
                break
            used.add(choice["window"])
            cash += round(row["gross"] * 100) - fee
            if reason == "gap":
                break
            ready = row["exit_s"] + 300
        histogram[len(used)] += 1
    check(next(pending, None) is None, f"extra order {scenario}")
    return histogram


def cadence(days, attempts, stats, label):
    closed = [r for r in attempts if r["reason"] not in ("cancel", "unresolved")]
    counts = Counter(r["date"] for r in closed)
    windows = Counter(r["window"] for r in closed)
    check(stats["plans"] == Counter(r["plan"] for r in closed), f"plans {label}")
    check(stats["windows"] == [windows[i] for i in range(3)], f"window counts {label}")
    active = [int(counts[d] > 0) for d in days]
    check(stats["coverage"] == sum(active) / len(days), f"coverage {label}")
    worst = min(sum(active[i : i + 60]) for i in range(len(days) - 59))
    check(stats["worst60"] == worst, f"60-session coverage {label}")
    years = {d[:4] for d in days}
    check(stats["annual"].keys() == years, f"annual coverage {label}")
    passed = True
    for y in years:
        grid = [counts[d] for d in days if d.startswith(y)]
        cents = sum(round(100 * r["net"]) for r in closed if r["date"].startswith(y))
        coverage = (len(grid) - grid.count(0)) / len(grid)
        frequency = sum(grid) / len(grid)
        expected = dict(
            counts=[grid.count(i) for i in range(4)],
            scheduled=len(grid),
            trades=sum(grid),
            coverage=coverage,
            frequency=frequency,
            net=cents / 100,
        )
        check(stats["annual"][y] == expected, f"annual {label} {y}")
        passed &= 1 <= frequency <= 3 and coverage >= 0.8
    return passed


def verify(folder):
    root = Path(folder)
    path = root / "sha256.json"
    check(path.is_file() and not path.is_symlink(), "manifest path")
    hashes = read(path)
    check(
        isinstance(hashes, dict) and FILES <= hashes.keys() and path.name not in hashes,
        "manifest coverage",
    )
    for name, expected in hashes.items():
        check(file_hash(root, name) == expected, name)
    report = read(root / "summary.json")
    pool = candidates(root / "offers.csv.gz", report["days"], root / "calibration.csv.gz")
    groups = ledger(root / "ledger.csv.gz")
    check(report["stages"].keys() == PERIODS.keys(), "stages")
    passed = True
    for period, (first, last) in PERIODS.items():
        days = [d for d in CALENDAR if first <= d[:4] <= last]
        table = report["stages"][period]
        check(set(table) == set(SCENARIOS), f"scenarios {period}")
        for scenario, stats in table.items():
            label = f"{period} {scenario}"
            attempts = groups[period, scenario]
            counts = replay(days, pool, attempts, scenario)
            check(counts == stats["counts"], f"daily trade counts {label}")
            # Selection was checked above. Apply the original fixed-plan path
            # and account checks, including cents, time limits and monthly CI.
            fixed = [dict.fromkeys(EV) | r | dict(policy=r["plan"], score=None) for r in attempts]
            account(fixed, stats, days, label)
            frequency = cadence(days, attempts, stats, label)
            passed &= stats["unresolved"] == 0 and (scenario != "normal" or frequency)
    check(report["frequency_pass"] is passed, "participation verdict")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model6c"))
    try:
        result = verify(cli.parse_args().folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, csv.Error) as exc:
        cli.error(str(exc))
    n = sum(d["offers"] for d in result["days"])
    print(
        f"Verified hashes, thresholds, selections from {n:,} offers, accounts and monthly intervals."
    )
    for period, table in result["stages"].items():
        s = table["normal"]
        print(
            f"{period} normal   0/1/2/3 trades per day {s['counts']}   "
            f"{s['n']} closes   USD {s['net']:,.2f} net   USD {s['drawdown']:,.2f} drawdown"
        )
    print("Private feed and forecast fitting were not reproduced.")
