"""Replay the published Models 10–12 decisions and one-MES accounts offline.

The hashes establish consistency with the supplied manifest. The exported rows
cannot prove data provenance, completeness of the detector, first touches between
reported marks, the 2020 training population or how a model was fitted.
"""

import argparse
import csv
import gzip
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import groupby
from math import ceil, isfinite
from pathlib import Path
from statistics import median

from .m6_verify import START, check, compare, file_hash, interval, read, same, session
from .m6c_verify import CALENDAR

POLICIES = ("follow", "fade", "v10", "confirmed", "geometry", "always", "v11", "late", "v12")
BOOST_POLICIES = ("always", "v11", "late", "v12")
SCENARIOS = {"normal": ("n_", 6, 372), "both": ("z_", 12, 622)}
SIDE = {1: "long_", -1: "short_"}
YEARS = tuple(str(y) for y in range(2021, 2027))
FILES = {"offers.csv.gz", "ledger.csv.gz", "summary.json", "fits.json", "challenge.json"}
SUPPLEMENT = {
    "boost.csv.gz",
    "boost-ledger.csv.gz",
    "boost.json",
    "boost-fits.json",
    "seed.json",
    "boost-extra.csv.gz",
    "boost-challenge.json",
    "boost-seconds.json",
    "boost-trades.json",
    "scale.json",
    "scale-control.json",
    "scale-research.json",
    "seconds.json",
    "trades.json",
}
ID = "date s d stage trigger".split()
ENTRY = ("entry_s", "entry")
EXIT = ("exit_s", "exit", "reason", "gross", "net")
BOUNDS = ("low", "high", "intra_drawdown")
FLAGS = ("x_clock_cash", "x_level_near", "placebo_level_near")
PLAN = [*"mark level atr kind rule pts g_speed_change g_eff_change".split(), *FLAGS]
SCORES = (
    "p_long p_short best_side trade_side train_n p_wait wait_n wait v12_side "
    "geom_long geom_short geom_side geom_trade"
).split()
PATH = [
    *ENTRY,
    *("fixed_" + k for k in EXIT),
    *(side + k for side in SIDE.values() for k in (*EXIT, *BOUNDS, "stop_s")),
]
OFFERS = [*ID, *PLAN, *SCORES, *(p + k for p, _, _ in SCENARIOS.values() for k in PATH)]
BOOST = [*ID, *(k for k in SCORES if not k.startswith("geom_"))]
LEDGER = ["policy", "scenario", *ID, "side", *ENTRY, *EXIT, "cost", "risk", "pts", *BOUNDS]
TEXT = {"date", "kind", "policy", "scenario"}


def rows(folder, name, columns):
    with gzip.open(folder / (name + ".csv.gz"), "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        check(len(header) == len(set(header)) and set(columns) <= set(header), f"{name} columns")
        numeric = [k for k in columns if k not in TEXT and not k.endswith("reason")]
        for line in reader:
            r = dict(zip(header, line, strict=True))
            for k in ("wait", *FLAGS):
                if r.get(k) in ("True", "False"):
                    r[k] = int(r[k] == "True")
            for k in numeric:
                v = None if r[k] == "" else float(r[k])
                if v is not None and not isfinite(v):
                    raise ValueError(f"Nonfinite {k} in {name}, row {reader.line_num}")
                r[k] = v
            yield r


def mark(marks, t, price):
    check(price > 0 and price % 0.25 == 0 and marks.setdefault(t, price) == price, "ES mark")


def decision(r, parent, limit):
    """Reconstruct the stage-specific rule and scores before reading any outcomes."""
    s, d, t, stage = (r[k] for k in ("s", "d", "trigger", "stage"))
    a, level = r["atr"], r["level"]
    check(
        all(r[k] in (0, 1) for k in FLAGS) and r["x_clock_cash"] == (55800 <= t < 79200),
        "clock and reference indicators",
    )
    check(
        d in SIDE
        and s % 1 == t % 1 == 0
        and 1200 <= s <= limit - 645
        and level > 0
        and level % 0.25 == 0
        and a >= 0.5
        and r["pts"] == ceil(min(80, max(12, 8 * a))) / 4,
        "parent plan",
    )
    band = ceil(a) / 4
    offset = d * (r["mark"] - level)
    if stage == 0:
        check(parent is None and t == s and r["kind"] == "return" and offset >= -band, "return")
        speed, eff = r["g_speed_change"], r["g_eff_change"]
        vote = 1 if min(speed, eff) > 0 else -1 if max(speed, eff) < 0 else 0
        check(r["rule"] == vote * d, "attack vote")
        check(r["p_wait"] is not None, "missing wait score")
        wait = r["p_wait"] > max(0, r["p_long"], r["p_short"])
        checked = not wait
    else:
        check(
            stage == 1
            and parent is not None
            and all(
                r[k] == parent[k]
                for k in ("s", "d", "level", "atr", "pts", "g_speed_change", "g_eff_change")
            )
            and r["p_wait"] is None,
            "recheck parent",
        )
        vote = {"break": 1, "reject": -1, "timeout": 0}[r["kind"]]
        check(
            r["rule"] == vote * d
            and (18 <= t - s <= 120 and vote * offset > band if vote else 120 <= t - s < 130),
            "recheck timing or vote",
        )
        wait = False
        checked = parent["wait"]
    check(r["wait"] == wait, "wait choice")
    for prefix, side, trade in (
        ("p_", "best_side", "trade_side"),
        ("geom_", "geom_side", "geom_trade"),
    ):
        a, b = r[prefix + "long"], r[prefix + "short"]
        if stage and prefix == "geom_":
            check(a is b is None and r[side] == r[trade] == 0, "geometry scope")
            continue
        best = d if a == b else 1 if a > b else -1
        check(r[side] == best and r[trade] == (best if max(a, b) > 0 else 0), "forecast side")
    check(r["v12_side"] == (r["trade_side"] if checked else 0), "sequential choice")


def settlement(r, prefix, delay, fee, limit, marks, times):
    """Audit fills against clocks, cash, path bounds and other published observations."""
    start, entry = r[prefix + "entry_s"], r[prefix + "entry"]
    due = r["s"] + 600
    if start is None:
        check(entry is None, "price without entry")
    else:
        earliest = r["trigger"] + delay
        check(
            start % 1 == 0
            and earliest <= start < earliest + 10
            and times[bisect_left(times, earliest)] == start,
            "entry delay",
        )
    fixed = prefix + "fixed_"
    for tag, side in (("fixed_", 1), ("long_", 1), ("short_", -1)):
        key = prefix + tag
        end, price, reason, gross, net = (r[key + field] for field in EXIT)
        hit = r.get(key + "stop_s")
        bounds = tuple(r[key + field] for field in BOUNDS) if tag != "fixed_" else ()
        check(
            end % 1 == 0 and r["trigger"] < end <= limit and end <= r[fixed + "exit_s"],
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
        if hit is not None:
            check(hit % 1 == 0 and start < hit < min(end, due), "stop trigger")
        stopped = hit is not None and hit + delay // 2 <= due
        if not stopped or reason in ("gap", "unresolved"):
            check(
                end == r[fixed + "exit_s"]
                and price == r[fixed + "exit"]
                and reason == r[fixed + "reason"],
                "fixed path disagreement",
            )
        if reason == "unresolved":
            check(
                end == limit and price is gross is net is None and all(v is None for v in bounds),
                "unresolved position",
            )
            continue
        check(
            end < limit
            and gross == side * (price - entry) * 5
            and net == (gross * 100 - fee) / 100,
            "settlement amount",
        )
        if reason != "gap":
            ready = hit + delay // 2 if stopped else due
            check(
                reason == ("stop" if stopped else "time")
                and ready <= end < ready + 10
                and times[bisect_left(times, ready)] == end,
                "exit delay or priority",
            )
        if bounds:
            low, high, draw = bounds
            check(
                all(x % 1.25 == 0 for x in bounds)
                and low <= min(0, gross) <= max(0, gross) <= high
                and max(-low, high - gross) <= draw <= high - low
                and (hit is None or low <= -5 * r["pts"]),
                "marked exposure",
            )
            peak = 0
            for t in times[bisect_right(times, start) : bisect_right(times, end)]:
                gain = side * (marks[t] - entry) * 5
                check(low <= gain <= high and peak - gain <= draw, "known path mark")
                peak = max(peak, gain)
                if t < min(due, end) and (hit is None or t <= hit):
                    check((gain <= -5 * r["pts"]) == (hit == t), "known stop crossing")


def paths(day, batch):
    limit = session(day)
    marks = {}
    for r in batch:
        mark(marks, r["trigger"], r["mark"])
        for p, _, _ in SCENARIOS.values():
            for key in ("entry", "long_exit", "short_exit", "fixed_exit"):
                if r[p + key] is not None:
                    mark(marks, r[p + key + "_s"], r[p + key])
    times = sorted(marks)
    for r in batch:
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


def fit_table(info, main_features=None):
    """Check the predeclared inputs and training dates, including the initial half year."""
    check(info["seed"] == 12026 and info["min_months"] == 6, "model settings")
    tasks = ["now", "later", "wait"]
    full = info["features"]["full"]
    if main_features is None:
        tasks.append("geometry")
        check(info["trees"] == 48 and info["cap"] == 4, "primary fit settings")
        geom = info["features"]["geometry"]
        check(
            len(set(full)) == len(full)
            and full[:2] == ["d", "atr"]
            and geom == [c for c in full if c in ("d", "atr") or c.startswith(("g_", "x_clock_"))]
            and full[: len(geom)] == geom
            and len(full) > len(geom)
            and all(c.startswith(("g_", "x_")) for c in full[2:]),
            "feature inventory",
        )
    else:
        check(full == main_features, "supplementary input alignment")
        check(
            info["params"]
            == dict(
                loss="squared_error",
                max_iter=64,
                learning_rate=0.06,
                max_leaf_nodes=7,
                min_samples_leaf=200,
                max_bins=63,
                l2_regularization=100,
                random_state=12026,
                early_stopping=False,
            ),
            "supplementary estimator settings",
        )
    fits = {}
    for fit in info["fits"]:
        cutoff, task = fit["cutoff"], fit["task"]
        year = cutoff[:4]
        key = year, task
        check(
            key not in fits
            and fit["trained"] is True
            and (cutoff == "2020-07-01" if year == "2020" else cutoff == year + "-01-01")
            and "2020-01-01" <= fit["first"] <= fit["latest"] < cutoff
            and (task != "wait" or fit["first"] >= "2020-07-01")
            and 6 <= fit["months"] <= fit["days"] <= fit["n"]
            and 0 <= fit["extra_scored"] < fit["scored"]
            and all(type(fit[k]) is int for k in ("months", "days", "n", "scored", "extra_scored")),
            "fit cutoff or sample",
        )
        session(fit["first"])
        session(fit["latest"])
        fits[key] = fit
    expected = {(y, k) for y in YEARS for k in tasks}
    check(fits.keys() == expected | {("2020", "later")}, "fit schedule")
    return fits


def training(day, batch, fits, history, scored):
    """Count complete *ordinary* labels. A missing or skipped recheck is a known zero."""
    year = day[:4]
    limit = session(day)
    last = ()
    for key, group in groupby(batch, lambda r: (r["s"], r["d"])):
        check(key > last, "parent order")
        last = key
        pair = list(group)
        check(len(pair) <= 2, "duplicate recheck")
        parent = pair[0]
        wait_known = True
        for stage, r in enumerate(pair):
            check(r["stage"] == stage, "stage order")
            decision(r, parent if stage else None, limit)
            task = "later" if stage else "now"
            check(
                r["train_n"] == fits[year, task]["n"]
                and r["wait_n"] == (0 if stage else fits[year, "wait"]["n"]),
                "prediction training population",
            )
            scored[year, task] += 1
            if r["n_long_net"] is not None and r["n_short_net"] is not None:
                history[year, task][day] += 1
            if stage and r["trade_side"]:
                wait_known = r["n_" + SIDE[r["trade_side"]] + "net"] is not None
        if wait_known:
            history[year, "wait"][day] += 1


def check_fits(fits, history, scored):
    fields = ("first", "latest", "n", "days", "months", "scored", "extra_scored")
    check(
        fits["2020", "later"]["n"] < fits["2021", "later"]["n"],
        "recheck seed population",
    )
    for year in YEARS:
        for task in ("now", "later", "wait", "geometry"):
            if (year, task) not in fits:
                continue
            f = fits[year, task]
            count = scored[year, "later" if task == "later" else "now"]
            check(f["scored"] - f["extra_scored"] == count > 0, "forecast coverage")
            if task == "geometry":
                check(all(f[k] == fits[year, "now"][k] for k in fields), "geometry cohort")
                continue
            if year == "2021":
                continue
            prior = str(int(year) - 1)
            base = fits[prior, task]
            days = history[prior, task]
            check(
                f["n"] == base["n"] + sum(days.values())
                and f["first"] == base["first"]
                and f["latest"] == max(days)
                and f["days"] == base["days"] + len(days)
                and f["months"] == base["months"] + len({day[:7] for day in days}),
                f"training growth {task} {year}",
            )


def check_seed(record, fits, *, clipped):
    """Reconcile aggregate H2 2020 labels without treating them as a public tape."""
    seed = fits["2020", "later"]
    selected, resolved, canceled = (record[k] for k in ("selected", "resolved", "cancelled"))
    check(
        0 <= canceled <= resolved <= selected <= record["rechecks"] <= record["parents"]
        and 0 <= record["nonzero_dates"] <= record["selected_dates"] <= selected
        and record["nonzero"] == resolved - canceled
        and record["unresolved"] == selected - resolved
        and fits["2021", "wait"]["n"] == record["parents"] - record["unresolved"]
        and record["rechecks"] == seed["scored"] - seed["extra_scored"],
        "wait seed counts",
    )
    for field in ("net", "training_net"):
        cents = round(record[field] * 100)
        check(
            same(cents / 100, record[field])
            and (cents + 372 * record["nonzero"]) % 125 == 0
            and (record["nonzero"] or cents == 0),
            f"seed {field}",
        )
    check(clipped or record["net"] == record["training_net"], "unclipped seed")


def wait_support(record, replay):
    """Trace each annual wait sample to recorded choices, including exact zeros."""
    check_seed(record, replay.fits, clipped=True)
    choices = record["selection"]
    check(
        len(choices) == record["selected"]
        and len({r["date"] for r in choices}) == record["selected_dates"]
        and all(
            "2020-07-01" <= r["date"] < "2021" and r["side"] in SIDE and r["forecast"] > 0
            for r in choices
        ),
        "seed choices",
    )
    nonzero = record["nonzero"]
    check(record["annual"].keys() == set(YEARS), "annual wait coverage")
    for year in YEARS:
        annual = record["annual"][year]
        events = replay.support[year]
        check(
            annual["n"] == replay.fits[year, "wait"]["n"]
            and annual["parents"] == replay.scored[year, "now"]
            and annual["nonzero"] == nonzero
            and all(
                annual[k] == events[k]
                for k in ("wait", "later_selected", "later_nonzero", "max_wait")
            ),
            f"wait support {year}",
        )
        nonzero += events["later_nonzero"]


def coverage(report, scored, dates, states):
    """Reconcile the denominators for decisions, including all skipped parents."""
    counts = report["counts"]
    missing = report["dates"]
    check(
        len(set(missing)) == len(missing) == counts["missing"]
        and set(missing) <= set(CALENDAR) - dates
        and len(dates) == counts["active"]
        and counts["scheduled"] == len(CALENDAR)
        and counts["tapes"] + counts["roll"] + counts["missing"] == len(CALENDAR),
        "calendar coverage",
    )
    for task, key in (("now", "parents"), ("later", "rechecks")):
        for year in YEARS:
            part = report["by_part"][year]
            check(
                scored[year, task] == part[key]
                and part["scheduled"] == sum(d.startswith(year) for d in CALENDAR)
                and part["active"] == sum(d.startswith(year) for d in dates),
                f"{year} {key}",
            )
        check(sum(scored[y, task] for y in YEARS) == counts[key], f"total {key}")
    check(
        report["aligned"] + report["unverified"] == counts["parents"]
        and report["kinds"] == {k: states[k] for k in ("break", "reject", "timeout")}
        and report["skipped"] == counts["parents"] - states["waited"] - states["now"],
        "decision counts",
    )


def choices(r):
    if r["stage"]:
        return {"confirmed": r["rule"], "late": r["trade_side"], "v12": r["v12_side"]}
    return {
        "follow": r["d"],
        "fade": -r["d"],
        "v10": r["rule"],
        "geometry": r["geom_trade"],
        "always": r["best_side"],
        "v11": r["trade_side"],
        "v12": r["v12_side"],
    }


def dispatch(day, batch, balances, orders):
    """Route by actual decision time. No capital is reserved while observing a recheck."""
    daily, release = Counter(), Counter()
    for r in sorted(batch, key=lambda row: (row["trigger"], row["s"], row["d"])):
        for policy, side in choices(r).items():
            if not side or (policy, "normal") not in orders:
                continue
            for scenario, (prefix, _, fee) in SCENARIOS.items():
                key = policy, scenario
                risk = round(r["pts"] * 500) + fee
                if r["trigger"] < release[key] or risk > min(
                    12_000, 30_000 + daily[key], balances[key] - 2_000_000
                ):
                    continue
                path = prefix + SIDE[side]
                reason, end = r[path + "reason"], r[path + "exit_s"]
                release[key] = 82800 if reason in ("gap", "unresolved") else end
                cost = 0 if reason in ("cancel", "unresolved") else fee
                net = round(100 * (r[path + "gross"] or 0)) - cost
                daily[key] += net
                balances[key] += net
                order = dict(
                    policy=policy,
                    scenario=scenario,
                    side=side,
                    risk=risk / 100,
                    cost=cost / 100,
                    pts=r["pts"],
                    **{k: r[k] for k in ID},
                )
                order.update({k: r[prefix + k] for k in ENTRY})
                order.update({k: r[path + k] for k in (*EXIT, *BOUNDS)})
                orders[key].append(order)


def account(stats, orders, label, *, year=None):
    """Compute marked and settlement drawdown in cents, charging costs upon entry."""
    days = CALENDAR if year is None else [d for d in CALENDAR if d.startswith(year)]
    daily = Counter()
    done = [r for r in orders if r["reason"] not in ("cancel", "unresolved")]
    high = marked_high = cash = START
    gross = fees = draw = marked = 0
    for r in done:
        fee, net = round(100 * r["cost"]), round(100 * r["net"])
        low, top, intra = (round(100 * r[k]) for k in BOUNDS)
        marked = max(marked, marked_high - (cash + low - fee), intra)
        marked_high = max(marked_high, cash + top - fee)
        cash += net
        high = max(high, cash)
        draw = max(draw, high - cash)
        fees += fee
        gross += round(100 * r["gross"])
        daily[r["date"]] += net
    n = len(done)
    net = cash - START
    values = sorted((daily[d] for d in days), reverse=True)
    extra = {}
    if year is None:
        counts = Counter(r["date"] for r in done)
        extra.update(
            ending=cash / 100,
            ex_two=(net - sum(values[:2])) / 100,
            canceled=sum(r["reason"] == "cancel" for r in orders),
            max_per_day=max(counts.values(), default=0),
        )
    compare(
        stats,
        days,
        daily,
        label,
        n=n,
        attempts=len(orders),
        sessions=len(days),
        unresolved=sum(r["reason"] == "unresolved" for r in orders),
        gaps=sum(r["reason"] == "gap" for r in orders),
        active=len(daily),
        gross=gross / 100,
        cost=fees / 100,
        drawdown=draw / 100,
        marked_drawdown=marked / 100,
        hit=sum(r["net"] > 0 for r in done) / n if n else None,
        hold=median(r["exit_s"] - r["entry_s"] for r in done) if n else None,
        worst_day=values[-1] / 100,
        frequency=n / len(days),
        per_fill=net / (100 * n) if n else None,
        net_without_best_day=(net - values[0]) / 100,
        **extra,
    )
    if year is None:
        annual = stats["annual"]
        check(annual.keys() == set(YEARS), "annual coverage")
        for y in YEARS:
            block = [r for r in orders if r["date"].startswith(y)]
            account(annual[y], block, f"{label} {y}", year=y)
    return daily


def gates(report, daily):
    """Apply the predeclared account tests to both independent routes."""
    results = report["gates"]
    check(results.keys() == SCENARIOS.keys(), "scenario checks")
    for scenario, test in results.items():
        stats = report["accounts"]["v12"][scenario]
        a, b = daily["v12", scenario], daily["v11", scenario]
        delta = {day: a[day] - b[day] for day in CALENDAR}
        improvement = interval(CALENDAR, delta)
        check(
            all(same(x, y) for x, y in zip(test["improvement"], improvement, strict=True)),
            "paired interval against V11",
        )
        expected = dict(
            net=stats["net"] > 0,
            ex_two=stats["ex_two"] > 0,
            years=sum(y["net"] > 0 for y in stats["annual"].values()) >= 4,
            complete=stats["unresolved"] == 0,
            ci=stats["ci"][0] > 0,
            vs_v11_ci=improvement[0] > 0,
        )
        expected["pass"] = all(expected.values())
        check(all(test[k] is v for k, v in expected.items()), f"screen {scenario}")
    check(report["pass"] is all(t["pass"] for t in results.values()), "overall screen")


class Replay:
    """Keep primary and exploratory balances, histories and ledgers independent."""

    def __init__(self, root, main_features=None):
        extra = main_features is not None
        self.root = root
        self.ledger = "boost-ledger" if extra else "ledger"
        self.report = read(root / ("boost.json" if extra else "summary.json"))
        policies = BOOST_POLICIES if extra else POLICIES
        accounts = self.report["accounts"]
        check(self.report["days"] == CALENDAR, "calendar")
        check(
            accounts.keys() == set(policies)
            and all(a.keys() == SCENARIOS.keys() for a in accounts.values()),
            "account inventory",
        )
        audit = read(root / ("boost-fits.json" if extra else "fits.json"))
        self.features = audit["features"]["full"]
        self.fits = fit_table(audit, main_features)
        if extra:
            check_seed(audit["seed_record"], self.fits, clipped=False)
        self.history = {key: Counter() for key in self.fits}
        self.scored = Counter()
        self.states = Counter()
        self.support = {y: Counter(max_wait=float("-inf")) for y in YEARS}
        self.orders = {(p, s): [] for p in policies for s in SCENARIOS}
        self.balances = dict.fromkeys(self.orders, START)

    def add(self, day, batch):
        training(day, batch, self.fits, self.history, self.scored)
        dispatch(day, batch, self.balances, self.orders)
        support = self.support[day[:4]]
        for r in batch:
            if r["stage"]:
                self.states[r["kind"]] += 1
                self.states["later"] += r["v12_side"] != 0
                if r["trade_side"]:
                    support["later_selected"] += 1
                    support["later_nonzero"] += bool(r["n_" + SIDE[r["trade_side"]] + "net"])
            else:
                self.states["waited"] += r["wait"]
                self.states["now"] += r["v12_side"] != 0
                self.states["passed_v11"] += r["trade_side"] != 0
                support["wait"] += r["wait"]
                support["max_wait"] = max(support["max_wait"], r["p_wait"])

    def reconcile(self):
        check_fits(self.fits, self.history, self.scored)
        for k in ("waited", "now", "later", "passed_v11"):
            check(self.report["coverage"][k] == self.states[k], f"{self.ledger} {k}")
        ledger = rows(self.root, self.ledger, LEDGER)
        daily = {}
        for (policy, scenario), expected in self.orders.items():
            label = f"{self.ledger} {policy} {scenario}"
            for order in expected:
                row = next(ledger, None)
                check(row is not None, f"missing {label} order")
                for k, v in order.items():
                    check(row[k] == v, f"{label} {order['date']} {order['trigger']} {k}")
            stats = self.report["accounts"][policy][scenario]
            daily[policy, scenario] = account(stats, expected, label)
        check(next(ledger, None) is None, "extra ledger order")
        gates(self.report, daily)


def overlay(batch, forecasts):
    """Substitute only the second model's forecasts. The same observed paths must apply."""
    for r in batch:
        other = next(forecasts, None)
        check(other is not None and all(r[k] == other[k] for k in ID), "forecast alignment")
        yield r | {k: other[k] for k in BOOST}


def verify(folder):
    root = Path(folder)
    manifest = root / "sha256.json"
    check(manifest.is_file() and not manifest.is_symlink(), "manifest path")
    hashes = read(manifest)
    check(FILES | SUPPLEMENT <= hashes.keys() and manifest.name not in hashes, "manifest inventory")
    for name, expected in hashes.items():
        check(file_hash(root, name) == expected, name)
    main = Replay(root)
    extra = Replay(root, main.features)
    forecasts = rows(root, "boost", BOOST)
    previous = "2020-12-31"
    dates = set()
    for day, group in groupby(rows(root, "offers", OFFERS), lambda r: r["date"]):
        check(day > previous, "day order")
        previous = day
        batch = list(group)
        dates.add(day)
        paths(day, batch)
        main.add(day, batch)
        extra.add(day, list(overlay(batch, forecasts)))
    coverage(main.report["coverage"], main.scored, dates, main.states)
    wait_support(read(root / "seed.json"), main)
    main.reconcile()
    check(next(forecasts, None) is None, "surplus exploratory scores")
    extra.reconcile()
    return main.report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model12"))
    args = cli.parse_args()
    try:
        verify(args.folder)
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
    print("Verified decisions, training counts, fills and 26 continuous one-MES accounts.")
    print("Private prices, missing events and fitted parameters cannot be reconstructed here.")
