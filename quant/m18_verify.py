"""Reconstruct V18 mechanism diagnostics from the public evidence with Python only."""

import argparse
import csv
import gzip
from collections import Counter, defaultdict
from datetime import date
from math import isfinite
from pathlib import Path

from .m6_verify import DAYS, check, read
from .m15_verify import manifest
from .m15_verify_archive import equal, records

FILES = {
    "passive.csv.gz",
    "passive.json",
    "attribution.json",
    "persistence.csv.gz",
    "persistence.json",
    "basis.csv",
    "basis.json",
    "hold.csv.gz",
    "hold.json",
    "source.csv.gz",
    "source.json",
    "risk.csv",
    "risk.json",
    "ticks.json",
    "repeat.csv.gz",
    "repeat.json",
}
COSTS = {"primary": (247, 372), "fee": (122, 122), "stress": (372, 622)}
ARMS = ("real", "near", "far")
CLOCKS = range(59400, 77401, 1800)
TIMINGS = ("now", "delay")


def table(path, text_fields):
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream, strict=True)
        check(
            reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames)),
            "export header",
        )
        for row in reader:
            check(None not in row and None not in row.values(), "export width")
            for k, v in row.items():
                if not v:
                    row[k] = None
                elif k not in text_fields:
                    x = float(v)
                    check(isfinite(x), "finite numbers")
                    row[k] = int(x) if x.is_integer() else x
            yield row


def disposition(r):
    if r["prior_n"] != 30:
        return "prior_gap", None, None
    a, b, c = r["low"], r["high"], r["close"]
    check(a <= c <= b, "prior range")
    if not a < c < b:
        return "outside", None, None
    if c - a == b - c:
        return "tie", None, None
    side, limit = (1, a) if c - a < b - c else (-1, b)
    if r["open"] is None:
        return "open_gap", side, limit
    if side * (r["open"] - limit) <= 0.5:
        return "crossed", side, limit
    if r["window_n"] < 5:
        return "window_gap", side, limit
    return ("exit_gap" if r["exit"] is None else "ok"), side, limit


def fill(side, limit, first, later, delayed):
    """Compute adverse distance from the resting price, ignoring the first minute for certainty after delay."""
    onset = side * (first - limit)
    rest = side * (later - limit)
    if rest < 0 or (not delayed and onset < 0):
        return "must"
    return "may" if min(onset, rest) <= 0 else "none"


def order(r):
    check(r["prior_n"] in range(31) and r["window_n"] in range(6), "complete minutes")
    for k in ("low", "high", "close", "open", "first", "later", "exit"):
        price = r[k]
        check(price is None or (price > 0 and price % 0.25 == 0), "MES tick grid")
    status, side, limit = disposition(r)
    equal(r, "support", status=status, side=side, level=limit)
    check(
        (status == "prior_gap") == all(r[k] is None for k in ("low", "high", "close")),
        "prior evidence",
    )
    if status != "ok":
        check(
            r["market_gross"] is None
            and all(
                r[arm + "_" + field] is None
                for arm in ARMS
                for field in ("limit", "gross", "now", "delay")
            ),
            "unposted trade",
        )
        return
    check(side * (r["first"] - r["open"]) <= 0, "activation extreme")
    equal(r, "immediate payment", market_gross=5 * side * (r["exit"] - r["open"]))
    for arm, offset in zip(ARMS, (0, 0.5, -0.5), strict=True):
        price = limit + offset * side
        values = {"limit": price, "gross": 5 * side * (r["exit"] - price)}
        for mode in TIMINGS:
            values[mode] = fill(side, price, r["first"], r["later"], mode == "delay")
        equal(r, "order evidence", **{arm + "_" + k: v for k, v in values.items()})


def passive_rows(folder):
    text = {"date", "symbol", "status", *(a + "_" + k for a in ARMS for k in TIMINGS)}
    rows = list(table(folder / "passive.csv.gz", text))
    dates = {r["date"] for r in rows}
    check(
        len(dates) == 259
        and len(rows) == 259 * len(CLOCKS)
        and {(r["date"], r["s"]) for r in rows} == {(d, t) for d in dates for t in CLOCKS},
        "259 complete clock grids",
    )
    contracts = {}
    for r in rows:
        day = r["date"]
        check(
            date.fromisoformat(day).isoformat() == day
            and "2023-11-21" <= day <= "2024-11-20"
            and len(r["symbol"]) == 5
            and r["symbol"][:3] == "MES"
            and r["symbol"][3] in "HMUZ"
            and r["symbol"][-1] in "34"
            and contracts.setdefault(day, r["symbol"]) == r["symbol"],
            "contract session",
        )
        order(r)
    return rows


def usd(cents):
    return cents / 100


def attribution(group, mode, passive_cost, market_cost, choice):
    sums = Counter()
    for r in group:
        state = r["real_" + mode]
        posted = round(500 * r["side"] * (r["exit"] - r["level"])) - passive_cost
        immediate = round(500 * r["side"] * (r["exit"] - r["open"])) - market_cost
        take = state == "must" or (
            state == "may"
            and (
                choice == "all"
                or (choice == "lower" and posted < 0)
                or (choice == "upper" and posted > 0)
            )
        )
        sums["market_net"] += immediate
        if take:
            sums["fills"] += 1
            sums["passive_net"] += posted
            sums["cost_saving"] += market_cost - passive_cost
            sums["price_improvement"] += round(500 * r["side"] * (r["open"] - r["level"]))
        else:
            sums["miss_effect"] -= immediate
    sums["delta"] = sums["passive_net"] - sums["market_net"]
    check(
        sums["delta"] == sums["cost_saving"] + sums["price_improvement"] + sums["miss_effect"],
        "cash identity",
    )
    return {
        "fills": sums["fills"],
        **{
            k: usd(sums[k])
            for k in (
                "market_net",
                "passive_net",
                "price_improvement",
                "cost_saving",
                "miss_effect",
                "delta",
            )
        },
    }


def decomposition(folder, rows):
    report = read(folder / "attribution.json")
    group = [r for r in rows if r["status"] == "ok"]
    unsupported = sum(r["status"].endswith("_gap") for r in rows)
    equal(
        report["coverage"],
        "immediate coverage",
        days=259,
        scheduled=len(rows),
        eligible=len(group),
        unsupported=unsupported,
        known=len(rows) - unsupported,
        status=dict(Counter(r["status"] for r in rows)),
    )
    for mode in TIMINGS:
        for case, (p, m) in COSTS.items():
            for name in ("must", "all", "lower", "upper"):
                equal(
                    report["results"][mode][case][name],
                    "passive contrast",
                    **attribution(group, mode, p, m, name),
                )


def tape(folder):
    days = defaultdict(dict)
    for r in table(folder / "persistence.csv.gz", {"date", "ticks"}):
        clock = days[r["date"]]
        start = r["start_s"]
        values = r["ticks"].split()
        check(
            start in range(1, 82801)
            and start + len(values) <= 82801
            and start - 1 not in clock
            and start + len(values) not in clock,
            "ES segment",
        )
        for t, v in enumerate(values, start):
            check(t not in clock, "repeated ES second")
            clock[t] = None if v == "x" else int(v)
    check(
        len(days) == 23
        and sum(map(len, days.values())) == 437988
        and sum(v is not None for clock in days.values() for v in clock.values()) == 380406,
        "published pilot coverage",
    )
    return days


def runs(clock):
    """Split paired seconds on gaps, zeros, missing observations or sign changes."""
    run = []
    for t in sorted(clock):
        v = clock[t]
        if run and (not v or t != run[-1] + 1 or clock[run[-1]] * v < 0):
            yield run
            run = []
        if v:
            run.append(t)
    if run:
        yield run


def endpoint(clock, t):
    if t not in clock:
        return "es_missing", None
    if clock[t] is None:
        return "mes_missing", None
    return "paired", clock[t]


def contact(r, clock):
    s, d, h = r["s"], r["d"], r["delay"]
    fee = {6: 3.72, 12: 6.22}[h]
    check(s in clock and d in (-1, 1), "pilot clock")
    left, a = endpoint(clock, s + h)
    right, b = endpoint(clock, s + 600)
    equal(
        r,
        "pilot endpoints",
        entry_s=s + h,
        exit_s=s + 600,
        entry_status=left,
        exit_status=right,
        entry_basis_ticks=a,
        exit_basis_ticks=b,
        fee=fee,
    )
    if a is None or b is None:
        check(
            all(
                r[k] is None
                for k in (
                    "es_move_ticks",
                    "mes_move_ticks",
                    "es_gross",
                    "mes_gross",
                    "basis_gross",
                    "basis_ceiling",
                    "net_ceiling",
                )
            ),
            "unknown endpoint",
        )
        return
    x = r["es_move_ticks"]
    check(type(x) is int, "ES change in ticks")
    gross = 1.25 * d * (a - b)
    equal(
        r,
        "MES common plus residual",
        mes_move_ticks=x + a - b,
        es_gross=1.25 * d * x,
        mes_gross=1.25 * d * x + gross,
        basis_gross=gross,
        basis_ceiling=abs(gross),
        net_ceiling=abs(gross) - fee,
    )


def pilot(folder, prior, days):
    visits = {(r["date"], r["s"], r["d"]) for r in records(prior, "cadence") if r["arm"] == "one"}
    check(len(visits) == 83, "V15 pilot")
    missing = {(*visit, h) for visit in visits for h in (6, 12)}
    rows = []
    for r in table(folder / "basis.csv", {"date", "entry_status", "exit_status"}):
        k = r["date"], r["s"], r["d"], r["delay"]
        check(k in missing, "pilot row membership")
        missing.remove(k)
        contact(r, days[k[0]])
        rows.append(r)
    check(not missing, "pilot opportunities omitted")
    return rows


def envelope(group, mode, arm, fee):
    """An exact touch may fill. Signed dollars use a single common assignment for the whole order."""
    required = []
    optional = []
    for r in group:
        state = r[arm + "_" + mode]
        net = round(100 * r[arm + "_gross"]) - fee
        if state == "must":
            required.append(net)
        if state == "may":
            optional.append(net)
    a = sum(required)
    w = sum(max(v, 0) for v in optional)
    loss = sum(max(-v, 0) for v in optional)
    return dict(
        must=len(required),
        may=len(optional),
        none=len(group) - len(required) - len(optional),
        A=usd(a),
        W=usd(w),
        L=usd(loss),
        bounds=[usd(a - loss), usd(a + w)],
        selection_upper=usd(max(a, a + sum(optional))),
    )


def passive(folder, rows):
    report = read(folder / "passive.json")
    group = [r for r in rows if r["status"] == "ok"]
    known = sum(not r["status"].endswith("_gap") for r in rows)
    equal(
        report["coverage"],
        "passive opportunities",
        days=259,
        slots=len(rows),
        supported=known,
        unsupported=len(rows) - known,
        active_dates=len({r["date"] for r in group}),
        statuses=dict(Counter(r["status"] for r in rows)),
        contracts=dict(Counter({r["date"]: r["symbol"] for r in rows}.values())),
    )
    gross = sum(r["market_gross"] for r in group)
    net = gross - 3.72 * len(group)
    equal(
        report["market"],
        "active comparison",
        n=len(group),
        gross=gross,
        net=net,
        per_opportunity=net / known,
    )
    for mode in TIMINGS:
        for cost, _ in COSTS.values():
            scenario = report["scenarios"][mode][f"{cost / 100:.2f}"]
            bounds = {}
            for arm in ARMS:
                result = envelope(group, mode, arm, cost)
                bounds[arm] = result["bounds"]
                equal(
                    scenario[arm],
                    "posted order",
                    **result,
                    per_opportunity=[v / known for v in bounds[arm]],
                )
            contrast = [
                bounds["real"][i] - (bounds["near"][1 - i] + bounds["far"][1 - i]) / 2
                for i in range(2)
            ]
            equal(
                scenario["contrast"],
                "paired displacement",
                bounds=contrast,
                per_opportunity=[v / known for v in contrast],
            )
    dates = defaultdict(list)
    for r in rows:
        dates[r["date"]].append(r)
    for day in report["daily"]:
        local = dates.pop(day["date"])
        counts = {
            m + "_" + k: sum(r["real_" + m] == k for r in local)
            for m in TIMINGS
            for k in ("must", "may")
        }
        equal(
            day,
            "daily bounds",
            ok=sum(r["status"] == "ok" for r in local),
            unsupported=sum(r["status"].endswith("_gap") for r in local),
            **counts,
        )
    check(not dates, "daily reporting")


def uncertainty(folder, rows):
    """Resample dates independently of the production array implementation for the primary case."""
    from itertools import islice

    from .m6_verify import _indices
    from .m15_verify_archive import limits

    by_date = defaultdict(list)
    for r in rows:
        by_date[r["date"]].append(r)
    sizes = []
    market = []
    values = defaultdict(list)
    for day, local in sorted(by_date.items()):
        sizes.append(sum(not r["status"].endswith("_gap") for r in local))
        active = [r for r in local if r["status"] == "ok"]
        market.append(round(100 * sum(r["market_gross"] for r in active)) - 372 * len(active))
        for choice in ("must", "all", "lower", "upper"):
            values[choice].append(
                round(100 * attribution(active, "now", 247, 372, choice)["passive_net"])
            )
    samples = defaultdict(list)
    n = len(sizes)
    source = _indices(n)
    for _ in range(5000):
        draw = list(islice(source, n))
        size = 100 * sum(sizes[i] for i in draw)
        if not size:
            continue
        comparison = sum(market[i] for i in draw)
        samples["market_net"].append(comparison / size)
        sums = {k: sum(x[i] for i in draw) for k, x in values.items()}
        sums["neutral"] = max(sums["must"], sums["all"])
        for k, total in sums.items():
            samples[k + "_passive_net"].append(total / size)
            samples[k + "_delta"].append((total - comparison) / size)
    primary = read(folder / "attribution.json")["results"]["now"]["primary"]
    equal(primary, "supported dates", draws_with_support=len(samples["market_net"]))
    equal(
        primary["per_known_ci"],
        "whole-date resampling",
        **{k: limits(sorted(v)) for k, v in samples.items()},
    )


def basis(folder, prior, rows):
    recorded = read(prior / "cadence-coverage.json")["days"]
    dates = sorted(d for d, q in recorded.items() if not q.get("roll"))
    info = read(folder / "basis.json")
    check(info["days"] == dates and len(dates) == 20, "pilot calendar")
    equal(
        info, "pilot sample", horizon=600, contacts=83, contact_days=len({r["date"] for r in rows})
    )
    for name, lag, fee in (("normal", 6, 372), ("stress", 12, 622)):
        group = [r for r in rows if r["delay"] == lag]
        known = [r for r in group if r["basis_gross"] is not None]
        missing = len(group) - len(known)
        report = info[name]
        equal(
            report,
            "pilot coverage",
            known=len(known),
            missing=missing,
            fee=usd(fee),
            delay=lag,
            entry_status=dict(Counter(r["entry_status"] for r in group)),
            exit_status=dict(Counter(r["exit_status"] for r in group)),
        )
        sums = {k: sum(r[k] for r in known) for k in ("es_gross", "mes_gross", "basis_gross")}
        costs = usd(fee * len(known))
        equal(
            report["approach"],
            "pilot dollars",
            **sums,
            fees=costs,
            mes_net=sums["mes_gross"] - costs,
        )
        pay = sorted((round(100 * r["net_ceiling"]) for r in known), reverse=True)
        profitable = sum(v > 0 for v in pay)
        count = len(dates)
        out = report["oracle"]
        best = sum(pay[: max(count, profitable)])
        partial = sum(pay[: max(count - missing, profitable)])
        shortfall = fee * missing - partial
        equal(
            out,
            "pilot oracle",
            positive=profitable,
            minimum=count,
            positive_days=len({r["date"] for r in known if r["net_ceiling"] > 0}),
            possible_days=len(
                {r["date"] for r in group if r["net_ceiling"] is None or r["net_ceiling"] > 0}
            ),
            free=usd(sum(pay[:profitable])),
            known_minimum=usd(best),
            known_with_missing=usd(partial),
            hidden_gross_per_fill=usd(max(0, shortfall)) / missing if missing else None,
            hidden_ticks_to_profit=max(0, shortfall // 125 + 1) if missing else None,
        )


def payments(report, maxima):
    flat = [v for values in maxima for v in values]
    equal(report, "entry capacity", eligible=len(flat), gross=1.25 * sum(flat))
    for c in (122, 372, 622):
        group = report["fees"][f"{c / 100:.2f}"]
        counts = [sum(125 * v > c for v in values) for values in maxima]
        equal(
            group,
            "persistent convergence",
            positive=sum(counts),
            surplus=usd(sum(max(0, 125 * v - c) for v in flat)),
            dates=sum(i > 0 for i in counts),
            in_band=sum(1 <= i <= 3 for i in counts),
        )


STATES = ("persistent", "reset", "interrupted", "other", "no_es", "no_mes", "outside")


def forward(clock, t, delay):
    u = t + delay
    if u > 82800:
        return "outside"
    if u not in clock:
        return "no_es"
    if clock[u] is None:
        return "no_mes"
    if clock[t] * clock[u] <= 0:
        return "other"
    interior = [clock.get(k) for k in range(t + 1, u)]
    if None in interior:
        return "interrupted"
    if any(x * clock[t] <= 0 for x in interior):
        return "reset"
    return "persistent"


def persistence(folder, days):
    report = read(folder / "persistence.json")
    check(set(report["days"]) == set(days), "paired dates")
    totals = Counter()
    highs = defaultdict(list)
    maximum = 0
    classifications = defaultdict(Counter)
    for day, clock in days.items():
        local = report["days"][day]
        paired = sorted(t for t, v in clock.items() if v is not None)
        breaks = [b - a - 1 for a, b in zip(paired, paired[1:]) if b > a + 1]
        groups = list(runs(clock))
        age = max((len(run) - 1 for run in groups), default=0)
        maximum = max(maximum, age)
        counts = dict(
            es=len(clock),
            paired=len(paired),
            gaps=len(breaks),
            missing_between=sum(breaks),
            nonzero=sum(map(len, groups)),
            runs=len(groups),
        )
        equal(local, "session runs", **counts, max_age=age)
        totals.update(counts)
        for delay in (0, 6, 12):
            labels = Counter(forward(clock, t, delay) for t in paired if clock[t])
            equal(local["lookahead"][str(delay)], "lookahead", **{k: labels[k] for k in STATES})
            classifications[str(delay)].update(labels)
            strict = [max(abs(clock[t]) for t in run[delay:]) for run in groups if len(run) > delay]
            endpoints = []
            for run in groups:
                left = [abs(clock[t]) for t in run if (clock.get(t - delay) or 0) * clock[t] > 0]
                if left:
                    endpoints.append(max(left))
            for label, values in (("strict", strict), ("endpoints", endpoints)):
                highs[label, str(delay)].append(values)
                payments(local[label][str(delay)], [values])
    equal(report["all"], "total runs", **totals, max_age=maximum)
    for delay, labels in classifications.items():
        equal(
            report["all"]["lookahead"][delay], "lookahead totals", **{k: labels[k] for k in STATES}
        )
    for (label, delay), values in highs.items():
        payments(report["all"][label][delay], values)


def reserved(visits):
    """Reserve ten minutes at each first available contact without consulting later marks."""
    selected = set()
    expiry = Counter()
    for event in sorted(visits):
        day, t, _ = event
        if t >= expiry[day]:
            selected.add(event)
            expiry[day] = t + 600
    return selected


def gross_check(r, name):
    reason = r[name + "_reason"]
    if reason in ("missing", "unresolved"):
        check(r[name + "_gross"] is None, "unpriced hold")
    elif reason == "cancel":
        check(r[name + "_gross"] == 0 and r["entry_ticks"] is None, "zero cash on cancellation")
    else:
        check(
            reason in ("time", "gap") and r["s"] + r["delay"] <= r["entry_s"] <= r[name + "_s"],
            "hold order timing",
        )
        change = r[name + "_ticks"] - r["entry_ticks"]
        check(change % 1 == 0 and r[name + "_gross"] == 1.25 * r["d"] * change, "hold leg gross")
        if name == "fixed" and reason == "time":
            check(r["s"] + 600 <= r["fixed_s"] < r["s"] + 610, "hold deadline")


def pilot_hold(r, visit, exact, keep, clock):
    p = {6: "n_", 12: "z_"}[r["delay"]]

    def ticks(price):
        return None if price is None else round(4 * (price - visit["visit"]))

    kind = "deadline"
    if visit["trigger"] is not None and visit["trigger"] + r["delay"] < r["s"] + 600:
        kind = "target" if visit["rule"] == visit["d"] else "stop"
    equal(
        r,
        "earlier V15 fill",
        kind=kind,
        selected=int(keep),
        entry_s=visit[p + "entry_s"],
        entry_ticks=ticks(visit[p + "entry"]),
        early_s=visit[p + "split_s"],
        early_ticks=ticks(visit[p + "split"]),
        early_reason=visit[p + "split_reason"],
    )
    if r["entry_s"] is not None:
        x = r["s"] + r["delay"]
        check(
            r["entry_s"] == next(t for t in range(x, x + 10) if t in clock), "first observed entry"
        )
    if r["fixed_reason"] == "time":
        x = r["s"] + 600
        check(
            r["fixed_s"] == next(t for t in range(x, x + 10) if t in clock),
            "first observed settlement",
        )
        if r["exact"] and r["entry_s"] == exact["entry_s"]:
            equal(r, "fixed vs exact", fixed_gross=exact["es_gross"])
    if kind == "deadline":
        equal(
            r,
            "unchanged hold",
            early_s=r["fixed_s"],
            early_gross=r["fixed_gross"],
            early_reason=r["fixed_reason"],
        )


def hold_summary(report, group, calendar, cents):
    known = [r for r in group if r["early_gross"] is not None and r["fixed_gross"] is not None]
    result = {"n": len(group), "paired": len(known), "days": len({r["date"] for r in known})}
    for mode in ("early", "fixed"):
        daily = dict.fromkeys(calendar, 0)
        result[mode + "_reason"] = dict(Counter(r[mode + "_reason"] for r in group))
        result[mode + "_gross"] = sum(r[mode + "_gross"] for r in known)
        for r in known:
            if r[mode + "_reason"] != "cancel":
                daily[r["date"]] += round(100 * r[mode + "_gross"]) - cents
        result[mode + "_net"] = usd(sum(daily.values()))
        result[mode + "_ex_two"] = usd(sum(sorted(daily.values())[:-2]))
    result["delta"] = result["fixed_net"] - result["early_net"]
    equal(report, "paired holding horizons", **result)


def followup(folder, prior, days, contacts):
    visits = {
        (r["date"], r["s"], r["d"]): r for r in records(prior, "cadence") if r["arm"] == "one"
    }

    def key(r):
        return (r["date"], r["s"], r["d"])

    exact = {(*key(r), r["delay"]): r for r in contacts}
    selected = reserved(visits)
    calendar = read(folder / "basis.json")["days"]
    report = read(folder / "hold.json")
    check(report["days"] == calendar and report["contacts"] == len(visits), "hold panel")
    records_by_source = {}
    for label in ("hold", "source"):
        population = []
        marks = {}
        free = Counter()
        unmatched = set(exact)
        for r in table(
            folder / f"{label}.csv.gz", {"date", "early_reason", "fixed_reason", "kind"}
        ):
            k = (*key(r), r["delay"])
            check(k in unmatched, "unexpected pilot hold")
            unmatched.remove(k)
            pair = exact[k]
            check(r["exact"] == int(pair["es_move_ticks"] is not None), "exact comparison subset")
            for arm in ("early", "fixed"):
                gross_check(r, arm)
            if r["entry_s"] is not None:
                check(r["entry_s"] < r["s"] + r["delay"] + 10, "prompt entry")
            for arm in ("entry", "early", "fixed"):
                delta = r[arm + "_ticks"]
                if delta is not None:
                    check(delta % 1 == 0, "ticks from pilot contact")
                    t = r[arm + "_s"]
                    price = visits[key(r)]["visit"] + delta / 4
                    check(marks.setdefault((k[0], t), price) == price, "consistent ES price")
            if label == "hold":
                if r["selected"]:
                    slot = (r["date"], r["delay"])
                    check(free[slot] <= r["s"], "nonoverlap")
                    free[slot] = max(r["early_s"], r["fixed_s"])

                pilot_hold(r, visits[key(r)], pair, key(r) in selected, days[k[0]])
            population.append(r)
        check(not unmatched, "missing pilot holds")
        records_by_source[label] = population
    for scenario, lag, cents in (("normal", 6, 372), ("stress", 12, 622)):
        event_rows = [r for r in records_by_source["hold"] if r["delay"] == lag]
        q = report[scenario]
        equal(q, "hold costs", delay=lag, fee=usd(cents))
        for name in (
            "all",
            "exact",
            "missing",
            "selected",
            "selected_exact",
            "selected_missing",
            "target",
            "stop",
            "deadline",
        ):
            group = event_rows
            if name.startswith("selected"):
                group = [r for r in group if r["selected"]]
            if name.endswith(("exact", "missing")):
                group = [r for r in group if r["exact"] == int(name.endswith("exact"))]
            if name in ("target", "stop", "deadline"):
                group = [r for r in group if r["kind"] == name]
            hold_summary(q[name], group, calendar, cents)
    source_summary(folder, records_by_source["source"], calendar, exact)
    risk(folder, records_by_source["hold"], visits, days, calendar)


def source_summary(folder, population, calendar, exact):
    report = read(folder / "source.json")
    check(report["days"] == calendar, "separate M2 calendar")
    for name, delay, cost in (("normal", 6, 3.72), ("stress", 12, 6.22)):
        scenario = report[name]
        rows = [r for r in population if r["delay"] == delay]
        for part, group in (
            ("all", rows),
            ("exact", [r for r in rows if r["exact"]]),
            ("missing", [r for r in rows if not r["exact"]]),
        ):
            equal(
                scenario[part],
                "control support",
                contacts=len(group),
                days=len({r["date"] for r in group}),
            )
            same = [
                (r["fixed_gross"], exact[r["date"], r["s"], r["d"], delay]["es_gross"])
                for r in group
                if r["exact"] and r["fixed_reason"] in ("gap", "time")
            ]
            equal(
                scenario[part]["paired"],
                "same-source comparison",
                n=len(same),
                original=sum(v for _, v in same) if same else None,
                difference=sum(a - b for a, b in same) if same else None,
                mean_absolute=sum(abs(a - b) for a, b in same) / len(same) if same else None,
            )
            for mode in ("early", "fixed"):
                counts = Counter(r[mode + "_reason"] for r in group)
                gross = sum(r[mode + "_gross"] or 0 for r in group)
                paid = counts["time"] + counts["gap"]
                equal(
                    scenario[part][mode],
                    "separate M2 pricing",
                    n=paid,
                    gross=gross,
                    net=gross - paid * cost,
                    **{q: counts[q] for q in ("cancel", "gap", "unresolved", "missing")},
                )


def risk_marks(r, observed, marks, reference):
    """Check each observed adverse endpoint against all other public prices on that clock."""
    day, entry = r["date"], r["entry_s"]
    price = 4 * reference + r["entry_ticks"]
    for path in ("early", "fixed"):
        time, ticks, end, n = (r[f"{path}_{k}"] for k in ("mae_s", "mae_ticks", "s", "marks"))
        check(
            time in observed and entry <= time <= end and type(ticks) is int and ticks >= 0,
            "adverse extremum clock",
        )
        check(n == sum(t in observed for t in range(entry, end + 1)), "observed ES marks")
        for t, mark in (
            (entry, price),
            (time, price - r["d"] * ticks),
            (end, 4 * reference + r[path + "_ticks"]),
        ):
            check(marks[day].setdefault(t, mark) == mark, "adverse observation price")
    check(r["fixed_mae_ticks"] >= r["early_mae_ticks"], "nested windows")


def daily_interval(report, net):
    from .m15_verify_archive import limits, samples

    rows = list(net.values())
    n = len(rows)
    draws = sorted(sum(rows[i] for i in draw) / (100 * n) for draw in samples(n))
    equal(report, "pilot daily variation", daily_mean=usd(sum(rows)) / n, daily_ci=limits(draws))


def risk_summary(report, group, days, path, cost, selected):
    path_net = [round(100 * r[path + "_gross"]) - cost for r in group]
    mae = [125 * r[path + "_mae_ticks"] + cost for r in group]
    absent = [r[path + "_s"] - r["entry_s"] + 1 - r[path + "_marks"] for r in group]
    over = [v for v, risk in zip(path_net, mae, strict=True) if risk > 12000]
    recovered = [v for v in over if v > 0]
    equal(
        report,
        "pilot risk",
        n=len(group),
        marks=sum(r[path + "_marks"] for r in group),
        absent=sum(absent),
        partial=sum(x > 0 for x in absent),
        worst_mae=usd(max(mae)),
        over=len(over),
        excess=usd(sum(max(0, x - 12000) for x in mae)),
        recovered=len(recovered),
        recovered_net=usd(sum(recovered)),
        over_net=usd(sum(over)),
        worst_net=usd(min(path_net)),
        net=usd(sum(path_net)),
    )
    if selected:
        equity = dict.fromkeys(days, 0)
        losses = dict.fromkeys(days, 0)
        for r, amount, risk in zip(group, path_net, mae, strict=True):
            day = r["date"]
            losses[day] = max(losses[day], risk - equity[day])
            equity[day] += amount
        for day in days:
            equal(
                report["daily"][day],
                "intraday exposure",
                net=usd(equity[day]),
                deficit=usd(losses[day]),
            )
        equal(
            report,
            "daily allowance",
            worst_session=usd(max(losses.values())),
            sessions_over=sum(v > 30000 for v in losses.values()),
        )
        daily_interval(report, equity)
        return equity


def risk(folder, hold, visits, days, calendar):
    report = read(folder / "risk.json")
    equal(report, "pilot resampling", draws=5000, seed=4017)
    check(report["days"] == calendar, "risk calendar")
    inputs = {(r["date"], r["s"], r["d"], r["delay"]): r for r in hold}
    rows = []
    marks = defaultdict(dict)
    for r in table(folder / "risk.csv", {"date"}):
        k = r["date"], r["s"], r["d"], r["delay"]
        check(k in inputs, "risk sample")
        visit = visits[k[:3]]
        full = {**inputs.pop(k), **r}
        risk_marks(full, days[k[0]], marks, visit["visit"])
        full["price_ticks"] = 4 * visit["visit"] + full["entry_ticks"]
        rows.append(full)
    check(not inputs, "missing risk observation")
    for r in rows:
        for path in ("early", "fixed"):
            losses = [
                (r["d"] * (r["price_ticks"] - p), -t)
                for t, p in marks[r["date"]].items()
                if r["entry_s"] <= t <= r[path + "_s"]
            ]
            check(
                max(losses) == (r[path + "_mae_ticks"], -r[path + "_mae_s"]),
                "worst visible excursion",
            )
    rows.sort(key=lambda r: (r["date"], r["s"], r["d"]))
    for name, lag, cost in (("normal", 6, 372), ("stress", 12, 622)):
        for label in ("all", "selected"):
            group = [r for r in rows if r["delay"] == lag and (label == "all" or r["selected"])]
            out = report[name][label]
            early, fixed = (
                risk_summary(out[p], group, calendar, p, cost, label == "selected")
                for p in ("early", "fixed")
            )
            if label == "selected":
                dollar_change = {d: fixed[d] - early[d] for d in calendar}
                equal(out["delta"], "paired hold", net=usd(sum(dollar_change.values())))
                daily_interval(out["delta"], dollar_change)


def repeat_leg(r):
    """The approach and raw crossing are measured relative to the arrival mark."""
    t, d, delay = r["s"], r["d"], r["delay"]
    h, offset = r["excursion_ticks"], r["offset_ticks"]
    check(
        d in (-1, 1)
        and delay in (6, 12)
        and r["quality"] in ("aligned", "unverified")
        and 0 <= r["origin_s"] < r["pivot_s"] < r["turn_s"] < t <= 82800 - 1845
        and h >= 12
        and 2 * abs(offset) < h,
        "eligible repeat contact",
    )
    trigger = r["trigger_s"]
    due = t + 600
    if trigger is None:
        check(r["trigger_ticks"] is None and r["rule"] is None, "no crossing")
    else:
        move = r["trigger_ticks"] + offset
        check(
            t < trigger <= 82800 and 2 * abs(move) >= h and r["rule"] == (1 if move > 0 else -1),
            "first crossing",
        )
        due = min(due, trigger + delay)
    kind = "deadline" if due == t + 600 else "target" if r["rule"] == d else "stop"
    check(r["kind"] == kind, "exit classification")
    if r["entry_s"] is not None:
        check(t + delay <= r["entry_s"] < t + delay + 10, "repeat delay")
    for arm in ("early", "fixed"):
        gross_check(r, arm)
    if r["early_reason"] == "time":
        check(due <= r["early_s"] < due + 10, "early exit commitment")
    if kind == "deadline":
        check(
            all(
                r["early_" + field] == r["fixed_" + field]
                for field in ("s", "ticks", "reason", "gross")
            ),
            "common settlement",
        )
    check(t < r["early_s"] <= r["fixed_s"] <= 82800, "repeat clock order")


def repetition(folder):
    evidence = read(folder / "ticks.json")
    report = read(folder / "repeat.json")
    check(set(report) == {"tbbo", "july"}, "parallel archives")
    observations = defaultdict(dict)
    text = {"source", "date", "quality", "early_reason", "fixed_reason", "kind"}
    for r in table(folder / "repeat.csv.gz", text):
        source = r["source"]
        key = (r["date"], r["s"], r["d"], r["delay"])
        check(source in report and key not in observations[source], "repeat identity")
        observations[source][key] = r
        repeat_leg(r)
    for source, out in report.items():
        records = observations[source]
        events = {k[:3] for k in records}
        dates = out["days"]
        coverage = out["coverage"]
        check(
            len(events) == out["contacts"]
            and set(records) == {(*e, h) for e in events for h in (6, 12)},
            "repeat opportunity set",
        )
        check(
            sorted(d for d in coverage if coverage[d]["status"] == "included") == dates,
            "repeat days",
        )
        check({e[0] for e in events} <= set(dates), "no excluded contact")
        counts = Counter(e[0] for e in events)
        archive = evidence[source]
        check(
            set(coverage) == set(archive["days"])
            and sum(q["marks"] for q in archive["days"].values())
            == archive["seconds"] - archive["invalid_seconds"],
            "tick dates and counts",
        )
        for day in coverage:
            q = coverage[day]
            meta = archive["days"][day]
            timestamp = date.fromisoformat(day)
            friday = 15 + (4 - timestamp.replace(day=1).weekday()) % 7
            roll = timestamp.month % 3 == 0 and 2 <= friday - timestamp.day <= 8
            check(
                meta["scheduled"] is (day in DAYS) and meta["roll"] is roll,
                "scheduled or roll date",
            )
            status = "closed" if day not in DAYS else "roll" if roll else "included"
            check(
                0 <= meta["matching_closes"] <= meta["minute_pairs"]
                and meta["gaps_over_ten"] * 10 <= meta["absent"],
                "clock plausibility",
            )
            equal(
                meta,
                "tick coverage",
                discarded_close=int(meta["last"] == 82800),
                usable=meta["marks"] - int(meta["last"] == 82800),
                absent=meta["last"] - meta["first"] + 1 - meta["marks"],
            )
            equal(
                q,
                "repeat coverage",
                status=status,
                marks=meta["usable"],
                eligible=counts[day],
                first=q["instant"] + counts[day],
            )
        keep = reserved(events)
        for e in events:
            a, b = records[(*e, 6)], records[(*e, 12)]
            check(a["selected"] == b["selected"] == int(e in keep), "repeat reservation")
            check(
                all(
                    a[f] == b[f]
                    for f in (
                        "origin_s",
                        "pivot_s",
                        "turn_s",
                        "excursion_ticks",
                        "offset_ticks",
                        "trigger_s",
                        "trigger_ticks",
                        "rule",
                        "quality",
                    )
                ),
                "same signal",
            )
            known = {e[1]: 0}
            for r in (a, b):
                for field in ("trigger", "entry", "early", "fixed"):
                    tick = r[field + "_ticks"]
                    if tick is not None:
                        check(
                            known.setdefault(r[field + "_s"], tick) == tick,
                            "consistent repeat prices",
                        )
        for scenario, lag, cents in (("normal", 6, 372), ("stress", 12, 622)):
            section = out[scenario]
            equal(section, "repeat assumptions", delay=lag, fee=usd(cents))
            last = Counter()
            for day, t, d in sorted(keep):
                check(t >= last[day], "repeat nonoverlap")
                last[day] = records[(day, t, d, lag)]["fixed_s"]
            for label, panel in (("all", events), ("selected", keep)):
                population = [records[(*e, lag)] for e in panel]
                hold_summary(section[label], population, dates, cents)
                prefix = "selected_" if label == "selected" else ""
                for kind in ("target", "stop", "deadline"):
                    group = [r for r in population if r["kind"] == kind]
                    hold_summary(section[prefix + kind], group, dates, cents)


def audit(folder):
    prior = folder.parent / "model15"
    manifest(folder, FILES, all_files=True)
    manifest(prior, {"cadence.csv.gz", "cadence-coverage.json"}, all_files=False)
    rows = passive_rows(folder)
    passive(folder, rows)
    decomposition(folder, rows)
    uncertainty(folder, rows)
    days = tape(folder)
    persistence(folder, days)
    contacts = pilot(folder, prior, days)
    basis(folder, prior, contacts)
    followup(folder, prior, days, contacts)
    repetition(folder)
    print(
        f"V18 verified {len(rows):,} posting clocks, {len(days)} pilot sessions, {len(contacts)} delayed contacts and paired cash bounds."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    audit(cli.parse_args().folder)
