"""Replay V17 retrospective weighting and activity probes from the original clocks."""

from collections import Counter
from math import fsum

from .m6_verify import check, read
from .m6c_verify import CALENDAR
from .m15_verify_archive import equal, quantile
from .m16_verify import mean, paired
from .m16_verify_cash import YEARS, compare, orders, route, summarize
from .m16_verify_inputs import CASES, trade
from .m17_verify_inputs import MODELS, match, project, ridge, sign

WEIGHTED = ("es", "breadth")
RECENT = [d for d in CALENDAR if d >= "2025"]
PACE_DAYS = [d for d in CALENDAR if d >= "2022"]
FILES = {"pace.json", "pace.csv.gz", "weight.json", "weight-fits.json", "weight.csv.gz"}


def weight_fit(folder, rows, cash):
    fits = read(folder / "weight-fits.json")
    check(set(fits) == set(YEARS), "weighted years")
    for year, fit in fits.items():
        prior = [r for r in rows.values() if r["cash"] and r["date"] < year]
        check(set(fit) == set(WEIGHTED), "weighted controls")
        for name in WEIGHTED:
            ridge(fit[name], prior, year, MODELS[name], weighted=True)
    revised = {}
    for k, line in match(folder, "weight", cash):
        r = cash[k]
        year = r["date"][:4]
        for model in WEIGHTED:
            source = "es" if model == "breadth" and not r["c_ok"] else model
            x = [r[f] for f in MODELS[source]]
            c, d = project(x, fits[year][source])
            c *= 5 * r["pts"]
            d *= 5 * r["pts"]
            check(
                abs(line[model + "_common"] - c) < 1e-10
                and abs(line[model + "_direction"] - d) < 1e-10
                and line[model + "_side"] == trade(c, d, 1),
                "weighted prediction",
            )
        revised[k] = {**r, **line}
    return revised


def weight_scores(out, original, revised, name, p, start):
    sample = [k for k, r in original.items() if k[0] >= start]
    old = {k for k in sample if original[k][name + "_side"]}
    new = {k for k in sample if revised[k][name + "_side"]}
    equal(
        out["approvals"],
        "weighted selection",
        original=len(old),
        weighted=len(new),
        original_cap=sum(original[k]["pts"] == 20 for k in old),
        weighted_cap=sum(original[k]["pts"] == 20 for k in new),
        added=len(new - old),
        removed=len(old - new),
        reversed=sum(original[k][name + "_side"] != revised[k][name + "_side"] for k in old & new),
    )
    priced = [
        k
        for k in sample
        if all(
            original[k][p + suffix] is not None
            for suffix in ("_entry", "_long_gross", "_short_gross")
        )
    ]
    before = []
    after = []
    delta_c = []
    delta_d = []
    for k in priced:
        r = original[k]
        a, b = r[p + "_long_gross"], r[p + "_short_gross"]
        old_c, new_c = [(q[name + "_common"] - (a + b) / 2) ** 2 for q in (r, revised[k])]
        old_d, new_d = [(q[name + "_direction"] - (a - b) / 2) ** 2 for q in (r, revised[k])]
        before.append(old_c + old_d)
        after.append(new_c + new_d)
        delta_c.append(new_c - old_c)
        delta_d.append(new_d - old_d)
    equal(
        out["errors"],
        "weighted error",
        n=len(priced),
        original=mean(before),
        weighted=mean(after),
        delta_common=mean(delta_c),
        delta_direction=mean(delta_d),
    )
    paired(
        out["errors"],
        "delta",
        [original[k] for k in priced],
        [x + y for x, y in zip(delta_c, delta_d, strict=True)],
        start,
    )


def weighting(folder, rows, cash, propose, resolve):
    report = read(folder / "weight.json")
    equal(report, "weighted sampling", draws=5000, seed=4017)
    revised = weight_fit(folder, rows, cash)
    for name in WEIGHTED:
        for case, (p, _, _) in CASES.items():
            old = list(route(propose(cash, name), name, case, resolve))
            new = list(route(propose(revised, name), name, case, resolve))
            for period, days in (("all", CALENDAR), ("recent", RECENT)):
                out = report[period][case][name]
                summarize(out["original"], old, days, False)
                summarize(out["weighted"], new, days, False)
                compare(out["difference"], new, old, days)
                weight_scores(out, cash, revised, name, p, days[0][:4])


def cutoffs(report, cash):
    """Prior evaluation years only. Every cash clock counts, including passes."""
    prior = []
    result = {}
    for year in YEARS:
        scores = [
            r["breadth_common"] + abs(r["breadth_direction"])
            for k, r in cash.items()
            if k[0].startswith(year)
        ]
        if prior:
            cutoff = quantile(sorted(prior), 0.90)
            equal(
                report[year],
                "historical percentile",
                n_prior=len(prior),
                cutoff=cutoff,
                cash=len(scores),
                ties=scores.count(cutoff),
            )
            result[year] = cutoff
        prior.extend(scores)
    return result


def pace_offers(cash, policy, limits):
    for k, r in cash.items():
        year = k[0][:4]
        if year < "2022":
            continue
        side = r["breadth_side"]
        score = r["breadth_common"] + abs(r["breadth_direction"])
        if policy == "pace" and not side and score >= limits[year]:
            side = sign(r["breadth_direction"])
        if side:
            yield r, side, score, round(r["pts"] * 500)


def added(report, log, days, fee):
    dates = set(days)
    orders = [r for r in log if r["date"] in dates]
    sub = [r for r in orders if r["added"] == "True"]
    fills = [r for r in sub if r["net"] is not None]
    equal(report, "proposal days", dates_with_approval=len({r["date"] for r in orders}))
    equal(
        report["added"],
        "additional approvals",
        approvals=len(sub),
        dates=len({r["date"] for r in sub}),
        below_cost=sum(r["forecast"] < fee for r in sub),
        mean_forecast=mean([r["forecast"] for r in sub]),
        routing=dict(Counter(r["status"] for r in sub)),
        n=len(fills),
        unresolved=sum(r["reason"] == "unresolved" for r in sub),
        forecast_net=round(fsum(r["forecast"] - fee for r in fills), 2),
        gross=sum(r["gross"] for r in fills),
        cost=sum(r["cost"] for r in fills),
        net=sum(r["net"] for r in fills),
    )


def pace(folder, cash, resolve):
    report = read(folder / "pace.json")
    check(report["days"] == PACE_DAYS, "pace calendar")
    limits = cutoffs(report["cutoffs"], cash)
    published = orders(folder, "pace.csv.gz")
    periods = {"all": PACE_DAYS, "recent": RECENT}
    for case, (_, _, cents) in CASES.items():
        books = {}
        for policy in ("breadth", "pace"):
            pending = pace_offers(cash, policy, limits)
            log = list(route(pending, policy, case, resolve))
            books[policy] = log
            for r, found in zip(log, published.pop((policy, case)), strict=True):
                r["cutoff"] = limits[r["date"][:4]]
                r["added"] = str(cash[r["date"], r["s"]]["breadth_side"] == 0)
                equal(found, "pace trade", **r)
            info = report["accounts"][policy][case]
            equal(info, "pace restart", ending=30_000 + sum(r["net"] or 0 for r in log))
            for part, days in periods.items():
                out = info if part == "all" else info[part]
                summarize(out, log, days, False)
                added(out, log, days, cents / 100)
            for year in limits:
                days = [d for d in PACE_DAYS if d.startswith(year)]
                summarize(info["annual"][year], log, days, False)
                added(info["annual"][year], log, days, cents / 100)
        for part, days in periods.items():
            out = report["differences"][case][part]
            compare(out, books["pace"], books["breadth"], days)
            selected = set(days)
            new, old = [
                {
                    (r["date"], r["s"]): r
                    for r in books[name]
                    if r["date"] in selected and r["net"] is not None
                }
                for name in ("pace", "breadth")
            ]
            added_keys = {k for k in new if new[k]["added"] == "True"}
            for group, source, keys in (
                ("added", new, added_keys),
                ("displaced", old, old.keys() - new.keys()),
                ("restored", new, new.keys() - added_keys - old.keys()),
            ):
                equal(
                    out[group],
                    "activity attribution",
                    n=len(keys),
                    net=sum(source[k]["net"] for k in keys),
                )
    check(not published, "unexpected activity policy")


def extra(folder, rows, evaluation, propose, resolve):
    cash = {k: r for k, r in evaluation.items() if r["cash"]}
    pace(folder, cash, resolve)
    weighting(folder, rows, cash, propose, resolve)
