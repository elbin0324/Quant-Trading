"""Audit published V15 evidence offline in Python 3.11+.

Use the underlying V14 decisions to check every shared candidate. Reconstruct
the first-visit labels, confirm optimality of the regularized annual fits,
replay the forecasts and check principal estimates. No production imports.
"""

import argparse
from collections import Counter, defaultdict
from math import ceil, cos, exp, isfinite, log2, pi, sin
from pathlib import Path

from .m6_verify import check, file_hash, read, session
from .m6c_verify import CALENDAR
from .m15_verify_archive import (
    COSTS,
    PERIODS,
    REFERENCE,
    SIDES,
    archive,
    equal,
    feed,
    key,
    limits,
    prior_studies,
    records,
    resample,
)

REQUIRED = {
    f"{name}.{ext}"
    for name in ("timing", "learn", "levels", "feed", "conflicts")
    for ext in ("csv.gz", "json")
} | {
    "levels-pivots.csv.gz",
    "levels-audit.csv.gz",
    "stats.json",
    "stats-refits.csv.gz",
    "selection.json",
    "ablation.json",
    "ablation.csv.gz",
    "cadence.csv.gz",
    "cadence-compare.json",
}
PRIOR = {"offers.csv.gz", "ledger.csv.gz", "v13-ledger.csv.gz", "summary.json"}
STAGES = {1: "first", 2: "retest"}
ARMS = {"near": -1, "real": 0, "far": 1}
FEATURES = "g_pullback_size g_return_speed g_return_eff g_speed_change g_eff_change".split()
TERMS = (
    "const position width vol_change age pullback speed efficiency speed_change eff_change sin cos"
).split()


def manifest(root, required, *, all_files):
    path = root / "sha256.json"
    check(not path.is_symlink() and path.is_file(), "manifest")
    hashes = read(path)
    check(required <= hashes.keys() and path.name not in hashes, "manifest coverage")
    for name in hashes if all_files else required:
        check(file_hash(root, name) == hashes[name], name)
    return hashes


def stamp(prices, date, clock, value):
    if value is not None:
        check(
            clock % 1 == 0
            and value > 0
            and value % 0.25 == 0
            and prices[date].setdefault(clock, value) == value,
            "inconsistent ES mark",
        )


def measure(report, label, values):
    """Use the number of measured rows as denominator, never the scheduled date count."""
    n = values["n"]
    equal(report, label, n=n, **{k: v / n if n else None for k, v in values.items() if k != "n"})


def timed_path(r, prefix, delay, fee, prices):
    p = {k[2:]: v for k, v in r.items() if k.startswith(prefix)}
    date, visit, hit = r["date"], r["visit_s"], r["trigger"]
    final = visit + 600
    due = final if hit is None else min(final, hit + delay)
    reason, early = p["reason"], p["split_reason"]
    start, mid, end = p["entry_s"], p["split_s"], p["exit_s"]
    a, b, c = p["entry"], p["split"], p["exit"]
    valid = ("time", "cancel", "gap", "unresolved")
    cancel = reason == "cancel"
    wait = r["confirmed"] and early == "time" and mid < final
    check(
        reason in valid
        and early in valid
        and visit < mid <= end <= 82800
        and (reason != "time" or final <= end < final + 10)
        and (early != "time" or due <= mid < due + 10)
        and p["wait"] == wait
        and (early == "cancel") == (a is None) == (start is None) == cancel
        and (b is None) == (cancel or early == "unresolved")
        and (c is None) == (cancel or reason == "unresolved"),
        "contact path chronology",
    )
    if not cancel:
        check(visit + delay <= start < visit + delay + 10 and start <= mid, "contact delay")
        if b is not None:
            check(p["split_low"] <= min(a, b) <= max(a, b) <= p["split_high"], "contact extrema")
    for clock, value in ((start, a), (mid, b), (end, c)):
        stamp(prices, date, clock, value)
    if reason == "unresolved":
        return None, None
    incoming = r["d"] if r["stage"] == 1 else -r["d"]
    cost = 0 if cancel else fee
    whole = 0 if cancel else 5 * incoming * (c - a)
    first = 0 if cancel else 5 * incoming * (b - a)
    after = 5 * incoming * (c - b) if wait else 0
    realized = 5 * r["rule"] * (c - b) if wait else 0
    net = realized - fee * wait
    paired = dict(
        n=1,
        fees=cost,
        follow_gross=whole,
        follow_net=whole - cost,
        fade_net=-whole - cost,
        early_follow_gross=first,
        early_follow_net=first - cost,
        early_fade_net=-first - cost,
        wait_rule_gross=realized,
        wait_rule_net=net,
        wait_reverse_net=-realized - fee * wait,
        wait_follow_net=after - fee * wait,
        wait_fade_net=-after - fee * wait,
        wait_rule_vs_follow=net - (whole - cost),
        wait_rule_vs_fade=net - (-whole - cost),
    )
    retrospective = None
    if wait:
        sign = 5 * r["rule"]
        retrospective = dict(
            n=1,
            visit_to_trigger=sign * (r["mark"] - r["visit"]),
            trigger_to_fill=sign * (b - r["mark"]),
            fill_to_exit=realized,
            actual_net=net,
            seconds_to_trigger=hit - visit,
            seconds_remaining=final - mid,
        )
    return paired, retrospective


def timing(root, offers, prices):
    report = read(root / "timing.json")
    visits, confirmed = {}, set()
    totals = defaultdict(Counter)
    common = ("level visit_s origin_s pivot_s turn_s atr excursion band trigger mark rule").split()
    for r in records(root, "timing"):
        k = key(r)
        date, s, d, stage = k
        t, hit = r["visit_s"], r["trigger"]
        check(
            k not in visits
            and stage in STAGES
            and d in SIDES
            and r["origin_s"] < r["pivot_s"] < r["turn_s"] < s <= t <= session(date) - 1845
            and (s == t) == (stage == 1)
            and r["quality"] in ("aligned", "unverified"),
            "visit clock",
        )
        visits[k] = r
        if stage == 2:
            parent = visits[date, s, d, 1]
            check(
                parent["confirmed"]
                and parent["rule"] == d
                and parent["trigger"] < t
                and parent["level"] == r["level"],
                "retest parent",
            )
        stamp(prices, date, t, r["visit"])
        stamp(prices, date, r["pivot_s"], r["level"])
        stamp(prices, date, hit, r["mark"])
        h = r["excursion"]
        check(
            (hit is None)
            == (r["status"] == "pending")
            == (r["mark"] is None)
            == (r["rule"] is None)
            and r["confirmed"] == (r["status"] == "confirmed")
            and r["status"] in ("confirmed", "pending", "late", "quality")
            and (hit == t) == (abs(r["visit"] - r["level"]) >= h / 2)
            and (
                hit is None
                or (
                    t <= hit
                    and r["rule"] in SIDES
                    and r["rule"] * (r["mark"] - r["level"]) >= h / 2
                )
            ),
            "confirmation status",
        )
        if date >= "2021" and r["confirmed"]:
            check(
                k in offers and all(offers[k][v] == r[v] for v in common + FEATURES),
                "V14 confirmation",
            )
            confirmed.add(k)
        for scenario, (p, delay, fee) in COSTS.items():
            case = "normal" if scenario == "normal" else "stress"
            paired, retro = timed_path(r, p, delay, fee, prices)
            counts = dict(
                visits=1,
                confirmed=r["confirmed"],
                cancel=r[p + "reason"] == "cancel",
                unresolved=paired is None,
                gap=r[p + "reason"] == "gap",
                early_gap=r[p + "split_reason"] == "gap",
                wait=retro is not None,
            )
            for period, start in PERIODS.items():
                if date < start:
                    continue
                for group in ("both", STAGES[stage]):
                    idx = (case, period, group)
                    totals[idx, "counts"].update(counts)
                    totals[idx, "paired"].update(paired or {})
                    totals[idx, "hindsight"].update(retro or {})
    check(offers.keys() == confirmed, "V14 confirmation coverage")
    for (idx, section), values in totals.items():
        case, period, group = idx
        a = report[case][period][group]
        if section == "counts":
            equal(a, "timing counts", **values)
        else:
            measure(a[section], "timing " + section, values)
    return visits


def conflicts(root, visits):
    report = read(root / "conflicts.json")
    expected = {k for k in visits if k[0] >= "2021" and k[3] == 1}
    summary, coverage, classification = (
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    symbols = {"U": "upper", "L": "lower", "B": "both"}
    for r in records(root, "conflicts"):
        k = key(r)
        check(k in expected, "minute visit")
        expected.remove(k)
        v = visits[k]
        t = v["visit_s"]
        stop = min(v["trigger"] or t + 600, t + 600)
        begin = int(t // 60) + 1
        n = max(0, int((stop - 1) // 60) - begin)
        equal(r, "interior minute window", first_minute=begin, end_s=stop, minutes=n)
        periods = [key for key, date in PERIODS.items() if k[0] >= date]
        for period in periods:
            coverage[period][r["status"]] += 1
        if r["status"] != "matched":
            check(
                r["trace"] is r["deep_trace"] is r["hit"] is r["hit_minute"] is None,
                "excluded minutes",
            )
            continue
        trace, deep = r["trace"], r["deep_trace"]
        check(
            len(trace) == len(deep) == n > 0
            and v["n_split_reason"] == "time"
            and v["n_entry_s"] < stop
            and k[0] <= "2026-07-31"
            and v["quality"] == "aligned"
            and all(
                a in ".ULB" and b in ".ULB" and (a == "B" or b in (".", a))
                for a, b in zip(trace, deep, strict=True)
            ),
            "minute codes",
        )
        j = len(trace) - len(trace.lstrip("."))
        hit = symbols[trace[j]] if j < n else "none"
        equal(r, "first minute hit", hit=hit, hit_minute=begin + j if j < n else None)
        after = trace[max(0, int(v["n_entry_s"] // 60) + 1 - begin) :]
        result = "none"
        if j < n:
            if v["trigger"] is None or v["trigger"] > stop:
                result = "timeout"
            elif hit == "both":
                result = "ambiguous"
            else:
                result = "same" if (v["rule"] == 1) == (hit == "upper") else "opposite"
        for period in periods:
            classification[period][result] += 1
            summary[period].update(
                n=1,
                minutes=n,
                earlier=j < n,
                deep=bool(deep.strip(".")),
                post_entry_n=bool(after),
                post_entry_hits=bool(after.strip(".")),
            )
    check(not expected, "missing minute flags")
    for period in PERIODS:
        equal(
            report[period],
            "minute audit",
            coverage=dict(coverage[period]),
            vs_sample=dict(classification[period]),
            **summary[period],
        )
    return summary["all"]["earlier"]


def design(r):
    b = ceil(2 * r["excursion"]) / 4
    x = r["d"] * (r["visit"] - r["level"])
    angle = 2 * pi * r["s"] / 86400
    raw = [
        1,
        x / b,
        log2(b / 2),
        log2(r["current_atr"] / r["atr"]),
        log2((r["s"] - r["pivot_s"]) / 600),
        log2(r["g_pullback_size"] / 4),
        log2(r["g_return_speed"]),
        2 * r["g_return_eff"] - 1,
        r["g_speed_change"],
        r["g_eff_change"],
        sin(angle),
        cos(angle),
    ]
    return b, (b + x) / (2 * b), [min(4, max(-4, v)) for v in raw]


def labels(r, b, p0):
    out = {}
    if r["trigger"] is not None and r["trigger"] <= r["s"] + 600:
        q = int(r["d"] == r["rule"])
        result = "break" if q else "reject"
    elif r["n_split_reason"] == "time":
        q = min(1, max(0, 0.5 + r["d"] * (r["n_split"] - r["level"]) / (2 * b)))
        result = "expiry"
    else:
        q, result = None, "unknown"
    for p, _, _ in COSTS.values():
        reason = r[p + "split_reason"]
        gross = (
            None
            if reason == "unresolved"
            else 0
            if reason == "cancel"
            else (5 * r["d"] * (r[p + "split"] - r[p + "entry"]))
        )
        out[p + "gross"] = gross
    return dict(q_result=result, q=q, bound_gross=None if q is None else 10 * b * (q - p0), **out)


def projection(beta, x, p0=None):
    dot = sum(u * v for u, v in zip(beta, x, strict=True))
    return dot if p0 is None else p0 / (p0 + (1 - p0) * exp(-dot))


def optimum(fit, train, reduced):
    """Verify zero gradient for the four original fits and the reduced model."""
    names = ("hit", "direct", "paired_bound", "paired_direct")
    beta = fit["coef"]
    check(
        fit["terms"] == TERMS
        and set(beta) == set(names)
        and all(
            len(coef) == len(TERMS) and all(isfinite(x) for x in coef) for coef in beta.values()
        ),
        "coefficient order",
    )
    gradients = {k: [v * (400 if k == "hit" else 1600) for v in beta[k]] for k in names}
    check(len(reduced) == 4, "reduced coefficient order")
    gradients["reduced"] = [400 * v for v in reduced]
    counts = Counter()
    for date, x, p0, gross, labels_ in train:
        q = labels_["q"]
        if q is not None:
            error = projection(reduced, x[:4], p0) - q
            for j, v in enumerate(x[:4]):
                gradients["reduced"][j] += error * v
        pair = q is not None and gross is not None
        targets = (q, gross, labels_["bound_gross"] if pair else None, gross if pair else None)
        for name, target in zip(names, targets, strict=True):
            if target is None:
                continue
            counts[name] += 1
            error = projection(beta[name], x, p0 if name == "hit" else None) - target
            g = gradients[name]
            for j, v in enumerate(x):
                g[j] += error * v
    equal(
        fit,
        "training set",
        first=min(row[0] for row in train),
        latest=max(row[0] for row in train),
        n=len(train),
        n_bounded=counts["hit"],
        n_direct=counts["direct"],
        n_paired=counts["paired_bound"],
        penalty=1600,
        logit_penalty=400,
    )
    residual = max(abs(v) for g in gradients.values() for v in g)
    check(residual < 1e-6, "earlier years' penalized likelihood or squared error")
    return residual


def gate(gross, d):
    return (d if gross > 0 else -d) if abs(gross) > 3.72 + 1e-12 else 0


def accuracy(q, p):
    return 0.5 if p == 0.5 else float((p > 0.5) == bool(q))


def learning(root, visits):
    report = read(root / "learn.json")
    ablation = read(root / "ablation.json")
    pending = {}
    for r in records(root, "learn"):
        k = key(r)
        check(
            k in visits and k not in pending and r["stage"] == 1 and r["visit_s"] == r["s"],
            "learner identity",
        )
        pending[k] = r
    reduced = {}
    for r in records(root, "ablation"):
        k = key(r)
        check(k in pending and k not in reduced and r["visit_s"] == r["s"], "reduced identity")
        reduced[k] = r
    check(reduced.keys() == pending.keys(), "reduced coverage")
    check(set(report["fits"]) == {day[:4] for day in CALENDAR}, "annual coverage")
    train = []
    annual = defaultdict(list)
    classes = defaultdict(Counter)
    scores = defaultdict(Counter)
    visits_n = Counter()
    maxerr = 0
    for k, r in visits.items():
        if k[3] != 1:
            continue
        date = k[0]
        visits_n[date[:4]] += 1
        b, p0, x = design(r)
        if not 0 < p0 < 1:
            continue
        y = labels(r, b, p0)
        gross = y["n_gross"] if r["n_split_reason"] in ("gap", "time") else None
        annual[date[:4]].append((date, x, p0, gross, y))
        if date < "2021":
            continue
        check(k in pending, "missing first-visit forecast")
        saved = pending.pop(k)
        fit = report["fits"][date[:4]]["coef"]
        probability = projection(fit["hit"], x, p0)
        hit = 10 * b * (probability - p0)
        direct = projection(fit["direct"], x)
        hit_side, direct_side = gate(hit, r["d"]), gate(direct, r["d"])
        small = 10 * b * (projection(ablation["fits"][date[:4]], x[:4], p0) - p0)
        equal(reduced[k], "reduced forecast", reduced_gross=small, reduced_side=gate(small, r["d"]))
        equal(
            saved,
            "first-visit forecast",
            p0=p0,
            b=b,
            p_hit=probability,
            hit_gross=hit,
            hit_side=hit_side,
            direct_gross=direct,
            direct_side=direct_side,
            paired_bound=projection(fit["paired_bound"], x),
            paired_direct=projection(fit["paired_direct"], x),
            **y,
        )
        for period, start in PERIODS.items():
            if date < start:
                continue
            classes[period][y["q_result"]] += 1
            q = y["q"]
            if q is not None:
                error = dict(
                    n=1,
                    geometry=(p0 - q) ** 2,
                    adjusted=(probability - q) ** 2,
                    vs_geometry=(probability - q) ** 2 - (p0 - q) ** 2,
                )
                scores[period, "bounded"].update(error)
                if y["q_result"] != "expiry":
                    scores[period, "crossings"].update(error)
                    scores[period, "crossings"].update(
                        accuracy=accuracy(q, probability),
                        geometry_accuracy=accuracy(q, p0),
                        accuracy_gain=accuracy(q, probability) - accuracy(q, p0),
                    )
            for p, _, fee in COSTS.values():
                raw = y[p + "gross"]
                for model, side in (("direct", direct_side), ("hit", hit_side)):
                    if side and raw is not None:
                        charge = 0 if r[p + "split_reason"] == "cancel" else fee
                        value = side * r["d"] * raw
                        scores[period, p, model].update(n=1, gross=value, net=value - charge)
        scores[date[:4]].update(
            scored=1, hit_approved=bool(hit_side), direct_approved=bool(direct_side)
        )
    check(not pending, "extra first-visit forecast")
    for year in sorted(annual):
        if year >= "2021":
            fit = report["fits"][year]
            equal(fit, "annual approvals", year=int(year), **scores[year])
            maxerr = max(maxerr, optimum(fit, train, ablation["fits"][year]))
        train.extend(annual[year])
    for period, start in PERIODS.items():
        n = sum(classes[period].values())
        total = sum(v for year, v in visits_n.items() if year >= start)
        equal(
            report[period],
            "first visits",
            visits=total,
            n=n,
            instant=total - n,
            classes=dict(classes[period]),
        )
        for group in ("bounded", "crossings"):
            measure(report[period][group], "geometry", scores[period, group])
        for name, p in (("normal", "n_"), ("stress", "z_")):
            for model in ("direct", "hit"):
                priced = report[period][name][model + "_approved"]["priced"]
                values = scores[period, p, model]
                equal(
                    priced,
                    "approved proposals",
                    n=values["n"],
                    net=values["net"] / values["n"] if values["n"] else None,
                    gross=values["gross"] / values["n"] if values["n"] else None,
                )
    return sum(classes["all"].values()), maxerr


def cadence(root):
    fit = read(root / "learn.json")["fits"]["2026"]["coef"]
    report = read(root / "cadence-compare.json")
    arms = {k: {} for k in ("one", "three", "locked")}
    for r in records(root, "cadence"):
        k = key(r)
        rows = arms[r["arm"]]
        check(k not in rows and k[0][:4] == "2026" and k[3] == 1, "cadence identity")
        rows[k] = r
        b, p0, x = design(r)
        p = projection(fit["hit"], x, p0)
        h, direct = 10 * b * (p - p0), projection(fit["direct"], x)
        equal(
            r,
            "fixed cadence fit",
            b=b,
            p0=p0,
            p_hit=p,
            hit_gross=h,
            direct_gross=direct,
            hit_side=gate(h, r["d"]),
            direct_side=gate(direct, r["d"]),
            **labels(r, b, p0),
        )
    check(arms["locked"].keys() == arms["three"].keys(), "locked support")
    inputs = [
        "visit",
        "level",
        "pivot_s",
        "excursion",
        "p0",
        "direct_gross",
        "hit_gross",
        *FEATURES,
    ]
    for k, r in arms["three"].items():
        check(r["s"] % 3 == 0 and all(r[f] == arms["locked"][k][f] for f in inputs), "locked input")
    for arm, rows in arms.items():
        group = report[arm]
        equal(group, "cadence labels", labels=dict(Counter(r["q_result"] for r in rows.values())))
        matched = [r for r in rows.values() if None not in (r["mes_entry"], r["mes_split"])]
        equal(
            group["ordinary_mes"],
            "cadence repricing",
            paired=len(matched),
            paired_es_gross=sum(r["n_gross"] for r in matched),
            paired_mes_gross=sum(5 * r["d"] * (r["mes_split"] - r["mes_entry"]) for r in matched),
        )
        for prefix, _, fee in COSTS.values():
            known = [r for r in rows.values() if r[prefix + "gross"] is not None]
            gross = sum(r[prefix + "gross"] for r in known)
            paid = sum(r[prefix + "split_reason"] != "cancel" for r in known)
            equal(
                group[prefix[0]],
                "cadence payoffs",
                known=len(known),
                gross=gross,
                net=gross - fee * paid,
            )
    return len(arms["one"]), len(arms["three"])


def payoff(r, prefix, delay, fee, prices):
    entry, when = r[prefix + "entry"], r[prefix + "entry_s"]
    check(
        (entry is None) == (when is None)
        and (when is None or r["trigger"] + delay <= when < r["trigger"] + delay + 10),
        "level entry",
    )
    stamp(prices, r["date"], when, entry)
    pair = []
    for sign, side in SIDES.items():
        p = prefix + side
        reason, net, at, price = (r[p + k] for k in ("reason", "net", "exit_s", "exit"))
        check(
            reason in ("time", "stop", "cancel", "gap", "unresolved")
            and (reason == "cancel") == (entry is None)
            and (price is None) == (reason in ("cancel", "unresolved"))
            and r["trigger"] < at <= 82800
            and (when is None or when <= at),
            "level settlement",
        )
        stamp(prices, r["date"], at, price)
        if reason == "unresolved":
            check(net is r[p + "gross"] is None, "missing level price")
        else:
            gross = 0 if entry is None else 5 * sign * (price - entry)
            check(
                r[p + "gross"] == gross
                and net == round(gross - (fee if entry is not None else 0), 2),
                "level cash flow",
            )
        pair.append(net)
    if None in pair:
        return None
    long, short = pair
    return long, short, r["rule"] * (long - short) / 2


def level_estimates(summary, n, total, label):
    a, b, z = (v / n for v in total)
    coin = (a + b) / 2
    equal(
        summary, label, n=n, long=a, short=b, coin=coin, advantage=z, follow=coin + z, fade=coin - z
    )


def levels(root, offers, visits, prices):
    report = read(root / "levels.json")
    pivots = {}
    for r in records(root, "levels-pivots"):
        i = (r["date"], r["d"], r["pivot_s"])
        check(
            i not in pivots
            and i[1] in SIDES
            and r["origin_s"] < i[2] < r["confirmed_s"]
            and r["band"] == ceil(2 * r["atr"]) / 4
            and r["excursion"] == max(3, ceil(16 * r["atr"]) / 4),
            "pivot bounds",
        )
        stamp(prices, i[0], i[2], r["pivot"])
        pivots[i] = r
    seen, real = set(), set()
    by_date = Counter()
    omitted = defaultdict(set)
    sums = defaultdict(lambda: [0, 0, 0])
    events = defaultdict(lambda: [0, 0, 0, 0])
    for r in records(root, "levels"):
        date, d, piv, arm, stage = (r[k] for k in ("date", "d", "pivot_s", "arm", "stage"))
        i = date, d, piv
        ident = i, arm, stage
        check(
            i in pivots
            and arm in ARMS
            and stage in STAGES
            and ident not in seen
            and all(v == r[k] for k, v in pivots[i].items()),
            "level identity",
        )
        seen.add(ident)
        by_date[date, arm, stage] += 1
        h = r["excursion"]
        level = r["pivot"] + d * ARMS[arm] * int(3 * h) / 4
        b = ceil(2 * h) / 4
        move = d * (r["visit_mark"] - level)
        equal(
            r,
            "watch",
            level=level,
            null_prob=min(1, max(0, 0.5 + move / (2 * b))),
            pts=min(20, max(8, ceil(32 * r["current_atr"]) / 4)),
        )
        check(
            r["confirmed_s"] < r["s"] <= r["visit_s"] <= r["trigger"]
            and (stage == 1) == (r["s"] == r["visit_s"])
            and r["rule"] in SIDES
            and r["rule"] * (r["mark"] - level) >= b
            and r["kind"] in (("break", "reject", "sweep") if stage == 1 else ("hold", "fail"))
            and (r["kind"] in ("break", "hold")) == (r["rule"] == d)
            and (stage == 1 or (i, arm, 1) in seen),
            "level reaction",
        )
        stamp(prices, date, r["visit_s"], r["visit_mark"])
        stamp(prices, date, r["trigger"], r["mark"])
        if arm == "real":
            k = key(r)
            check(
                k in offers
                and k not in real
                and r["visit_mark"] == visits[k]["visit"]
                and all(r[field] == offers[k][field] for field in REFERENCE),
                "real level vs V14 and contact",
            )
            real.add(k)
        for scenario, args in COSTS.items():
            values = payoff(r, *args, prices)
            if values is None:
                omitted[scenario].add(i)
                continue
            position = sums[scenario, i, arm]
            for j, value in enumerate(values):
                position[j] += value
            for name, start in PERIODS.items():
                if date >= start:
                    group = events[scenario, name, arm]
                    group[0] += 1
                    for j, value in enumerate(values, 1):
                        group[j] += value
    check(real == offers.keys(), "real level coverage")
    audit = records(root, "levels-audit")
    for day in CALENDAR:
        for arm in ARMS:
            r = next(audit)
            equal(
                r,
                "reaction audit",
                date=day,
                arm=arm,
                primary=by_date[day, arm, 1] + r["primary_excluded"],
                retests=by_date[day, arm, 2] + r["retest_excluded"],
            )
    check(next(audit, None) is None, "extra audit row")
    for scenario in COSTS:
        for period, start in PERIODS.items():
            a = report[scenario][period]
            outcomes = a["pivots"]
            keep = [i for i in pivots if i[0] >= start and i not in omitted[scenario]]
            total = sum(i[0] >= start for i in pivots)
            n = len(keep)
            equal(outcomes, "pivot support", total=total, n=n, omitted=total - n)
            counts = Counter(i[0][:7] for i in keep)
            diff = Counter()
            for arm in ARMS:
                totals = [0, 0, 0]
                weight = 1 if arm == "real" else -0.5
                for i in keep:
                    values = sums.get((scenario, i, arm))
                    if values is not None:
                        diff[i[0][:7]] += weight * values[2]
                        for j, value in enumerate(values):
                            totals[j] += value
                level_estimates(outcomes[arm], n, totals, "per pivot")
                k, *values = events[scenario, period, arm]
                level_estimates(a["conditional"]["all"][arm], k, values, "per decision")
            equal(
                outcomes["contrast"],
                "level effect",
                advantage=sum(diff.values()) / n,
                advantage_ci=limits(resample(diff, counts, start)),
            )
    return len(pivots), len(seen)


def verify(root):
    source = root.parent / "model14"
    manifest(root, REQUIRED, all_files=True)
    manifest(source, PRIOR, all_files=False)
    offers, books = archive(source)
    prior_studies(root, offers, books)
    pairs = feed(root, books)
    prices = defaultdict(dict)
    visits = timing(root, offers, prices)
    earlier = conflicts(root, visits)
    forecasts, residual = learning(root, visits)
    fine, coarse = cadence(root)
    pivots, reactions = levels(root, offers, visits, prices)
    return (
        f"Verified {len(offers):,} V14 reactions, {pairs['broad']:,} minute pairs and "
        f"{pairs['dated']:,} dated pairs.\n"
        f"Checked {len(visits):,} visits including 2020, {earlier:,} earlier minute touches, "
        f"{forecasts:,} forecasts, {pivots:,} pivots and {reactions:,} watch outcomes.\n"
        f"Checked {fine} one-second visits and {coarse} three-second visits with locked paths.\n"
        f"Maximum annual fit gradient residual {residual:.3g}. "
        "This checks the published evidence only. It does not validate live trading."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model15"))
    print(verify(parser.parse_args().folder))
