"""Verify the Model 13 simulation with only Python 3.11+ and the extracted files.

Replay calibration, daily thresholds, forecasts from fitted components, public
marks and settlements, continuous account routing, activity and cash summaries.
Neither the underlying tape, detector completeness nor fitted parameters can
be reconstructed from these files. The supplied manifest is not authenticated.
"""

import argparse
import csv
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
from datetime import date
from itertools import groupby
from math import ceil
from pathlib import Path
from statistics import median

from .m6_verify import DAYS, START, check, file_hash, read, same, session
from .m6c_verify import CALENDAR
from .m12_verify import (
    BOUNDS,
    ENTRY,
    EXIT,
    ID,
    LEDGER,
    PATH,
    SCENARIOS,
    SIDE,
    YEARS,
    account,
    mark,
    rows,
)

FILES = {
    "summary.json",
    "fits.json",
    "offers.csv.gz",
    "calibration.csv.gz",
    "ledger.csv.gz",
    "daily.csv.gz",
}
PRIOR = {"prior.csv.gz", "prior-ledger.csv.gz", "prior-study.json"}
STATUSES = ("sent", "occupied", "halt", "floor", "loss_budget")
DAILY = ["date", "policy", "scenario", "eligible", "fills", "net", "equity", *STATUSES]
POLICIES = ("model", "economic", "rule", "inverse", "shadow")
RECENT = ("2025", "2026")
KEY = ("date", "s", "d", "stage")
LOCK = {"gap", "unresolved"}
OPEN = {"cancel", "unresolved"}
LABELS = [
    "mark",
    "pts",
    *("n_" + s + k for s in SIDE.values() for k in ("exit_s", "reason", "net")),
]
SETUP = (
    "kind rule level origin_s pivot_s turn_s base_trigger visit_s excursion "
    "mark atr band current_atr pts x_clock_cash e_sweep"
).split()
FORECAST = ("p_follow mag_r raw_common_r common_r p_long p_short best_side score edge_r").split()
CALIBRATION = ["year", *ID, *LABELS, *FORECAST]
CONTROLS = ("quick_", "target_", "trail_")
ALTERNATIVES = [s + c + k for s in SIDE.values() for c in CONTROLS for k in EXIT]
MARKS = ["entry", *(k for k in (*PATH, *ALTERNATIVES) if k.endswith("_exit"))]
OFFERS = [
    *ID,
    *SETUP,
    *FORECAST,
    "cutoff",
    "v13_side",
    *(p + k for p, _, _ in SCENARIOS.values() for k in (*PATH, *ALTERNATIVES)),
]


def order(r):
    return r["date"], r["trigger"], -r["edge_r"], r["s"], r["d"], r["stage"]


def key(r):
    return tuple(r[k] for k in KEY)


def cutoff(sorted_edges, k):
    n = len(sorted_edges)
    return sorted_edges[(200 - k) * n // 200] if n else None


def calibrate(batch, days):
    """Replay every candidate tail fraction using only settlement clocks and status."""
    edges = sorted(r["edge_r"] for r in batch)
    check(edges and edges[0] >= 0, "empty or negative calibration history")
    n = len(days)
    paths = [
        (
            r["date"],
            r["trigger"],
            r["edge_r"],
            r["n_" + SIDE[r["best_side"]] + "exit_s"],
            r["n_" + SIDE[r["best_side"]] + "reason"],
        )
        for r in sorted(batch, key=order)
    ]
    best = None
    for k in range(1, 201):
        gate = cutoff(edges, k)
        release, counts = Counter(), Counter()
        for day, trigger, edge, end, reason in paths:
            if edge < gate or trigger < release[day]:
                continue
            release[day] = 82800 if reason in LOCK else end
            if reason not in OPEN:
                counts[day] += 1
        total = sum(counts.values())
        outside = n - sum(1 <= v <= 3 for v in counts.values())
        objective = (5 * total - 9 * n) ** 2 + 25 * n * outside
        if best is None or objective < best["objective"]:
            best = dict(
                k=k,
                n=len(edges),
                sessions=n,
                total=total,
                outside=outside,
                objective=objective,
                cutoff=gate,
            )
    check(best["cutoff"] > 0, "nonpositive calibration cutoff")
    return best


def calibration(root, summary):
    """Index the seed quarter and retain overlaps for comparison against reported offers."""
    by_date = defaultdict(list)
    index = {}
    for r in rows(root, "calibration", CALIBRATION):
        day, y = r["date"], r["year"]
        limit = session(day)
        check(
            str(int(y)) in YEARS
            and int(day[:4]) + 1 == y
            and day[5:7] >= "10"
            and key(r) not in index
            and r["d"] in SIDE
            and r["stage"] in (1, 2)
            and r["best_side"] in SIDE
            and 8 <= r["pts"] <= 20
            and r["pts"] % 0.25 == 0
            and r["mark"] > 0
            and r["mark"] % 0.25 == 0
            and 1200 <= r["s"] <= r["trigger"] <= limit - 1845
            and r["trigger"] % 1 == r["s"] % 1 == 0,
            "calibration session and key",
        )
        forecast(r)
        for side in SIDE.values():
            p = "n_" + side
            end, reason, net = (r[p + k] for k in ("exit_s", "reason", "net"))
            check(
                end % 1 == 0
                and r["trigger"] < end <= limit
                and reason in ("gap", "unresolved", "cancel", "time", "stop")
                and (net is None) == (reason == "unresolved")
                and (reason != "cancel" or net == 0)
                and (reason in OPEN or same(net, (round((net + 3.72) / 1.25) * 125 - 372) / 100)),
                "calibration outcome",
            )
        by_date[day].append(r)
        index[key(r)] = r
    history = {}
    check(summary.keys() == set(YEARS), "calibration coverage")
    for y in YEARS:
        quarter = sorted(d for d in DAYS if f"{int(y) - 1}-10-01" <= d < y)
        sample = [row for d in quarter for row in by_date[d]]
        result = calibrate(sample, quarter)
        for k, v in result.items():
            check(summary[y][k] == v, f"calibration {y} {k}")
        history[y] = deque(([r["edge_r"] for r in by_date[d]] for d in quarter), maxlen=63)
    return index, history


def forecast(r):
    """Combine the direction share and risk-normalized magnitudes before inspecting labels."""
    p, mag = r["p_follow"], r["mag_r"]
    risk = 5 * r["pts"]
    check(0 <= p <= 1 and mag >= 0 and risk > 0, "forecast inputs")
    common = 0.5 * r["raw_common_r"]
    c = common * risk - 3.72
    advantage = (2 * p - 1) * mag
    delta = r["d"] * advantage * risk
    buy, sell = c + delta, c - delta
    best = r["d"] if buy == sell else 1 if buy > sell else -1
    edge = abs(advantage)
    check(
        same(r["common_r"], common)
        and same(r["p_long"], buy)
        and same(r["p_short"], sell)
        and same(r["score"], max(buy, sell) / risk)
        and r["edge_r"] == edge
        and r["best_side"] == best
        and (r["score"] > 0) == (max(buy, sell) > 0),
        "forecast or side",
    )


def decision(r, gate):
    forecast(r)
    take = gate is not None and r["edge_r"] >= gate
    best = r["best_side"]
    check(r["cutoff"] == gate and r["v13_side"] == (best if take else 0), "prior-only gate")


def signal(r, parents, limit):
    """Check pivot chronology, reaction geometry and the corresponding earlier break."""
    d, s, stage, t = (r[k] for k in ("d", "s", "stage", "trigger"))
    origin, pivot, turn, base, visit = (
        r[k] for k in ("origin_s", "pivot_s", "turn_s", "base_trigger", "visit_s")
    )
    check(
        d in SIDE
        and stage in (1, 2)
        and all(v % 1 == 0 for v in (origin, pivot, turn, s, base, visit, t))
        and 1200 <= origin < pivot < turn < s <= base <= t <= limit - 1845
        and r["quality"] in ("aligned", "unverified")
        and r["e_sweep"] == (r["kind"] == "sweep")
        and r["x_clock_cash"] == (55800 <= t < 79200),
        "reaction clocks",
    )
    a, current = r["atr"], r["current_atr"]
    check(
        min(a, current) >= 0.5
        and r["excursion"] == max(3, ceil(16 * a) / 4)
        and r["band"] == ceil(2 * a) / 4
        and r["pts"] == min(20, max(8, ceil(32 * current) / 4)),
        "excursion, band or protective distance",
    )
    move = 1 if r["kind"] in ("break", "hold") else -1
    check(
        r["rule"] == d * move and r["rule"] * (r["mark"] - r["level"]) >= r["excursion"] / 2,
        "reaction side",
    )
    k = s, d
    if stage == 1:
        check(
            k not in parents
            and base == t
            and visit == s
            and r["kind"] in ("break", "reject", "sweep"),
            "first reaction",
        )
        parents[k] = r
    else:
        first = parents.get(k)
        fixed = ("level", "origin_s", "pivot_s", "turn_s", "atr", "base_trigger")
        check(
            first is not None
            and first["kind"] == "break"
            and base < visit <= t
            and r["kind"] in ("hold", "fail")
            and all(r[col] == first[col] for col in fixed),
            "retest chronology",
        )


def exposure(r, path, side, entry, start, end, due, marks, times):
    """Cross-check extrema, drawdown and first stop against other available ES marks."""
    low, high, draw = (r[path + k] for k in BOUNDS)
    gross, hit = r[path + "gross"], r[path + "stop_s"]
    stop = -5 * r["pts"]
    check(
        all(v % 1.25 == 0 for v in (low, high, draw))
        and low <= min(0, gross) <= max(0, gross) <= high
        and max(-low, high - gross) <= draw <= high - low
        and (hit is None or low <= stop),
        "marked exposure",
    )
    peak = 0
    for t in times[bisect_right(times, start) : bisect_right(times, end)]:
        value = side * 5 * (marks[t] - entry)
        check(low <= value <= high and peak - value <= draw, "known path mark")
        peak = max(peak, value)
        if t < min(end, due) and (hit is None or t <= hit):
            check((value <= stop) == (hit == t), "known stop crossing")


def settlement(r, prefix, delay, fee, limit, marks, times):
    trigger = r["trigger"]
    start, entry = (r[prefix + k] for k in ENTRY)
    fixed = prefix + "fixed_"
    if start is None:
        check(entry is None, "price without fill")
    else:
        ready = trigger + delay
        check(
            start % 1 == 0
            and ready <= start < ready + 10
            and times[bisect_left(times, ready)] == start,
            "entry delay",
        )
    due = min(trigger + 7200, limit - 30)
    for tag, side in (("fixed_", 1), ("long_", 1), ("short_", -1)):
        base = prefix + tag
        hit = r.get(base + "stop_s")
        if hit is not None:
            check(hit % 1 == 0 and start < hit < min(due, r[base + "exit_s"]), "stop clock")
        for control in ("",) if tag == "fixed_" else ("", *CONTROLS):
            path = base + control
            end, price, reason, gross, net = (r[path + k] for k in EXIT)
            bounds = [r[path + k] for k in BOUNDS] if not control and path != fixed else []
            check(
                end % 1 == 0
                and trigger < end <= r[base + "exit_s"] <= r[fixed + "exit_s"] <= limit,
                "settlement clock",
            )
            if start is None:
                check(
                    reason == "cancel"
                    and price is hit is None
                    and gross == net == 0
                    and all(v == 0 for v in bounds)
                    and end == r[fixed + "exit_s"],
                    "cancellation",
                )
                continue
            check(start < end, "exit before entry")
            deadline = trigger + 600 if control == "quick_" else due
            stopped = hit is not None and hit + delay // 2 <= deadline
            if reason in LOCK:
                check(
                    all(r[path + k] == r[fixed + k] for k in ("exit", "exit_s", "reason")),
                    "gap or unresolved settlement",
                )
            elif reason in ("target", "trail"):
                check(
                    control == reason + "_"
                    and start + delay // 2 < end < deadline + 10
                    and (
                        r[base + "reason"] == "unresolved"
                        or (
                            r[base + "high"] >= r["pts"] * 5
                            and (reason != "trail" or r[base + "intra_drawdown"] >= r["pts"] * 5)
                        )
                    ),
                    "alternative exit",
                )
            else:
                ready = hit + delay // 2 if stopped else deadline
                check(
                    reason == ("stop" if stopped else "time")
                    and ready <= end < ready + 10
                    and times[bisect_left(times, ready)] == end,
                    "exit delay or priority",
                )
            if reason == "unresolved":
                check(
                    end == limit
                    and price is gross is net is None
                    and all(v is None for v in bounds),
                    "unresolved amounts",
                )
                continue
            check(
                end < limit
                and gross == side * (price - entry) * 5
                and net == (gross * 100 - fee) / 100,
                "settlement amount",
            )
            if bounds:
                exposure(r, path, side, entry, start, end, due, marks, times)


def paths(day, batch):
    limit = session(day)
    marks = {}
    for r in batch:
        mark(marks, r["trigger"], r["mark"])
        mark(marks, r["pivot_s"], r["level"])
        for p, _, _ in SCENARIOS.values():
            for k in MARKS:
                if r[p + k] is not None:
                    mark(marks, r[p + k + "_s"], r[p + k])
    times = sorted(marks)
    for r in batch:
        reaction(r, marks, times)
        for p, delay, fee in SCENARIOS.values():
            settlement(r, p, delay, fee, limit, marks, times)
        check(r["n_fixed_exit_s"] == r["z_fixed_exit_s"], "different fixed clocks")
        if r["z_entry_s"] is not None:
            check(
                r["n_entry_s"] <= r["z_entry_s"]
                and r["n_fixed_exit"] == r["z_fixed_exit"]
                and r["n_fixed_reason"] == r["z_fixed_reason"],
                "different fixed settlements",
            )


def reaction(r, marks, times):
    """Reject a claimed first crossing contradicted by another published observation."""

    def offset(t):
        return r["d"] * (marks[t] - r["level"])

    contact, visit, band = r["s"], r["visit_s"], r["band"]
    if r["stage"] == 1:
        before = times[bisect_left(times, r["turn_s"]) : bisect_left(times, contact)]
        check(
            all(offset(t) < -band for t in before)
            and (contact not in marks or offset(contact) >= -band),
            "first contact",
        )
    else:
        before = times[bisect_right(times, r["base_trigger"]) : bisect_left(times, visit)]
        check(
            all(offset(t) > band for t in before) and (visit not in marks or offset(visit) <= band),
            "first retest",
        )
    pending = times[bisect_left(times, visit) : bisect_left(times, r["trigger"])]
    check(
        all(abs(offset(t)) < r["excursion"] / 2 for t in pending)
        and (r["kind"] != "reject" or all(offset(t) <= band for t in pending)),
        "known reaction crossing",
    )


class Census:
    """Accumulate public labels that will enter each successive annual fit."""

    def __init__(self):
        self.days = defaultdict(set)
        self.growth = defaultdict(Counter)
        self.scored = Counter()

    def add(self, r):
        day = r["date"]
        year = str(int(day[:4]) + 1 + (day[5:7] >= "10"))
        growth = self.growth[year]
        growth["input_n"] += 1
        a, b = r["n_long_net"], r["n_short_net"]
        if a is None or b is None:
            growth["unresolved"] += 1
        else:
            self.days[year].add(day)
            growth["n"] += 1
            growth["contrast_n"] += a != b
            growth["contrast_mass_r"] += abs(a - b) / (10 * r["pts"])

    def audit(self, fits, quarters):
        check(fits.keys() == set(YEARS), "annual fit coverage")
        features = fits["2021"]["features"]
        check(
            len(features) == len(set(features)) == 94
            and features[:4] == ["d", "atr", "current_atr", "stage"]
            and features[-1] == "pts"
            and all(k.startswith(("g_", "e_", "x_")) for k in features[4:-1]),
            "predictor inventory",
        )
        previous = None
        for year in YEARS:
            f = fits[year]
            check(
                f["year"] == int(year)
                and f["cutoff"] == f"{int(year) - 1}-10-01"
                and "2020-01-01" <= f["first"] <= f["latest"] < f["cutoff"]
                and 1 <= f["months"] <= f["days"] <= f["n"]
                and 0 <= f["contrast_n"] <= f["n"]
                and f["contrast_mass_r"] >= 0
                and f["input_n"] == f["n"] + f["unresolved"] >= f["n"]
                and f["calibration_n"] == quarters[year]["n"]
                and f["scored"] == f["calibration_n"] + f["eval_n"]
                and 0 <= f["extra_scored"] < f["eval_n"]
                and f["eval_n"] == self.scored[year] + f["extra_scored"],
                f"fit dates or population {year}",
            )
            session(f["first"])
            session(f["latest"])
            check(
                f["features"] == features
                and f["common_shrink"] == 0.5
                and f["losses"]
                == dict(direction="log_loss", magnitude="poisson", common="squared_error")
                and f["params"]
                == dict(
                    max_iter=48,
                    learning_rate=0.04,
                    max_leaf_nodes=4,
                    min_samples_leaf=80,
                    max_bins=31,
                    l2_regularization=20.0,
                    random_state=13026,
                    early_stopping=False,
                ),
                f"fit specification {year}",
            )
            if previous is not None:
                days, change = self.days[year], self.growth[year]
                change["days"] = len(days)
                change["months"] = len({d[:7] for d in days})
                check(
                    f["first"] == previous["first"] and f["latest"] == max(days),
                    f"training endpoints {year}",
                )
                for k in (
                    "days",
                    "months",
                    "input_n",
                    "n",
                    "unresolved",
                    "contrast_n",
                    "contrast_mass_r",
                ):
                    check(same(f[k], previous[k] + change[k]), f"training growth {year} {k}")
            previous = f


def dispatch(batch, balances, orders, routing):
    """Chronological replay for one date. Settle only after a binding selection."""
    release, daily, locked = Counter(), Counter(), set()
    for r in sorted(batch, key=order):
        model = r["v13_side"]
        rule = r["rule"] if model else 0
        choices = dict(
            model=model,
            economic=r["best_side"] if r["score"] > 0 else 0,
            rule=rule,
            inverse=-rule,
            shadow=model,
        )
        for policy, side in choices.items():
            if not side or (policy, "normal") not in orders:
                continue
            for scenario, (prefix, _, fee) in SCENARIOS.items():
                book = policy, scenario
                risk = round(500 * r["pts"]) + fee
                status = "sent"
                if book in locked:
                    status = "halt"
                elif r["trigger"] < release[book]:
                    status = "occupied"
                elif policy != "shadow" and risk > balances[book] - 2_000_000:
                    status = "floor"
                elif policy != "shadow" and risk > min(12_000, 30_000 + daily[book]):
                    status = "loss_budget"
                routing[policy, scenario, r["date"]][status] += 1
                if status != "sent":
                    continue
                path = prefix + SIDE[side]
                reason = r[path + "reason"]
                release[book] = r[path + "exit_s"]
                if reason in LOCK:
                    locked.add(book)
                cost = 0 if reason in OPEN else fee
                net = round(100 * (r[path + "gross"] or 0)) - cost
                daily[book] += net
                balances[book] += net
                orders[book].append(
                    dict(
                        policy=policy,
                        scenario=scenario,
                        side=side,
                        risk=risk / 100,
                        cost=cost / 100,
                        pts=r["pts"],
                        **{k: r[k] for k in ID},
                        **{k: r[prefix + k] for k in ENTRY},
                        **{k: r[path + k] for k in (*EXIT, *BOUNDS)},
                    )
                )


def activity(counts, days):
    """Use scheduled dates, including zero-fill days. The final bin is open-ended."""
    n = len(days)
    values = [counts[d] for d in days]
    hist = [0] * 5
    for v in values:
        hist[min(4, v)] += 1
    inside = sum(hist[1:4])
    good = [1 <= v <= 3 for v in values]
    width = min(60, n)
    rolling = [sum(good[i : i + width]) for i in range(n - width + 1)]
    return {
        "hist": hist,
        "in_band": inside,
        "share": inside / n,
        "median": median(values),
        "maximum": max(values),
        "rolling_min": min(rolling),
        "rolling_max": max(rolling),
        "pass": n <= sum(values) <= 3 * n and inside * 2 > n,
    }


def accounts(root, report, orders, *, prior=False):
    stats = {"model": report["accounts"]} if prior else report["accounts"]
    policies = {"model"} if prior else set(POLICIES)
    check(
        stats.keys() == policies and all(a.keys() == SCENARIOS.keys() for a in stats.values()),
        "account coverage",
    )
    ledger = rows(root, "prior-ledger" if prior else "ledger", LEDGER)
    for (p, s), expected in orders.items():
        label = f"{p} {s}"
        for dispatch_row in expected:
            actual = next(ledger, None)
            check(actual is not None, f"missing {label} order")
            for k, v in dispatch_row.items():
                check(
                    actual[k] == v, f"{label} {dispatch_row['date']} {dispatch_row['trigger']} {k}"
                )
        a = stats[p][s]
        account(a, expected, label)
        recent = [r for r in expected if r["date"].startswith(RECENT)]
        account(a["recent"], recent, label + " recent", year=RECENT)
        counts = Counter(r["date"] for r in expected if r["reason"] not in OPEN)
        for period, record in [("", a), (RECENT, a["recent"]), *a["annual"].items()]:
            days = [d for d in CALENDAR if d.startswith(period)]
            check(record["activity"] == activity(counts, days), f"activity {label} {period}")
    check(next(ledger, None) is None, "surplus ledger rows")
    check(report["verdict"] == verdict(stats["model"]), "overall verdict")


def overlay(batch, prior):
    """Change only the chosen side, preserving all gates, rankings and outcome fields."""
    for r in batch:
        extra = next(prior, None)
        check(extra is not None and all(extra[k] == r[k] for k in ID), "prior alignment")
        directional = r["p_follow"] if r["d"] == 1 else 1 - r["p_follow"]
        blend = (extra["prior_long"] + directional) / 2
        side = r["best_side"] if blend == 0.5 else 1 if blend > 0.5 else -1
        check(
            0 <= extra["prior_long"] <= 1
            and extra["blend_long"] == blend
            and extra["prior_side"] == side,
            "prior blend",
        )
        if r["v13_side"]:
            yield r | {"v13_side": side}


def verdict(results):
    ordinary = results["normal"]
    pace = ordinary["activity"]["pass"] and ordinary["recent"]["activity"]["pass"]
    financial = {}
    for scenario, a in results.items():
        passed = dict(
            net=a["net"] > 0,
            concentration=a["ex_two"] > 0,
            years=sum(v["net"] > 0 for v in a["annual"].values()) >= 4,
            complete=a["unresolved"] == 0,
            uncertainty=a["ci"][0] > 0,
        )
        financial[scenario] = {**passed, "pass": all(passed.values())}
    return {
        "activity": pace,
        "economics": financial,
        "pass": pace and all(v["pass"] for v in financial.values()),
    }


def daily(root, report, offers, orders, routing):
    """Reconcile all scheduled dates, carrying ending balances across year boundaries."""
    stream = rows(root, "daily", DAILY)
    statuses = {}
    for (p, s), attempts in orders.items():
        fills = Counter()
        net = Counter()
        for r in attempts:
            if r["reason"] not in OPEN:
                fills[r["date"]] += 1
                net[r["date"]] += round(r["net"] * 100)
        cash = START
        counts = Counter()
        for day in CALENDAR:
            row = next(stream, None)
            cash += net[day]
            expected = routing[p, s, day]
            counts.update(expected)
            check(
                row is not None
                and (row["policy"], row["scenario"], row["date"]) == (p, s, day)
                and row["eligible"] == offers[day]
                and row["fills"] == fills[day]
                and row["net"] == net[day] / 100
                and row["equity"] == cash / 100
                and all(row[k] == expected[k] for k in STATUSES)
                and statuses.setdefault(day, row["coverage"]) == row["coverage"],
                f"daily {p} {s} {day}",
            )
        check(report["routing"][p][s] == dict(counts), f"routing {p} {s}")
    check(next(stream, None) is None, "surplus daily records")
    for day, status in statuses.items():
        d = date.fromisoformat(day)
        friday = 15 + (4 - d.replace(day=15).weekday()) % 7
        roll = d.month % 3 == 0 and 2 <= friday - d.day <= 8
        check(
            status in ("roll", "missing", "tape")
            and (status == "roll") == roll
            and (status == "tape" or not offers[day]),
            f"eligibility {day}",
        )
    for y in YEARS:
        coverage = report["coverage"][y]
        days = [d for d in CALENDAR if d.startswith(y)]
        flags = Counter(statuses[d] for d in days)
        check(
            coverage["scheduled"] == len(days)
            and coverage["roll"] == flags["roll"]
            and coverage["tapes"] == flags["tape"]
            and coverage.get("missing", 0) == flags["missing"]
            and coverage["eligible"] == sum(offers[d] for d in days)
            and coverage["active"] == sum(offers[d] > 0 for d in days),
            f"coverage {y}",
        )


def verify(folder):
    root = Path(folder)
    manifest = root / "sha256.json"
    check(manifest.is_file() and not manifest.is_symlink(), "manifest path")
    hashes = read(manifest)
    check(FILES <= hashes.keys() and manifest.name not in hashes, "manifest inventory")
    for name, expected in hashes.items():
        check(file_hash(root, name) == expected, name)
    report = read(root / "summary.json")
    check(report["days"] == CALENDAR, "scheduled dates")
    index, histories = calibration(root, report["calibration"])
    census = Census()
    for k in list(index):
        if k[0].startswith("2020"):
            census.add(index.pop(k))
    orders = {(p, s): [] for p in POLICIES for s in SCENARIOS}
    balances = dict.fromkeys(orders, START)
    prior = None
    if (root / "prior-study.json").exists() or (root / "prior-ledger.csv.gz").exists():
        check(PRIOR <= hashes.keys(), "incomplete prior files")
        prior = rows(root, "prior", [*ID, "prior_long", "blend_long", "prior_side"])
        other_orders = {("model", s): [] for s in SCENARIOS}
        other_balances = dict.fromkeys(other_orders, START)
    routing = defaultdict(Counter)
    offers = Counter()
    stream = groupby(rows(root, "offers", OFFERS), lambda r: r["date"])
    date_key, group = next(stream, (None, None))
    for day in CALENDAR:
        year = day[:4]
        history = histories[year]
        gate = cutoff(
            sorted(v for values in history for v in values), report["calibration"][year]["k"]
        )
        batch = []
        if date_key == day:
            batch = list(group)
            date_key, group = next(stream, (None, None))
        history.append([r["edge_r"] for r in batch])
        if not batch:
            continue
        check(gate is not None and gate > 0, "missing prior threshold")
        check(
            len({key(r) for r in batch}) == len(batch) and batch == sorted(batch, key=order),
            f"event order or duplicates {day}",
        )
        limit, parents = session(day), {}
        for r in batch:
            signal(r, parents, limit)
            decision(r, gate)
            if year < "2026" and day[5:7] >= "10":
                cal = index.pop(key(r), None)
                check(
                    cal is not None and all(cal[k] == r[k] for k in (*ID, *LABELS)),
                    f"calibration overlap {day}",
                )
            census.add(r)
        paths(day, batch)
        offers[day] = len(batch)
        census.scored[year] += len(batch)
        dispatch(batch, balances, orders, routing)
        if prior is not None:
            dispatch(overlay(batch, prior), other_balances, other_orders, defaultdict(Counter))
    check(not index and date_key is None, "extra calibration or unscheduled offer")
    census.audit(read(root / "fits.json"), report["calibration"])
    daily(root, report, offers, orders, routing)
    accounts(root, report, orders)
    if prior is not None:
        check(next(prior, None) is None, "surplus prior rows")
        accounts(root, read(root / "prior-study.json"), other_orders, prior=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model13"))
    args = cli.parse_args()
    try:
        result = verify(args.folder)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        EOFError,
        csv.Error,
        OverflowError,
    ) as exc:
        cli.error(str(exc))
    n = sum(result["coverage"][y]["eligible"] for y in YEARS)
    print(f"Verified {n:,} decisions, six calibrations and ten continuous one-MES accounts.")
    if (args.folder / "prior-study.json").is_file():
        print("Verified the additional pair of blended-direction accounts.")
    print("Private prices, omitted signals and fitted parameters cannot be verified here.")
