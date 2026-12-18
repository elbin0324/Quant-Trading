"""Replay Model 7 from published forecasts and executions using only Python 3.11+.

Check rolling limits, routing, cash, uncertainty and development selection.
The supplied hashes do not authenticate the release. This cannot reproduce the
private feed, fitting, intratrade path, or establish that no signal was omitted.
"""

import argparse
import csv
import gzip
from collections import Counter, defaultdict, deque
from datetime import date
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import median, quantiles

from .m6_verify import (
    DAYS,
    PERIODS,
    SCENARIOS,
    START,
    TEXT,
    check,
    compare,
    file_hash,
    interval,
    read,
    same,
    session,
)
from .m6c_verify import CALENDAR, replay, validate_clock

ROOT = Path(__file__).resolve().parents[1]
FITS = {f"fits/{year}.json" for year in range(2021, 2027)}
FILES = FITS | {
    "summary.json",
    "ledger.csv.gz",
    "offers.csv.gz",
    "calibration.csv.gz",
    "selection.json",
    "controls.csv.gz",
}
NAMES = ("blend", "linear", "trees")
CONTROLS = ("long", "short", "opposite")
PLANS = ("sweep", "reject", "break", "retest")
SIGNAL = "date s plan trigger".split()
CALIBRATION = ["year", *SIGNAL, *NAMES]
OFFERS = [*SIGNAL, "pts", "window", *NAMES, *(p + "_limit" for p in NAMES)]
CONTACT = "atr level price lo hi mark d quality pts".split()
PATH = "entry_s entry exit_s exit reason barrier_s".split()
LEDGER = [
    *SIGNAL,
    *CONTACT,
    *PATH,
    *NAMES,
    *"trigger_mark window score threshold side stop target gross risk cost net balance policy scenario".split(),
]
NULLABLE = set("entry_s entry exit stop target gross net barrier_s".split())


def rows(path, fields):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        data = csv.DictReader(handle)
        columns = data.fieldnames or []
        check(len(columns) == len(set(columns)) and set(fields) <= set(columns), path.name)
        numeric = (set(fields) | (set(columns) & {"trigger_s"})) - set(TEXT)
        for r in data:
            check(None not in r and None not in r.values(), f"ragged row in {path.name}")
            for k in numeric:
                if r[k] == "" and k in NULLABLE:
                    r[k] = None
                else:
                    r[k] = float(r[k])
                    check(isfinite(r[k]), f"nonfinite {k} in {path.name}")
            yield r


def signal(r):
    t = r["trigger"]
    r.setdefault("window", (t >= 55800) + (t >= 66600))
    validate_clock(r)
    check(r["plan"] in PLANS and t <= session(r["date"]) - 1845, "reaction eligibility")


def validate_limits(peaks, limits):
    """Each model and clock window starts a fresh history at the annual refit."""
    history = defaultdict(lambda: deque(maxlen=63))
    for (year, model, window, day), peak in sorted(peaks.items()):
        prior = history[year, model, window]
        if day.startswith(str(year)):
            check(len(prior) >= 20, "insufficient calibration")
            threshold = max(0, quantiles(prior, n=4, method="inclusive")[0])
            actual = limits[model, window, day]
            check(
                isclose(actual, threshold, rel_tol=0, abs_tol=1e-12),
                f"threshold {model} {day} {window}",
            )
        prior.append(peak)


def candidates(root, days):
    check([d["date"] for d in days] == CALENDAR, "session calendar")
    pool = {name: {d: [] for d in CALENDAR} for name in NAMES}
    peaks, limits, risks = {}, {}, {}
    counts = Counter()
    for file, fields in (("calibration.csv.gz", CALIBRATION), ("offers.csv.gz", OFFERS)):
        seen = set()
        for r in rows(root / file, fields):
            signal(r)
            day, s, plan, window = r["date"], r["s"], r["plan"], r["window"]
            key = day, s, plan
            check(key not in seen, f"duplicate signal {key}")
            seen.add(key)
            check(r["blend"] == (r["linear"] + r["trees"]) / 2, "blend arithmetic")
            if "year" in fields:
                year = int(r["year"])
                check(
                    2021 <= year <= 2026
                    and r["year"] == year
                    and f"{year - 1}-10-01" <= day < str(year),
                    "calibration dates",
                )
            else:
                year = int(day[:4])
                check(year >= 2021, "evaluation dates")
                pts = r["pts"]
                check(6 <= pts <= 20 and pts % 0.25 == 0, "offer risk")
                check(risks.setdefault((day, s), pts) == pts, "different contact risk")
                counts[day] += 1
            for model in NAMES:
                # Eligibility always uses the ordinary fee, even in stressed accounts.
                score = abs(r[model]) - 3.72
                key = year, model, window, day
                peaks[key] = max(peaks.get(key, score), score)
                if "year" in fields:
                    continue
                cutoff = r[model + "_limit"]
                check(
                    cutoff >= 0 and limits.setdefault((model, window, day), cutoff) == cutoff,
                    "changing threshold",
                )
                if score > cutoff:
                    pool[model][day].append(dict(r, score=score, threshold=cutoff))
    validate_limits(peaks, limits)
    for d in days:
        day, status = d["date"], d["status"]
        stamp = date.fromisoformat(day)
        friday = 15 + (4 - stamp.replace(day=15).weekday()) % 7
        roll = stamp.month % 3 == 0 and 2 <= friday - stamp.day <= 8
        check((status == "roll") == roll, f"roll status {day}")
        check(status in ("eligible", "roll", "no_signal", "missing"), f"status {day}")
        check(
            counts[day] == d["offers"] and bool(counts[day]) == (status == "eligible"),
            f"offers {day}",
        )
        for by_day in pool.values():
            by_day[day].sort(
                key=lambda r: (r["trigger"], -r["score"], r["s"], PLANS.index(r["plan"]))
            )
    return pool


def attempt(r, winner=None):
    """Validate a symmetric bracket. A delayed fill can cross back through either barrier."""
    signal(r)
    side, pts, atr, scenario = r["side"], r["pts"], r["atr"], r["scenario"]
    delay = 12 if scenario in ("delay", "both") else 6
    fee = 622 if scenario in ("fees", "both") else 372
    forecast = r[winner or r["policy"]]
    sign = 1 if forecast > 0 else -1
    expected = {"long": 1, "short": -1, "opposite": -sign}.get(r["policy"], sign)
    check(side == expected and r["d"] in (-1, 1) and abs(forecast) > 3.72, "direction")
    check(r["quality"] in ("aligned", "unverified") and r["level"], "contact metadata")
    check(0 < atr <= 10 and pts == min(20, max(6, ceil(24 * atr) / 4)), "width")
    check(r["risk"] == (pts * 500 + fee) / 100, "risk")
    check(r["lo"] <= r["price"] <= r["hi"] and r["lo"] <= r["mark"] <= r["hi"], "level")
    for k in ("trigger_mark", "lo", "hi", "price", "mark", "entry", "exit", "stop", "target"):
        check(r[k] is None or r[k] > 0 and r[k] % 0.25 == 0, f"tick {k}")
    for k in ("entry_s", "exit_s", "barrier_s"):
        check(r[k] is None or r[k] % 1 == 0, f"clock {k}")
    t, end, limit = r["trigger"], r["exit_s"], session(r["date"])
    check(r.setdefault("trigger_s", t) == t and t < end <= limit, "trigger clock")
    why, start, entry, crossed = r["reason"], r["entry_s"], r["entry"], r["barrier_s"]
    if why == "cancel":
        check(start is entry is crossed is r["exit"] is r["stop"] is r["target"] is None, "cancel")
        check(r["gross"] == r["cost"] == r["net"] == 0, "cancelled cash")
        return
    check(start is not None and t + delay <= start < t + delay + 10 and start < end, "entry delay")
    check(
        entry is not None and r["stop"] == entry - side * pts and r["target"] == entry + side * pts,
        "symmetric barriers",
    )
    due = min(start + 5400, limit - 30)
    if crossed is not None:
        check(start < crossed < min(due, end), "barrier clock")
    if why == "unresolved":
        check(
            end == limit and r["exit"] is r["gross"] is r["net"] is None and r["cost"] == 0,
            "unresolved",
        )
        return
    check(end < limit and r["exit"] is not None, "closed trade")
    if why != "gap":
        barrier_wins = crossed is not None and crossed + delay // 2 <= due
        if barrier_wins:
            check(why in ("stop", "target"), "barrier priority")
            due = crossed + delay // 2
        else:
            check(why == "time", "time exit")
        check(due <= end < due + 10, "exit delay")
    gross = side * (r["exit"] - entry) * 500
    check(
        r["gross"] == gross / 100 and r["cost"] == fee / 100 and r["net"] == (gross - fee) / 100,
        "trade cash",
    )


def ledger(path, winner=None, shared=None):
    groups = defaultdict(list)
    contacts, marks, paths = shared or ({}, {}, {})
    for r in rows(path, LEDGER):
        day, scenario, model = r["date"], r["scenario"], r["policy"]
        allowed = (
            (model in NAMES and scenario in SCENARIOS)
            if winner is None
            else (model in CONTROLS and scenario == "normal")
        )
        check(allowed and day >= "2021", "ledger scope")
        attempt(r, winner)
        key = day, r["s"]
        info = tuple(r[k] for k in CONTACT)
        check(contacts.setdefault(key, info) == info, "different contact")
        t = day, r["trigger"]
        check(marks.setdefault(t, r["trigger_mark"]) == r["trigger_mark"], "different trigger mark")
        # Identical trigger, width and latency give the same path in either direction.
        key = *t, r["pts"], scenario in ("both", "delay")
        reason = r["reason"]
        if reason in ("target", "stop"):
            reason = "upper" if (reason == "target") == (r["side"] == 1) else "lower"
        path_values = tuple(reason if k == "reason" else r[k] for k in PATH)
        check(paths.setdefault(key, path_values) == path_values, "different path")
        period = next(p for p, (a, b) in PERIODS.items() if a <= day[:4] <= b)
        groups[period, model, scenario].append(r)
    return groups


def account(days, pool, orders, scenario, stats, label):
    """Replay every qualifying offer before checking balances and independent daily summaries."""
    histogram = replay(days, pool, orders, scenario)
    check(histogram == stats["counts"], f"daily counts {label}")
    cash = high = START
    gross = costs = drawdown = wins = longs = 0
    holds, pnl, counts, plans, windows = [], Counter(), Counter(), Counter(), Counter()
    for r in orders:
        day = r["date"]
        # The replay has matched identity, clock, window, width, score and threshold.
        offer = next(o for o in pool[day] if o["s"] == r["s"] and o["plan"] == r["plan"])
        check(all(offer[k] == r[k] for k in NAMES), f"forecasts {label} {day}")
        if r["reason"] not in ("cancel", "unresolved"):
            holds.append(r["exit_s"] - r["entry_s"])
            gross += round(100 * r["gross"])
            costs += round(100 * r["cost"])
            cents = round(100 * r["net"])
            wins += cents > 0
            longs += r["side"] == 1
            pnl[day] += cents
            counts[day] += 1
            plans[r["plan"]] += 1
            windows[r["window"]] += 1
            cash += cents
            high = max(high, cash)
            drawdown = max(drawdown, high - cash)
        check(r["balance"] == cash / 100, f"balance {label} {day}")
    n = len(holds)
    compare(
        stats,
        days,
        pnl,
        label,
        sessions=len(days),
        attempts=len(orders),
        n=n,
        longs=longs,
        active=len(counts),
        coverage=len(counts) / len(days),
        frequency=n / len(days),
        gaps=sum(r["reason"] == "gap" for r in orders),
        unresolved=sum(r["reason"] == "unresolved" for r in orders),
        gross=gross / 100,
        cost=costs / 100,
        ending=cash / 100,
        drawdown=drawdown / 100,
        per_fill=(gross - costs) / (100 * n) if n else None,
        hit=wins / n if n else None,
        hold=median(holds) if n else None,
        worst_day=min(pnl[d] for d in days) / 100,
        net_without_best_day=(gross - costs - max(pnl[d] for d in days)) / 100,
    )
    check(stats["plans"] == plans, f"plan counts {label}")
    check(stats["windows"] == [windows[i] for i in range(3)], f"window counts {label}")
    annual = {}
    for year in {d[:4] for d in days}:
        dates = [d for d in days if d.startswith(year)]
        grid = [counts[d] for d in dates]
        annual[year] = dict(
            scheduled=len(grid),
            trades=sum(grid),
            counts=[grid.count(i) for i in range(4)],
            net=sum(pnl[d] for d in dates) / 100,
            frequency=sum(grid) / len(grid),
            coverage=sum(x > 0 for x in grid) / len(grid),
        )
    check(annual == stats["annual"], f"annual results {label}")
    return pnl


def passing(year):
    return 1 <= year["frequency"] <= 3 and year["coverage"] >= 0.8


def choose(development):
    resolved = [k for k in NAMES if all(t["unresolved"] == 0 for t in development[k].values())]

    def rank(name):
        stats = development[name]["normal"]
        years = stats["annual"].values()
        count = sum(map(passing, years))
        fallback = min(y["coverage"] for y in years) if count < len(years) else 0
        return count, fallback, stats["ci"][0]

    return max(resolved or NAMES, key=rank)


def freeze(root, hashes, winner, passing_years):
    """Check the public part of the development lock against the supplied checkout."""
    lock = read(root / "selection.json")
    check(
        (ROOT / "docs/m7-selection.json").read_bytes() == (root / "selection.json").read_bytes(),
        "selection mirror",
    )
    check(lock["winner"] == winner and lock["passing_years"] == passing_years, "frozen choice")
    sources = {
        k: v for k, v in lock["hashes"].items() if k.startswith(("quant/", "tools/", "docs/"))
    }
    check(
        {"docs/m7-plan.md", "tools/m7_study.py", "quant/m7_account.py", "quant/m7_learn.py"}
        <= sources.keys(),
        "source coverage",
    )
    for name, expected in sources.items():
        check(file_hash(ROOT, name) == expected, name)
    latest, n = "2020-01-01", 0
    for name in sorted(FITS):
        year = int(Path(name).stem)
        if year <= 2023:
            check(lock["hashes"]["artifacts/model7/" + name] == hashes[name], "frozen fit")
        fit = read(root / name)
        cutoff = f"{year - 1}-10-01"
        check(
            fit["year"] == year
            and fit["cutoff"] == cutoff
            and fit["latest"] in DAYS
            and latest < fit["latest"] < cutoff,
            f"fit cutoff {year}",
        )
        forest = fit["trees"]
        check(
            forest["trained_through"] == fit["latest"] and forest["n_train"] == fit["n"] > n,
            f"training history {year}",
        )
        for view in ("absolute", "approach"):
            trees = forest[view]["trees"]
            check(len(trees) == 48, "forest size")
            for tree in trees:
                months = tree["discovery"]
                check(
                    months
                    and months == sorted(set(months))
                    and "2020-01" <= months[0] <= months[-1] < cutoff[:7],
                    "split months",
                )
        latest, n = fit["latest"], fit["n"]


def primary(report, pool, groups):
    """Check all three alternatives and select solely from development."""
    check(report["periods"].keys() == PERIODS.keys(), "periods")
    for period, (first, last) in PERIODS.items():
        days = [d for d in CALENDAR if first <= d[:4] <= last]
        tables = report["periods"][period]
        check(set(tables) == set(NAMES), f"models {period}")
        for model, table in tables.items():
            check(set(table) == set(SCENARIOS), f"scenarios {period} {model}")
            for scenario, stats in table.items():
                key = period, model, scenario
                account(days, pool[model], groups[key], scenario, stats, " ".join(key))
        if period == "development":
            check(choose(tables) == report["winner"], "development choice")


def controls(report, pool, groups, alternatives):
    """Distinguish changing side at matched fills from replaying each control's own risk."""
    winner = report["winner"]
    for period, (first, last) in PERIODS.items():
        days = [d for d in CALENDAR if first <= d[:4] <= last]
        selected = groups[period, winner, "normal"]
        matched = dict.fromkeys(CONTROLS, 0)
        daily = Counter()
        for r in selected:
            if r["reason"] in ("cancel", "unresolved"):
                continue
            gross, fee = round(100 * r["gross"]), round(100 * r["cost"])
            daily[r["date"]] += gross - fee
            matched["opposite"] -= gross + fee
            matched["long"] += r["side"] * gross - fee
            matched["short"] -= r["side"] * gross + fee
        check(
            report["matched"][period] == {k: v / 100 for k, v in matched.items()},
            f"matched fills {period}",
        )
        check(set(report["controls"][period]) == set(CONTROLS), f"controls {period}")
        for control in CONTROLS:
            stats = report["controls"][period][control]
            orders = alternatives[period, control, "normal"]
            pnl = account(days, pool[winner], orders, "normal", stats, f"{period} {control}")
            if period == "final" and control == "long":
                paired = interval(days, {d: daily[d] - pnl[d] for d in days})
                check(
                    all(same(a, b) for a, b in zip(paired, report["control_ci"], strict=True)),
                    "paired interval",
                )


def gates(report):
    tables = {p: t[report["winner"]] for p, t in report["periods"].items()}
    final = tables["final"]
    base = final["normal"]
    expected = dict(
        cadence=all(passing(y) for t in tables.values() for y in t["normal"]["annual"].values()),
        years=all(y["net"] > 0 for y in base["annual"].values()),
        stress=all(s["net"] > 0 for s in final.values()),
        drawdown=base["drawdown"] < 3000,
        resolved=all(s["unresolved"] == 0 for t in tables.values() for s in t.values()),
        net_bound=base["ci"][0] > 0,
        control_bound=report["control_ci"][0] > 0,
    )
    for period in ("development", "validation"):
        expected[period] = min(tables[period][s]["net"] for s in ("normal", "both")) > 0
    check(
        set(report["gates"]) == set(expected)
        and all(report["gates"][k] is v for k, v in expected.items()),
        "historical gates",
    )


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
    pool = candidates(root, report["days"])
    shared = {}, {}, {}
    groups = ledger(root / "ledger.csv.gz", shared=shared)
    primary(report, pool, groups)
    winner = report["winner"]
    years = report["periods"]["development"][winner]["normal"]["annual"]
    freeze(root, hashes, winner, sum(map(passing, years.values())))
    alternatives = ledger(root / "controls.csv.gz", winner, shared)
    controls(report, pool, groups, alternatives)
    gates(report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model7"))
    try:
        report = verify(cli.parse_args().folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, csv.Error) as exc:
        cli.error(str(exc))
    winner = report["winner"]
    n = sum(d["offers"] for d in report["days"])
    print(
        f"Verified frozen choice, thresholds from {n:,} offers, ledgers, controls, intervals and gates."
    )
    for period, tables in report["periods"].items():
        s = tables[winner]["normal"]
        print(
            f"{period} {winner} normal   0/1/2/3 trades per day {s['counts']}   "
            f"{s['n']} closes   USD {s['net']:,.2f} net   USD {s['drawdown']:,.2f} drawdown"
        )
    print("Private feed and model fitting were not reproduced.")
