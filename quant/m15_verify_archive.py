"""Independent V14 controls for the V15 audit. Uses only the Python standard library."""

import csv
import gzip
import re
from collections import Counter, defaultdict
from functools import cache
from itertools import islice
from math import fsum, isfinite, sqrt
from statistics import NormalDist, fmean, stdev

from .m6_verify import _indices, check, read, same
from .m6c_verify import CALENDAR

KEY = ("date", "s", "d", "stage")
SIDES = {1: "long_", -1: "short_"}
COSTS = {"normal": ("n_", 6, 3.72), "both": ("z_", 12, 6.22)}
PERIODS = {"all": "2021", "recent": "2025"}
TEXT = set(
    "date arm quality kind status dated_status symbol policy scenario q_result "
    "trace deep_trace hit block period".split()
)
PATHS = [
    p + k
    for p, _, _ in COSTS.values()
    for k in [
        "entry",
        "entry_s",
        *(s + f for s in SIDES.values() for f in ("exit_s", "exit", "reason", "gross", "net")),
    ]
]
REFERENCE = [
    *KEY,
    *PATHS,
    *(
        "origin_s pivot_s atr band excursion level visit_s base_trigger trigger mark current_atr "
        "kind rule quality pts"
    ).split(),
]
EXTRA = (
    "v13_signed_r v13_best v13_side signed_r market_r best_side v14_side turn_s "
    "g_pullback_size g_return_speed g_return_eff g_speed_change g_eff_change"
).split()


def key(row):
    return tuple(row[k] for k in KEY)


def records(folder, name, columns=None):
    """Read selected columns and reject malformed rows or nonfinite exported values."""
    with gzip.open(folder / f"{name}.csv.gz", "rt", newline="", encoding="utf-8") as stream:
        lines = csv.reader(stream, strict=True)
        header = next(lines, [])
        check(header and len(header) == len(set(header)), f"{name} header")
        use = set(columns or header)
        check(use <= set(header), f"{name} required columns")
        spec = [(i, k, k in TEXT or k.endswith("reason")) for i, k in enumerate(header) if k in use]
        for line in lines:
            check(len(line) == len(header), f"{name} row width")
            row = {}
            for i, k, text in spec:
                raw = line[i]
                value = None if not raw else raw if text else float(raw)
                if not text and value is not None and not isfinite(value):
                    raise ValueError(f"Nonfinite {name} {k} at {lines.line_num}")
                row[k] = value
            yield row


def equal(record, label, **expected):
    for k, value in expected.items():
        got = record[k]
        if isinstance(value, (int, float)):
            ok = type(got) in (int, float) and same(got, value)
        elif isinstance(value, (list, tuple)):
            ok = len(got) == len(value) and all(same(a, b) for a, b in zip(got, value, strict=True))
        else:
            ok = got == value
        if not ok:
            raise ValueError(f"{label} {k}: expected {value}, found {got}")


def quantile(values, p):
    i = (len(values) - 1) * p
    j = int(i)
    return values[j] + (i - j) * (values[min(len(values) - 1, j + 1)] - values[j])


@cache
def samples(n, block=1):
    stream = _indices(n)
    return [
        bytes((i + j) % n for i in islice(stream, n // block) for j in range(block))
        for _ in range(5000)
    ]


def resample(totals, counts, start, block=1):
    """Pool whole months in each draw and divide by the resampled count."""
    names = sorted({day[:7] for day in CALENDAR if day >= start})
    values = [totals.get(m, 0) for m in names]
    sizes = [counts.get(m, 0) for m in names]
    check(len(names) % block == 0 and set(counts) <= set(names), "resampling calendar")
    return sorted(
        sum(values[i] for i in draw) / n
        for draw in samples(len(names), block)
        if (n := sum(sizes[i] for i in draw))
    )


def limits(sorted_values):
    return [quantile(sorted_values, p) for p in (0.025, 0.975)]


def archive(folder):
    check(read(folder / "summary.json")["days"] == CALENDAR, "V14 sessions")
    offers = {}
    valid = set(CALENDAR)
    for r in records(folder, "offers", [*REFERENCE, *EXTRA]):
        check(r["date"] in valid and key(r) not in offers, "V14 reference key")
        x, v = r["signed_r"], r["v13_signed_r"]
        direction = 1 if x >= 0 else -1
        equal(
            r,
            "V14 direction",
            best_side=direction,
            v14_side=direction if abs(x) * 5 * r["pts"] > 3.72 + 1e-12 else 0,
            v13_best=r["d"] if not v else 1 if v > 0 else -1,
        )
        check(r["v13_side"] in (0, r["v13_best"]), "V13 direction")
        offers[key(r)] = r
    books = defaultdict(dict)
    for model, file in (("v13", "v13-ledger"), ("v14", "ledger")):
        for r in records(folder, file):
            if r["policy"] not in ("model", "shadow"):
                continue
            k = key(r)
            bucket = books[model, r["scenario"], r["policy"]]
            check(k in offers and k not in bucket, "V14 order identity")
            ref = offers[k]
            p, _, _ = COSTS[r["scenario"]]
            path = p + SIDES[r["side"]]
            equal(
                r,
                "V14 ledger",
                side=ref[model + "_side"],
                trigger=ref["trigger"],
                entry=ref[p + "entry"],
                entry_s=ref[p + "entry_s"],
                **{f: ref[path + f] for f in ("net", "exit_s", "exit", "reason")},
            )
            bucket[k] = r
    return offers, books


def routed(offers, books, model, scenario, shadow=False):
    """Price every proposal on its own, and update cash only after an order is released."""
    score = "signed_r" if model == "v14" else "v13_signed_r"
    best = "best_side" if model == "v14" else "v13_best"
    p, _, fee = COSTS[scenario]
    orders = books[model, scenario, "shadow" if shadow else "model"]
    cash = 3_000_000
    day, pending = None, None
    result = {}

    def priority(r):
        return r["date"], r["trigger"], -abs(r[score]), r["s"], r["d"], r["stage"]

    for r in sorted(offers.values(), key=priority):
        k, t, side = key(r), r["trigger"], r[best]
        if pending and (day != r["date"] or t >= pending["exit_s"]):
            cash += round(100 * (pending["net"] or 0))
            halted = pending["reason"] in ("gap", "unresolved")
            pending = None
        if day != r["date"]:
            day, opening, halted = r["date"], cash, False
        path = p + SIDES[side]
        net, reason = r[path + "net"], r[path + "reason"]
        risk = round(500 * r["pts"] + 100 * fee)
        if not r[model + "_side"]:
            status = "pass"
        elif pending:
            status = "occupied"
        elif halted:
            status = "halt"
        elif not shadow and cash - risk < 2_000_000:
            status = "floor"
        elif not shadow and risk > min(12_000, 30_000 + cash - opening):
            status = "loss_budget"
        else:
            status = reason if reason in ("cancel", "unresolved") else "filled"
            check(k in orders, "missing routed order")
            pending = orders[k]
        check((status in ("filled", "cancel", "unresolved")) == (k in orders), "extra order")
        result[k] = status, net, reason, side
    return result


def reassigned(rows, offers, result):
    """Average each cell's total k times its mean, before any occupancy checks."""
    cells = defaultdict(list)
    for k, (status, net, _, side) in rows.items():
        if net is None:
            continue
        r = offers[k]
        base = r["date"], 55800 <= r["trigger"] < 79200
        stop = int(r["pts"] > 10) + int(r["pts"] > 15)
        fields = {
            "reaction": (r["rule"],),
            "risk": (side, stop),
            "intersection": (r["rule"], side, stop),
        }
        for name, ids in fields.items():
            cells[name, base, ids].append((status != "pass", net))
    tally = defaultdict(Counter)
    for (name, _, _), group in cells.items():
        chosen = [v for take, v in group if take]
        for subset in ["all", "varied"] if len(chosen) < len(group) else ["all"]:
            tally[name, subset].update(
                n=len(chosen), actual=fsum(chosen), placebo=len(chosen) * fmean(v for _, v in group)
            )
    for (name, subset), c in tally.items():
        n = c["n"]
        a, b = (c[k] / n if n else None for k in ("actual", "placebo"))
        equal(
            result[name][subset],
            "reassignment",
            n=n,
            actual=a,
            placebo=b,
            lift=a - b if n else None,
        )


def compare_selection(rows, shadow, offers, result):
    equal(
        result, "pool", opportunities=len(rows), known=sum(v[1] is not None for v in rows.values())
    )
    reassigned(rows, offers, result)
    groups = defaultdict(list)
    for k, (status, net, _, _) in rows.items():
        if status != "pass":
            groups[status].append((k[0], net))
            groups["approved"].append((k[0], net))
    check(groups.keys() <= result["routing"].keys(), "status coverage")
    for name, item in result["routing"].items():
        priced = [(date, v) for date, v in groups[name] if v is not None]
        values = [v for _, v in priced]
        equal(
            item,
            f"route {name}",
            count=len(groups[name]),
            n=len(values),
            dates=len({d for d, _ in priced}),
            sum=fsum(values),
            mean=fmean(values) if values else None,
        )
        if "contribution" in item:
            fills = result["routing"]["filled"]["mean"]
            equal(
                item,
                "gap attribution",
                contribution=fsum(v - fills for v in values) / result["routing"]["approved"]["n"],
            )
    if shadow is not None:
        for name, item in result["shadow"].items():
            amounts = []
            for k, (status, net, _, _) in rows.items():
                taken = shadow[k][0] == "filled"
                if (taken and name in (status, "all")) or (
                    name == "displaced" and status == "filled" and not taken
                ):
                    amounts.append(net)
            equal(item, "shadow routing", n=len(amounts), net=fsum(amounts))


def precision(rows, offers, report, start, fee):
    power = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)
    for group, mode in (("all", 0), ("approvals", 1), ("fills", 2)):
        totals, counts = Counter(), Counter()
        values, gross, forecast = [], [], []
        for k, (status, net, reason, _) in rows.items():
            if net is None or mode and (status == "pass" or mode == 2 and status != "filled"):
                continue
            totals[k[0][:7]] += net
            counts[k[0][:7]] += 1
            values.append(net)
            gross.append(net + (0 if reason == "cancel" else fee))
            forecast.append(abs(offers[k]["signed_r"]) * 5 * offers[k]["pts"] - 3.72)
        one = resample(totals, counts, start)
        three = resample(totals, counts, start, 3)
        err = stdev(one)
        equal(
            report[group],
            f"sampling {group}",
            n=len(values),
            net=fmean(values),
            gross=fmean(gross),
            forecast=fmean(forecast),
            se_iid=stdev(values) / sqrt(len(values)),
            se_month=err,
            se_3month=stdev(three),
            mde80=power * err,
            row_equivalent=(stdev(values) / err) ** 2,
            net_ci=limits(one),
            net_ci_3month=limits(three),
        )


def slopes(rows, offers, prefix, report):
    pairs, slots = [], Counter()
    for k in rows:
        r = offers[k]
        a, b = r[prefix + "long_net"], r[prefix + "short_net"]
        if None not in (a, b):
            slot = k[0], r["trigger"] // 1800
            slots[slot] += 1
            pairs.append((slot, r["signed_r"], (a - b) / (10 * r["pts"]), r["market_r"]))
    for equal_slots in (False, True):
        data = report["equal_slot"] if equal_slots else report
        items = [(m[0][:4], 1 / slots[m] if equal_slots else 1, x, y) for m, x, y, _ in pairs]

        def means(group):
            mass = fsum(w for _, w, x, y in group)
            return (
                fsum(w * x for _, w, x, y in group) / mass,
                fsum(w * y for _, w, x, y in group) / mass,
            )

        years = {a: means([v for v in items if v[0] == a]) for a in {v[0] for v in items}}
        avg = means(items)
        for name in ("origin", "centered", "within_year"):
            xy = xx = 0
            for year, w, x, y in items:
                a, b = (0, 0) if name == "origin" else avg if name == "centered" else years[year]
                xy += w * (x - a) * (y - b)
                xx += w * (x - a) ** 2
            equal(data, "calibration", n=len(items), **{name: xy / xx})
    return {
        "vs_zero": fmean((x - y) ** 2 - y * y for _, x, y, _ in pairs),
        "vs_market": fmean((x - y) ** 2 - (m - y) ** 2 for _, x, y, m in pairs),
    }


def prior_studies(root, offers, books):
    selection, stats = (read(root / (k + ".json")) for k in ("selection", "stats"))
    for sign in (-1, 1):
        equal(
            selection["fair_walk"][str(sign)],
            "fair walk",
            actual=0,
            placebo=sign / 2,
            lift=-sign / 2,
        )
    indices = {}
    for scenario, (prefix, _, fee) in COSTS.items():
        shadow = routed(offers, books, "v14", scenario, True)
        for model in ("v13", "v14"):
            routes = routed(offers, books, model, scenario)
            for period, start in {**PERIODS, "late_2026": "2026-08-01"}.items():
                rows = {k: v for k, v in routes.items() if k[0] >= start}
                compare_selection(
                    rows,
                    shadow if model == "v14" else None,
                    offers,
                    selection[scenario][model][period],
                )
                if model != "v14" or period not in PERIODS:
                    continue
                precision(rows, offers, stats[scenario][period], start, fee)
                control = slopes(rows, offers, prefix, stats["calibration"][scenario][period])
                if scenario == "normal":
                    selected = [k for k, v in rows.items() if v[0] != "pass" and v[1] is not None]
                    indices[period] = dict(
                        **control,
                        approved=len(selected),
                        net=fmean(rows[k][1] for k in selected),
                        forecast=fmean(
                            offers[k]["signed_r"] * rows[k][3] * 5 * offers[k]["pts"] - 3.72
                            for k in selected
                        ),
                        long_share=fmean(rows[k][3] == 1 for k in selected),
                    )
    trials = defaultdict(dict)
    for r in records(root, "stats-refits"):
        group = trials[r["block"], r["period"]]
        check(r["draw"] not in group, "duplicate signed draw")
        group[r["draw"]] = r
    check(set(trials) == {(b, p) for b in ("date", "month") for p in PERIODS}, "refit coverage")
    for (block, period), draws in trials.items():
        check(draws.keys() == set(range(1000)), "sign draws")
        equal(draws[0], "original results", **indices[period])
        summary = stats["symmetry"][block]
        if period == "recent":
            summary = summary["recent"]
        for name in indices[period]:
            values = sorted(r[name] for j, r in draws.items() if j and r[name] is not None)
            base = draws[0][name]
            equal(
                summary[name],
                "refit summary",
                observed=base,
                draws=len(values),
                q025=quantile(values, 0.025),
                median=quantile(values, 0.5),
                q975=quantile(values, 0.975),
                le=sum(v <= base for v in values),
                ge=sum(v >= base for v in values),
                positive=sum(v > 0 for v in values),
            )


def feed(root, books):
    table = books["v14", "normal", "model"]
    seen, prices = set(), {}
    totals, counts = defaultdict(Counter), Counter()
    for r in records(root, "feed"):
        k = key(r)
        check(k in table and k not in seen and table[k]["trigger"] == r["trigger"], "feed order")
        seen.add(k)
        order = table[k]
        if order["reason"] in ("cancel", "unresolved"):
            check(r["status"] == order["reason"], "unpriced order")
            continue
        for side in ("entry", "exit"):
            check(r[side + "_minute"] == order[side + "_s"] // 60 + 1, "strict next minute")
        dated = r["dated_status"] == "matched"
        if r["status"] != "matched":
            check(not dated, "dated without broad match")
            continue
        check(r["entry_minute"] < r["exit_minute"], "positive interval")
        values = dict(original=order["net"])
        types = ["snap", "annual"]
        if dated:
            check(re.fullmatch(r"ES[HMUZ][0-9]", r["symbol"]), "dated contract")
            types.extend(["dated_es", "dated_mes"])
        for source in types:
            pair = []
            for side in ("entry", "exit"):
                t = r[side + "_minute"] * 60
                if source == "snap":
                    lag = r["snap_" + side + "_lag"]
                    check(0 <= lag <= 6 and lag % 1 == 0, "minute delay")
                    t += lag
                ticks = r[source + "_" + side + "_ticks"]
                price = order[side] + ticks / 4
                ref = source, k[0], t
                check(
                    price > 0 and ticks % 1 == 0 and prices.setdefault(ref, price) == price,
                    "common minute price",
                )
                pair.append(price)
            values[source] = order["side"] * 5 * (pair[1] - pair[0]) - 3.72
        values.update(
            retiming=values["snap"] - values["original"],
            source=values["annual"] - values["snap"],
            combined=values["annual"] - values["original"],
        )
        if dated:
            values.update(
                dated_source=values["dated_es"] - values["annual"],
                micro=values["dated_mes"] - values["dated_es"],
            )
        for group in (
            ["broad"] + (["recent"] if k[0] >= "2025" else []) + (["dated"] if dated else [])
        ):
            counts[group] += 1
            totals[group].update(
                {
                    k: v
                    for k, v in values.items()
                    if group == "dated"
                    or k not in ("dated_es", "dated_mes", "dated_source", "micro")
                }
            )
    check(seen == table.keys(), "feed order coverage")
    summary = read(root / "feed.json")
    for group in ("broad", "recent", "dated"):
        equal(summary[group], "feed", n=counts[group])
        equal(summary[group]["totals"], "feed totals", **totals[group])
    return counts
