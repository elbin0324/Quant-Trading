"""Verify the exported V17 clock, stop evidence and prior-only mirrored regressions."""

from collections import defaultdict
from datetime import date
from math import fsum
from statistics import fmean

from .m6_verify import DAYS, check, read, session
from .m15_verify import stamp
from .m15_verify_archive import equal, records
from .m16_verify_cash import YEARS
from .m16_verify_inputs import CASES, trade

GRID = range(3600, 79201, 1800)
CASH = range(59400, 77401, 1800)
ES = "es_return es_lag es_impulse es_location es_pressure es_extension es_hold es_retest es_fail".split()
CONTEXT = "c_sector c_sign c_cyclic c_bond".split()
MODELS = {"momentum": ES[:1], "es": ES, "breadth": ES + CONTEXT, "all": ES}


def sign(x):
    return (x > 0) - (x < 0)


def match(folder, name, expected):
    unseen = set(expected)
    for r in records(folder, name):
        k = r["date"], r["s"]
        check(k in unseen, f"{name} repeated or unknown clock")
        unseen.remove(k)
        yield k, r
    check(not unseen, f"{name} missing clock")


def eligible(a):
    day = date.fromisoformat(a["date"])
    t = a["s"]
    friday = 15 + (4 - day.replace(day=1).weekday()) % 7
    if day.month % 3 == 0 and 2 <= friday - day.day <= 8:
        return "roll"
    if a["status"] == "missing":
        return "missing"
    if t == 79200 and a["date"] < "2021-06-28":
        return "runway"
    if a["mark_s"] is None:
        return "no_mark"
    check(0 <= a["mark_s"] <= t, "future clock")
    if t - a["mark_s"] > 6:
        return "late"
    if a["quality"] not in ("aligned", "unverified"):
        return "quality"
    return "history" if a["status"] == "history" else "valid"


def geometry(r, a, prices):
    day, t, price = r["date"], r["s"], r["mark"]
    check(a["mark_s"] == r["mark_s"] and t - 6 <= r["mark_s"] <= t, "anchor timestamp")
    stamp(prices, day, r["mark_s"], price)
    for m, k in ((45, None), (16, "open_16"), (15, "open_15"), (5, "close_5"), (1, "close_1")):
        when = a[f"s_{m}"]
        check(0 <= t - 60 * m - when <= 10 and when % 1 == 0, "predecision endpoints")
        if k:
            stamp(prices, day, when, a[k])
    bottom, top, low, high, lo, hi = (
        a[k] for k in ("low_30", "high_30", "low_15", "high_15", "low_5", "high_5")
    )
    start, end = a["open_15"], a["close_5"]
    up, down = a["up"], a["down"]
    check(
        all(x > 0 and x % 0.25 == 0 for x in (bottom, top, low, high, lo, hi))
        and bottom <= start <= top
        and bottom <= a["open_16"] <= top
        and low <= start <= high
        and low
        <= lo
        <= min(price, end, a["close_1"])
        <= max(price, end, a["close_1"])
        <= hi
        <= high
        and up in range(311)
        and down in range(311)
        and up + down <= r["mark_s"] - a["s_5"],
        "clock ranges",
    )
    width = high - low
    pts = min(20, max(4, width))
    d = 1 if end > top else -1 if end < bottom else 0
    boundary = top if d > 0 else bottom
    failed = d and d * (price - boundary) <= 0
    touched = lo <= top if d > 0 else hi >= bottom
    values = [
        (price - start) / pts,
        (a["close_1"] - a["open_16"]) / pts,
        (end - start) / pts,
        2 * (price - low) / width - 1 if width else 0,
        (up - down) / (up + down) if up + down else 0,
        (end - boundary) / pts if d else 0,
        d if not touched else 0,
        d if touched and not failed else 0,
        -d if failed else 0,
    ]
    equal(
        r,
        "clock",
        pts=pts,
        cash=int(t in CASH),
        **dict(zip(ES, [max(-4, min(4, v)) for v in values], strict=True)),
    )


def breadth(b):
    ok, t = b["c_ok"], b["s"]
    check(
        ok in (0, 1)
        and all(-4 <= b[k] <= 4 and (ok or not b[k]) for k in CONTEXT)
        and b["c_sign"] * 4 in range(-4, 5),
        "coverage or missing values",
    )
    for endpoint, offset in (("start", 960), ("end", 60)):
        age = b["age_" + endpoint]
        s = b["c_" + endpoint]
        check(
            (s == -1 or 0 <= t - offset - s <= 6)
            and age in range(-1, 181)
            and (not ok or (s != -1 and 0 <= age < 60)),
            "lagged ETF clocks",
        )


def check_path(r, paths, prices):
    day, t = r["date"], r["s"]
    for p, delay, _ in CASES.values():
        start, entry = paths[p + "_entry_s"], paths[p + "_entry"]
        stamp(prices, day, start, entry)
        check(
            (start is None) == (entry is None)
            and (start is None or t + delay <= start < t + delay + 10),
            "entry",
        )
        for name, side in (("long", 1), ("short", -1)):
            end, price, reason, gross, hit, mark, low, high, stop = (
                paths[f"{p}_{name}_{k}"]
                for k in (
                    "exit_s",
                    "exit",
                    "reason",
                    "gross",
                    "trigger",
                    "mark",
                    "low",
                    "high",
                    "stop",
                )
            )
            check(
                reason in ("time", "stop", "cancel", "gap", "unresolved")
                and t < end <= session(day)
                and (price is None) == (reason in ("unresolved", "cancel"))
                and (hit is None) == (mark is None)
                and (entry is None) == (reason == "cancel"),
                "exit status",
            )
            stamp(prices, day, end, price)
            stamp(prices, day, hit, mark)
            if reason == "cancel":
                check(stop is None and hit is None and gross == 0, "cancel payoff")
                continue
            check(start <= end and stop == entry - side * r["pts"], "stop from fill")
            due = t + 1790
            if hit is not None:
                check(start < hit <= min(end, due) and side * (mark - stop) <= 0, "observed stop")
                due = min(due, hit + delay)
            if reason in ("stop", "time"):
                check(
                    due <= end < due + 10 and (reason == "stop") == (due < t + 1790),
                    "liquidation clock",
                )
            if reason == "unresolved":
                check(gross is None, "unknown payoff")
            else:
                check(
                    gross == 5 * side * (price - entry)
                    and low <= min(entry, price) <= max(entry, price) <= high
                    and (mark is None or low <= mark <= high),
                    "path payoff",
                )
    r.update(paths)


def coverage(report, group):
    found = [r for r in group if min(r["c_start"], r["c_end"]) >= 0]
    fresh = [r for r in found if all(0 <= r[k] < 60 for k in ("age_start", "age_end"))]
    ok = sum(r["c_ok"] for r in group)
    equal(
        report,
        "ETF availability",
        cash=len(group),
        ok=ok,
        fallback=len(group) - ok,
        missing_endpoints=len(group) - len(found),
        stale_or_unavailable=len(found) - len(fresh),
        interrupted=len(fresh) - ok,
    )


def inputs(folder):
    grid = {(day, s) for day in DAYS for s in GRID}
    valid = {}
    missing = defaultdict(int)
    for k, a in match(folder, "clock-audit", grid):
        check(a["status"] == eligible(a), "clock disposition")
        if a["status"] == "valid":
            valid[k] = a
        elif a["status"] == "missing":
            missing[k[0]] += 1
    check(all(n == len(GRID) for n in missing.values()), "complete missing session")
    prices = defaultdict(dict)
    rows = {}
    for k, r in match(folder, "clock", valid):
        check(set(r) == {"date", "s", "mark_s", "mark", "cash", "pts", *ES}, "clock fields")
        geometry(r, valid[k], prices)
        rows[k] = r
    cash_grid = []
    for k, b in match(folder, "breadth", {k for k in grid if k[1] in CASH}):
        breadth(b)
        cash_grid.append(b)
        if k in rows:
            if b["c_ok"]:
                check(
                    b["c_start"] == valid[k]["s_16"] and b["c_end"] == valid[k]["s_1"],
                    "matched ES lag",
                )
            rows[k].update(b)
    summary = read(folder / "breadth.json")
    coverage(summary["grid"], cash_grid)
    cash = [r for r in rows.values() if r["cash"]]
    for label, start in (("evaluation", "2021"), ("recent", "2025")):
        coverage(summary["samples"][label], [r for r in cash if r["date"] >= start])
    for year in ("2020", *YEARS):
        coverage(summary["samples"][year], [r for r in cash if r["date"].startswith(year)])
    for k, p in match(folder, "paths", rows):
        check_path(rows[k], p, prices)
    return rows, {k: r for k, r in rows.items() if k[0] >= "2021"}


def project(x, fit):
    c = fit["common_coef"]
    common = c[0] + fsum(
        (abs(v) - m) * w for v, m, w in zip(x, fit["common_center"], c[1:], strict=True)
    )
    direction = fsum(v * w for v, w in zip(x, fit["direction_coef"], strict=True))
    return common, direction


def ridge(record, prior, year, terms, *, weighted=False):
    """A positive ridge penalty makes the normal equations sufficient for the unique fit."""
    usable = [
        r
        for r in prior
        if r["n_entry"] is not None
        and r["n_long_gross"] is not None
        and r["n_short_gross"] is not None
    ]
    dates = {r["date"] for r in usable}
    equal(
        record,
        "training history",
        n=len(usable),
        days=len(dates),
        first=min(dates),
        latest=max(dates),
        omitted=len(prior) - len(usable),
        year=int(year),
        penalty=1600,
    )
    check(record["terms"] == terms and max(dates) < year, "prior only terms")
    center = [fmean(abs(r[k]) for r in usable) for k in terms]
    equal(
        record,
        "training scale",
        common_center=center,
        rms=[fmean(r[k] ** 2 for r in usable) ** 0.5 for k in terms],
    )
    dc = [-1600 * x for x in record["common_coef"]]
    dd = [-1600 * x for x in record["direction_coef"]]
    if weighted:
        total = sum(r["pts"] ** 2 for r in usable)
        average = total / len(usable)
        cap = sum(r["pts"] == 20 for r in usable)
        equal(
            record,
            "training weights",
            mean_pts2=average,
            cap_n=cap,
            cap_share=cap / len(usable),
            cap_weight_share=400 * cap / total,
            effective_n=total**2 / sum(r["pts"] ** 4 for r in usable),
        )
    for r in usable:
        x = [r[k] for k in terms]
        c, d = project(x, record)
        a, b = r["n_long_gross"], r["n_short_gross"]
        scale = 10 * r["pts"]
        ec, ed = (a + b) / scale - c, (a - b) / scale - d
        if weighted:
            weight = r["pts"] ** 2 / average
            ec *= weight
            ed *= weight
        dc[0] += ec
        for j, v in enumerate(x):
            dc[j + 1] += (abs(v) - center[j]) * ec
            dd[j] += v * ed
    error = max(abs(v) for v in dc + dd)
    check(error < 1e-7, "ridge normal equations")
    return error


def models(folder, rows, evaluation):
    fits = read(folder / "fits.json")
    check(set(fits) == set(YEARS), "fit years")
    fields = {"date", "s", *(f"{m}_{k}" for m in MODELS for k in ("common", "direction", "side"))}
    for k, s in match(folder, "learn", evaluation):
        check(set(s) == fields, "forecast fields")
        evaluation[k].update(s)
    largest = 0
    for year, fit in fits.items():
        check(fit.keys() == MODELS.keys(), "models")
        prior = [r for r in rows.values() if r["date"] < year]
        earlier_cash = [r for r in prior if r["cash"]]
        for name, terms in MODELS.items():
            history = prior if name == "all" else earlier_cash
            largest = max(largest, ridge(fit[name], history, year, terms))
    for r in evaluation.values():
        fit = fits[r["date"][:4]]
        for name in MODELS:
            c, d, side = (r[f"{name}_{k}"] for k in ("common", "direction", "side"))
            if name != "all" and not r["cash"]:
                check(c is None and d is None and side == 0, "noncash score")
                continue
            use = "es" if name == "breadth" and not r["c_ok"] else name
            x = [r[k] for k in MODELS[use]]
            a, b = project(x, fit[use])
            scale = 5 * r["pts"]
            check(
                abs(a * scale - c) < 1e-10
                and abs(b * scale - d) < 1e-10
                and side == trade(a * scale, b * scale, 1),
                "forecast gate",
            )
    return largest
