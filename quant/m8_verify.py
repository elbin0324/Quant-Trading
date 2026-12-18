"""Check the Model 8 release offline with Python 3.11+.

Replay decisions and account results from the published forecasts. The hashes
check consistency within the package. They cannot authenticate the sources,
recover omitted signals, refit the models or reconstruct private price paths.
"""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
from math import exp, fsum, isclose, isfinite
from pathlib import Path
from statistics import median

from .m6_verify import (
    DAYS,
    PERIODS,
    SCENARIOS,
    START,
    check,
    compare,
    file_hash,
    interval,
    read,
    same,
)
from .m6c_verify import CALENDAR, replay
from .m7_verify import (
    CONTACT,
    PATH,
    PLANS,
    SIGNAL,
    attempt,
    rows,
    signal,
    validate_limits,
)

ROOT = Path(__file__).resolve().parents[1]
YEARS = range(2021, 2027)
FITS = {f"fits/{y}.json" for y in YEARS}
FILES = FITS | {
    "summary.json",
    "freeze.json",
    "offers.csv.gz",
    "calibration.csv.gz",
    "ledger.csv.gz",
}
PRIMARY = "reaction"
BASE = ("clock", "trend", PRIMARY)
LAYERS = {
    "unsigned": (PRIMARY, "o_known"),
    "signed": ("unsigned", "o_known"),
    "changes": ("signed", "o_prev"),
}
NAMES = (*BASE, *LAYERS)
CONTROLS = ("long", "cue", "drift")
FLAGS = ["o_known", "o_prev", "o_zero", "o_week", "o_term"]
FIXED = [*SIGNAL, "pts", "window", "cue", "drift", *FLAGS]
PREDICTORS = [*FIXED, "magnitude", *NAMES, *("q_" + name for name in NAMES)]
CALIBRATION = ["year", *PREDICTORS]
OFFERS = [*PREDICTORS, *(name + "_limit" for name in NAMES)]
LEDGER = [
    *SIGNAL,
    *CONTACT,
    *PATH,
    *"trigger_mark window score threshold side stop target gross risk cost net balance policy scenario forecast q".split(),
]


def manifest(root):
    source = root / "sha256.json"
    check(source.is_file() and not source.is_symlink(), "manifest path")
    hashes = read(source)
    check(
        isinstance(hashes, dict) and FILES <= hashes.keys() and source.name not in hashes,
        "manifest coverage",
    )
    for name, expected in hashes.items():
        check(file_hash(root, name) == expected, name)
    lock = read(root / "freeze.json")
    check(
        lock["primary"] == PRIMARY
        and file_hash(ROOT, "docs/m8-freeze.json") == hashes["freeze.json"],
        "development freeze",
    )
    frozen = lock["hashes"]
    required = {
        "docs/m8-plan.md",
        "quant/m8_learn.py",
        "quant/m8_options.py",
        "quant/m8_account.py",
        "tools/m8_train.py",
        "tools/m8_panel.py",
        "tools/m8_study.py",
    }
    check(required <= frozen.keys(), "frozen source coverage")
    for name, expected in frozen.items():
        if name.startswith(("quant/", "tools/", "docs/")):
            check(file_hash(ROOT, name) == expected, name)
    for year in (2021, 2022, 2023):
        name = f"fits/{year}.json"
        check(frozen["artifacts/model8/" + name] == hashes[name], f"frozen fit {year}")


def fits(root):
    """Validate annual cutoffs and dimensions without loading any executable model."""
    previous, size = "2020-01-01", 0
    inactive, schemas = {}, {}
    for year in YEARS:
        model = read(root / f"fits/{year}.json")
        cutoff, latest = f"{year - 1}-10-01", model["latest"]
        check(
            model["year"] == year
            and model["cutoff"] == cutoff
            and latest in DAYS
            and previous < latest < cutoff
            and type(model["n"]) is int
            and model["n"] > size
            and type(model["unresolved"]) is int
            and model["unresolved"] >= 0,
            f"annual fit {year}",
        )
        previous, size = latest, model["n"]
        inactive[year] = set()
        for name in ("magnitude", *NAMES):
            spec = model[name]
            if name in LAYERS and spec is None:
                inactive[year].add(name)
                continue
            fields = spec["fields"]
            check(
                fields
                and len(fields) == len(set(fields))
                and all(isinstance(f, str) and f for f in fields)
                and schemas.setdefault(name, fields) == fields,
                f"fit fields {year} {name}",
            )
            check(
                type(spec["n"]) is int
                and 0 < spec["n"] <= size
                and (spec["n"] == size if name not in LAYERS else spec["intercept"] == 0)
                and isfinite(spec["intercept"]),
                f"fit scope {year} {name}",
            )
            for key in ("mean", "scale", "center", "coef"):
                values = spec[key]
                check(
                    len(values) == len(fields)
                    and all(map(isfinite, values))
                    and (key != "scale" or min(values) > 0),
                    f"fit {year} {name} {key}",
                )
    return inactive


def forecast(r, inactive=()):
    """Check each incremental forecast against its actual parent on unsupported rows."""
    signal(r)
    check(6 <= r["pts"] <= 20 and r["pts"] % 0.25 == 0, "offer width")
    check(r["cue"] in (-1, 1) and r["drift"] in (-1, 0, 1), "control direction")
    check(all(r[k] in (0, 1) for k in FLAGS), "option flags")
    known, prev = r["o_known"], r["o_prev"]
    check(known == max(r[k] for k in FLAGS[2:]) and prev <= known, "option support")
    if known:
        check(56102 + 300 * prev <= r["trigger"] < 79200, "option publication")
    check(exp(-4) - 1e-15 <= r["magnitude"] <= exp(1) + 1e-15, "magnitude")
    for name in NAMES:
        q = r["q_" + name]
        expected = r["magnitude"] * (2 * q - 1) * 5 * r["pts"]
        check(
            0 < q < 1 and isclose(r[name], expected, abs_tol=1e-12, rel_tol=0), f"forecast {name}"
        )
        if name in LAYERS:
            parent, flag = LAYERS[name]
            if not r[flag] or name in inactive:
                check(
                    q == r["q_" + parent] and r[name] == r[parent],
                    f"unsupported option increment {name}",
                )


def candidates(root, days, inactive):
    """Validate all signals, then retain above-limit choices for chronological replay."""
    check([r["date"] for r in days] == CALENDAR, "session calendar")
    pool = {k: {d: [] for d in CALENDAR} for k in (*NAMES, *CONTROLS)}
    peaks, limits, overlap = {}, {}, {}
    counts = Counter()
    for filename, fields in (("calibration.csv.gz", CALIBRATION), ("offers.csv.gz", OFFERS)):
        historical = fields is CALIBRATION
        seen, contacts = set(), {}
        previous = ()
        for r in rows(root / filename, fields):
            day, s, plan, trigger = (r[k] for k in SIGNAL)
            order = day, trigger, s, plan
            key = day, s, plan
            check(order > previous and key not in seen, "signal order or duplicate")
            previous = order
            seen.add(key)
            year = int(r["year"]) if historical else int(day[:4])
            check(year in YEARS, "forecast year")
            if historical:
                check(
                    r["year"] == year and f"{year - 1}-10-01" <= day < str(year),
                    "calibration dates",
                )
                if day >= "2021":
                    overlap[key] = tuple(r[k] for k in FIXED)
            elif year < max(YEARS) and day[5:7] >= "10":
                check(overlap.pop(key, None) == tuple(r[k] for k in FIXED), "calibration identity")
            forecast(r, inactive[year])
            d = r["cue"] if plan in ("break", "retest") else -r["cue"]
            info = r["pts"], d
            check(contacts.setdefault((day, s), info) == info, "contact risk or direction")
            window = r["window"]
            counts[day] += int(not historical)
            for model in NAMES:
                score = abs(r[model]) - 3.72
                key = year, model, window, day
                peaks[key] = max(peaks.get(key, score), score)
                if historical:
                    continue
                threshold = r[model + "_limit"]
                check(
                    threshold >= 0
                    and limits.setdefault((model, window, day), threshold) == threshold,
                    "changing threshold",
                )
                if score <= threshold:
                    continue
                choice = dict(
                    date=day,
                    s=s,
                    plan=plan,
                    trigger=trigger,
                    pts=r["pts"],
                    window=window,
                    score=score,
                    threshold=threshold,
                    forecast=r[model],
                    q=r["q_" + model],
                    side=1 if r[model] > 0 else -1,
                    d=d,
                )
                pool[model][day].append(choice)
                if model == PRIMARY:
                    for policy, side in (("long", 1), ("cue", r["cue"]), ("drift", r["drift"])):
                        if side:
                            pool[policy][day].append(dict(choice, side=side))
    check(not overlap, "missing evaluation signals")
    validate_limits(peaks, limits)
    for r in days:
        day, status = r["date"], r["status"]
        stamp = date.fromisoformat(day)
        friday = 15 + (4 - stamp.replace(day=15).weekday()) % 7
        roll = stamp.month % 3 == 0 and 2 <= friday - stamp.day <= 8
        check(
            status in ("eligible", "roll", "missing", "no_signal") and (status == "roll") == roll,
            f"status {day}",
        )
        check(
            counts[day] == r["offers"] and bool(counts[day]) == (status == "eligible"),
            f"offers {day}",
        )
        for grid in pool.values():
            grid[day].sort(
                key=lambda o: (o["trigger"], -o["score"], o["s"], PLANS.index(o["plan"]))
            )
    return pool


def ledger(path, pool):
    groups = defaultdict(list)
    contacts, marks, paths = {}, {}, {}
    for r in rows(path, LEDGER):
        day, name, scenario = r["date"], r["policy"], r["scenario"]
        check(
            (name in NAMES and scenario in SCENARIOS)
            or (name in CONTROLS and scenario == "normal"),
            "ledger scope",
        )
        check(day in pool[name] and not r["level"].endswith("_wall"), "ledger contact")
        offer = next(
            (o for o in pool[name][day] if (o["s"], o["plan"]) == (r["s"], r["plan"])), None
        )
        check(offer and all(r[k] == v for k, v in offer.items()), "selected forecast or side")
        # The side above is independently determined from the signed model forecast,
        # the level cue or the prior drift. Check fills against the symmetric bracket.
        fixed = "long" if r["side"] == 1 else "short"
        attempt(dict(r, policy=fixed), "forecast")
        r.setdefault("trigger_s", r["trigger"])
        info = tuple(r[k] for k in CONTACT)
        check(contacts.setdefault((day, r["s"]), info) == info, "inconsistent contact")
        at = day, r["trigger"]
        check(marks.setdefault(at, r["trigger_mark"]) == r["trigger_mark"], "trigger mark")
        key = *at, r["pts"], scenario in ("delay", "both")
        reason = r["reason"]
        if reason in ("target", "stop"):
            reason = "upper" if (reason == "target") == (r["side"] == 1) else "lower"
        values = tuple(reason if k == "reason" else r[k] for k in PATH)
        check(paths.setdefault(key, values) == values, "inconsistent price path")
        period = next(k for k, (a, b) in PERIODS.items() if a <= day[:4] <= b)
        groups[period, name, scenario].append(r)
    return groups


def account(days, pool, orders, scenario, stats, label):
    """Reapply window, cooldown, capital and risk limits before consuming any outcomes."""
    histogram = replay(days, pool, orders, scenario)
    check(histogram == stats["counts"], f"daily counts {label}")
    cash = high = START
    gross = costs = drawdown = wins = longs = 0
    holds, pnl, counts, plans, windows = [], Counter(), Counter(), Counter(), Counter()
    for r in orders:
        day = r["date"]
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
    done = [r for r in orders if r["reason"] not in ("cancel", "unresolved")]
    best = sum(sorted((pnl[d] for d in days), reverse=True)[:2])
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
        net_without_best_two=(gross - costs - best) / 100,
        lost=sum(r["net"] < 0 for r in done),
        stops=sum(r["net"] < 0 and r["reason"] == "stop" for r in done),
        flipped=sum(r["net"] < 0 <= r["gross"] for r in done),
        predicted=round(fsum(r["forecast"] * r["side"] - r["cost"] for r in done), 2),
    )
    check(
        stats["plans"] == plans and stats["windows"] == [windows[i] for i in range(3)],
        f"plan or window counts {label}",
    )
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


def paired(days, a, b, published, label):
    diff = {d: a[d] - b[d] for d in days}
    expected = interval(days, diff)
    check(
        published["change"] == sum(diff.values()) / 100
        and len(published["ci"]) == 2
        and all(same(x, y) for x, y in zip(expected, published["ci"])),
        f"paired interval {label}",
    )
    return expected


def diagnostics(days, evidence, results, selected, pool):
    """Separate control-account changes from direction changes at identical fills."""
    check(evidence["controls"].keys() == set(CONTROLS), "controls")
    for policy in CONTROLS:
        info = evidence["controls"][policy]
        bounds = paired(days, results[PRIMARY, "normal"], results[policy, "normal"], info, policy)
        if policy == "long":
            long_bound = bounds[0]
        matched = 0
        for r in selected:
            if r["reason"] in ("cancel", "unresolved"):
                continue
            # A flat drift submits nothing, even for the matched-fill comparison.
            side = next(
                (
                    o["side"]
                    for o in pool[policy][r["date"]]
                    if (o["s"], o["plan"]) == (r["s"], r["plan"])
                ),
                0,
            )
            matched += round(100 * r["gross"]) * r["side"] * side - round(100 * r["cost"]) * abs(
                side
            )
        check(info["matched"] == matched / 100, f"matched control {policy}")
    for parent, name in zip(NAMES, NAMES[1:]):
        for scenario in ("normal", "both"):
            paired(
                days,
                results[name, scenario],
                results[parent, scenario],
                evidence["comparisons"][name][scenario],
                f"{name} {scenario}",
            )
    return long_bound


def gates(report, long_bound):
    tables = {k: v[PRIMARY] for k, v in report["periods"].items()}
    final = tables["final"]
    base = final["normal"]
    expected = dict(
        cadence=all(
            1 <= year["frequency"] <= 3 and year["coverage"] >= 0.8
            for t in tables.values()
            for year in t["normal"]["annual"].values()
        ),
        resolved=all(s["unresolved"] == 0 for t in tables.values() for s in t.values()),
        years=all(y["net"] > 0 for y in base["annual"].values()),
        stress=all(s["net"] > 0 for s in final.values()),
        drawdown=base["drawdown"] < 3000,
        net_bound=base["ci"][0] > 0,
        control_bound=long_bound > 0,
    )
    for period in ("development", "validation"):
        expected[period] = min(tables[period][s]["net"] for s in ("normal", "both")) > 0
    check(
        report["gates"].keys() == expected.keys()
        and all(report["gates"][k] is v for k, v in expected.items()),
        "primary gates",
    )


def verify(folder):
    root = Path(folder)
    manifest(root)
    report = read(root / "summary.json")
    check(report["primary"] == PRIMARY, "primary policy")
    pool = candidates(root, report["days"], fits(root))
    groups = ledger(root / "ledger.csv.gz", pool)
    check(report["periods"].keys() == PERIODS.keys(), "periods")
    for period, (first, last) in PERIODS.items():
        days = [day for day in CALENDAR if first <= day[:4] <= last]
        policies = report["periods"][period]
        results = {}
        check(set(policies) == {*NAMES, *CONTROLS}, f"policies {period}")
        for name, table in policies.items():
            scenarios = ("normal",) if name in CONTROLS else SCENARIOS
            check(set(table) == set(scenarios), f"scenarios {name}")
            for scenario in scenarios:
                key = period, name, scenario
                results[name, scenario] = account(
                    days, pool[name], groups[key], scenario, table[scenario], " ".join(key)
                )
        bound = diagnostics(
            days, report["evidence"][period], results, groups[period, PRIMARY, "normal"], pool
        )
        if period == "final":
            gates(report, bound)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model8"))
    try:
        result = verify(cli.parse_args().folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, csv.Error) as exc:
        cli.error(str(exc))
    n = sum(d["offers"] for d in result["days"])
    print(f"Verified hashes, fit dates, forecast arithmetic and rolling limits for {n:,} signals.")
    print("Replayed 72 model accounts and nine controls, monthly intervals and primary gates.")
    print("The private feed and model fits cannot be reconstructed from this release.")
