"""Replay the published Model 9 decisions and accounts offline with Python 3.11+.

Checks integrity relative to the supplied manifest and development lock. Cannot
authenticate sources, reconstruct the private tape, refit models, establish that
every signal was exported or prove which barrier was first touched.
"""

import argparse
import csv
import gzip
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
from math import ceil, exp, fsum, isclose, isfinite, log
from pathlib import Path
from statistics import NormalDist, median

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
    session,
)
from .m6c_verify import CALENDAR
from .m7_verify import SIGNAL, validate_limits
from .m8_verify import paired

ROOT = Path(__file__).resolve().parents[1]
YEARS = range(2021, 2027)
TABLES = ("offers", "calibration", "ledger")
FITS = {f"fits/{year}.json" for year in YEARS}
FILES = FITS | {"summary.json", "freeze.json", *(f"{name}.csv.gz" for name in TABLES)}
SOURCES = {
    "docs/m9-plan.md",
    "quant/m9_events.py",
    "quant/m9_exit.py",
    "quant/m9_learn.py",
    "quant/m9_account.py",
    "tools/m9_events.py",
    "tools/m9_paths.py",
    "tools/m9_train.py",
    "tools/m9_study.py",
    "tools/m8_risk.py",
}
PRIMARY = "joint"
EXITS = ("base", "stop", "uncap", "runner", "scalp", "trail", "stall", "quick")
MODELS = ("simple", *EXITS)
SCREENS = (PRIMARY, "base", "simple", "rule")
POLICIES = (*SCREENS, "first", "switch", *("fix_" + k for k in EXITS))
PAIRED = ("normal", "both")
FAMILIES = ("rejection", "fail_reject", "break", "fail_break", "retest")
FADE = ("rejection", "fail_break")
FIELDS = ("p", "win", "loss", "ev", "gain", "score")
PREDICTIONS = [f"{k}_{name}" for name in MODELS for k in FIELDS]
MATCH = [*SIGNAL, "family", "side", "window"]
CONTACT = "d atr z_pts lo hi price mark quality level".split()
FIXED = [
    *MATCH,
    *CONTACT,
    *"struct_pts struct_capped anchor trigger_mark parent_plan parent_trigger parent_submitted sweep".split(),
]
MODEL = [*FIXED, *PREDICTIONS, "choice", PRIMARY, "rule"]
OFFERS = [*MODEL, *(name + "_limit" for name in SCREENS)]
CALIBRATION = [*MODEL, "year"]
PATH = (
    "entry_s entry exit_s exit stop target reason barrier_s gross low high intra_drawdown".split()
)
LEDGER = [
    *MATCH,
    *PATH,
    *"policy scenario method score threshold stop_pts target_pts max_minutes risk cost net balance".split(),
]
TEXT = set(
    "date plan family choice method policy scenario reason level quality parent_plan".split()
)
OPTIONAL = set(PATH) - {"reason", "exit_s"} | {"target_pts", "net"}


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
    check({f"fits/{p.name}" for p in (root / "fits").glob("*.json")} == FITS, "fit inventory")
    lock = read(root / "freeze.json")
    check(
        lock["primary"] == PRIMARY
        and file_hash(ROOT, "docs/m9-freeze.json") == hashes["freeze.json"]
        and lock["development"].keys() == set(TABLES),
        "development freeze",
    )
    frozen = lock["hashes"]
    check(SOURCES <= frozen.keys(), "frozen source coverage")
    for name, expected in frozen.items():
        if name.startswith(("quant/", "tools/", "docs/")):
            check(file_hash(ROOT, name) == expected, name)
    for year in (2021, 2022, 2023):
        key = f"fits/{year}.json"
        check(frozen["artifacts/model9/" + key] == hashes[key], f"frozen fit {year}")
    return lock["development"]


def rows(root, table, fields, frozen):
    """Hash development bytes including the header, independent of gzip metadata."""
    with gzip.open(root / f"{table}.csv.gz", "rb") as stream:
        header = stream.readline()
        digest = sha256(header)
        columns = next(csv.reader([header.decode()], strict=True))
        check(len(set(columns)) == len(columns) and set(fields) <= set(columns), f"{table} schema")
        numeric = set(fields) - TEXT
        for line in stream:
            values = next(csv.reader([line.decode()], strict=True))
            check(len(values) == len(columns), f"ragged {table}")
            r = dict(zip(columns, values))
            for k in numeric:
                if r[k] == "" and k in OPTIONAL:
                    r[k] = None
                elif k in ("struct_capped", "parent_submitted", "sweep") and r[k] in (
                    "True",
                    "False",
                ):
                    r[k] = int(r[k] == "True")
                else:
                    r[k] = float(r[k])
                    check(isfinite(r[k]), f"nonfinite {k} in {table}")
            year = r["year"] if table == "calibration" else int(r["date"][:4])
            if year <= 2023:
                digest.update(line)
            yield r
        check(digest.hexdigest() == frozen[table], f"frozen development {table}")


def close(a, b):
    return isclose(a, b, abs_tol=1e-12, rel_tol=0)


def fits(root):
    """Check annual training boundaries and the simultaneous setup adjustments."""
    previous, size = "2020-01-01", 0
    gains, history, simple = {}, {}, {}
    z = NormalDist().inv_cdf(1 - 0.05 / (len(FAMILIES) * (len(EXITS) - 1)))
    for year in YEARS:
        model = read(root / f"fits/{year}.json")
        cutoff = f"{year - 1}-10-01"
        n, latest = model["n"], model["latest"]
        check(
            model["year"] == year
            and model["cutoff"] == cutoff
            and latest in DAYS
            and previous < latest < cutoff
            and n > size
            and all(
                type(model[k]) is int and model[k] >= 0
                for k in ("n", "cancelled", "unresolved", "input_n")
            )
            and model["input_n"] == n + model["cancelled"] + model["unresolved"],
            f"annual fit {year}",
        )
        previous, size = latest, n
        history[year] = latest, model["input_n"]
        check(
            tuple(model["exits"]) == EXITS
            and model["models"].keys() == {"simple", *EXITS}
            and model["paired"].keys() == set(EXITS[1:])
            and close(model["z"], z),
            f"fit scope {year}",
        )
        validate_models(model)
        simple[year] = model["simple"], model["models"]["simple"]
        counts = {}
        for name, table in model["paired"].items():
            check(table.keys() == set(FAMILIES), f"paired families {year} {name}")
            for family, info in table.items():
                days, eff = info["days"], info["effective_days"]
                check(
                    type(days) is int
                    and type(info["n"]) is int
                    and 0 <= days <= info["n"] <= n
                    and 0 <= eff <= days + 1e-10
                    and counts.setdefault(family, (days, info["n"])) == (days, info["n"]),
                    f"paired sample {year} {name} {family}",
                )
                gain = 0
                if days >= 20:
                    check(eff > 0 and info["se"] >= 0, "paired uncertainty")
                    gain = eff / (eff + 60) * (info["mean"] - z * info["se"])
                check(close(info["gain"], gain), f"paired gain {year} {name} {family}")
                gains[year, name, family] = info["gain"]
        check(sum(n_family for _, n_family in counts.values()) == n, "paired sample size")
    return gains, history, simple


def validate_models(model):
    base = "intercept side sweep pre opening afternoon remaining distance volatility".split()
    base.extend(FAMILIES)
    full = (
        base
        + (
            "stop_ratio capped trend5 trend30 peer_gap flow activity strength visits recovery "
            "approach move recent efficiency close pressure hold adverse elapsed occupancy "
            "returns parent_age parent_move"
        ).split()
    )
    for key, terms in (("simple", base), ("full", full)):
        spec = model[key]
        size = len(terms) - 1
        if key == "full":
            terms += [f"{k}_{s}" for k in FAMILIES for s in ("trend30", "efficiency")]
        check(
            spec["terms"] == terms
            and len(spec["mean"]) == len(spec["scale"]) == size
            and min(spec["scale"]) > 0,
            f"fit features {key}",
        )
    for name, table in model["models"].items():
        check(table.keys() == {"p", "win", "loss"}, "payoff components")
        size = len(model["simple" if name == "simple" else "full"]["terms"])
        for k, spec in table.items():
            check(
                type(spec["n"]) is int
                and spec["n"] >= 0
                and len(spec["coef"]) == size
                and all(map(isfinite, spec["coef"]))
                and (spec["constant"] is None or spec["constant"] >= 0),
                f"fit coefficients {name} {k}",
            )
        check(
            table["win"]["n"] + table["loss"]["n"] == table["p"]["n"] == model["n"],
            "conditional sample size",
        )


def simple_values(r, spec, models):
    """All inputs to the simple baseline can be recovered from public fields."""
    t = r["trigger"]
    values = [
        r["side"],
        r["sweep"],
        t < 55800,
        55800 <= t < 59400,
        t >= 66600,
        min(90, (session(r["date"]) - t - 36) / 60),
        log(r["z_pts"]),
        log(r["atr"]),
        *(r["family"] == k for k in FAMILIES),
    ]
    x = [1]
    for v, mean, scale in zip(values, spec["mean"], spec["scale"], strict=True):
        x.append(min(4, max(-4, (v - mean) / scale)))
    for k, fit in models.items():
        y = fit["constant"]
        if y is None:
            eta = fsum(a * b for a, b in zip(x, fit["coef"], strict=True))
            y = 1 / (1 + exp(-min(35, max(-35, eta)))) if k == "p" else exp(min(20, max(-20, eta)))
        if k != "p":
            y *= 5 * r["z_pts"]
        check(isclose(r[k + "_simple"], y, abs_tol=1e-11, rel_tol=1e-12), f"simple fit {k}")


def forecast(r, year, gains):
    """Check every candidate method and tie, including offers below all limits."""
    base = r["ev_base"]
    for method in MODELS:
        p, win, loss, ev, gain, score = (r[f"{k}_{method}"] for k in FIELDS)
        check(
            0 <= p <= 1 and win >= 0 and loss >= 0 and close(ev, p * win - (1 - p) * loss),
            f"expected payoff {method}",
        )
        expected = ev
        if method in ("base", "simple"):
            check(gain == 0, f"gain {method}")
        else:
            bound = gains[year, method, r["family"]] * 5 * r["z_pts"]
            check(close(gain, bound), f"gain {method}")
            expected = base + min(gain, ev - base)
        check(close(score, expected), f"score {method}")
    winner = max(EXITS, key=lambda k: r["score_" + k])
    rule = "quick" if r["family"] in FADE else "runner"
    check(r["choice"] == winner and r[PRIMARY] == r["score_" + winner], "joint choice")
    check(r["rule"] == r["ev_" + rule], "rule forecast")


def tick(x):
    return x is not None and x > 0 and x % 0.25 == 0


def signal(r, contacts, marks):
    """Reconstruct the side, parent watch, contact and frozen distances at decision."""
    day, s, plan, t = (r[k] for k in SIGNAL)
    check(1200 <= s < t <= session(day) - 1845 and s % 60 >= 2, "observation window")
    check(s % 1 == t % 1 == 0 and r["window"] == (t >= 55800) + (t >= 66600), "clock")
    info = tuple(r[k] for k in CONTACT)
    contact, plans = contacts.setdefault(s, (info, {}))
    check(info == contact and plan not in plans and t not in plans.values(), "contact identity")
    # The legacy watch can remember an acceptance suppressed by the stale-quote guard.
    internal = (
        r["parent_plan"] == "break" and not r["parent_submitted"] and plan in ("reject", "retest")
    )
    prior_break = "break" in plans or internal
    family = {"sweep": "rejection", "reject": "fail_break" if prior_break else "rejection"}
    family = family.get(plan, plan)
    check(
        family in FAMILIES
        and plan != "rejection"
        and family == r["family"]
        and r["sweep"] == (plan == "sweep")
        and r["d"] in (-1, 1)
        and r["side"] == (-r["d"] if family in FADE else r["d"]),
        "family or direction",
    )
    parent = {"retest": "break", "fail_reject": "reject", "fail_break": "break"}.get(family)
    if parent:
        if internal:
            previous = r["parent_trigger"]
            check(
                "break" not in plans and 19 <= previous - s <= 240 and previous % 1 == 0,
                "internal break",
            )
        else:
            previous = plans.get(parent)
        check(
            previous is not None
            and r["parent_submitted"] == (not internal)
            and r["parent_plan"] == parent
            and r["parent_trigger"] == previous
            and (20 if family == "retest" else 19) <= t - previous <= 720,
            "parent clock",
        )
        if family == "fail_break":
            check((plan == "reject") == (t - s <= 240), "failed breakout identity")
    else:
        check(
            r["parent_plan"] == ""
            and r["parent_submitted"] == r["parent_trigger"] == 0
            and (2 if plan == "sweep" else 19) <= t - s <= 240,
            "primary watch",
        )
    plans[plan] = t
    for field in ("lo", "hi", "mark", "price", "trigger_mark", "anchor"):
        check(tick(r[field]), f"tick {field}")
    lo, hi, trigger = r["lo"], r["hi"], r["trigger_mark"]
    check(
        lo <= r["price"] <= hi
        and lo <= r["mark"] <= hi
        and r["quality"] in ("aligned", "unverified")
        and r["level"]
        and not r["level"].endswith("_wall"),
        "price contact",
    )
    for stamp, price in ((s, r["mark"]), (t, trigger)):
        check(marks.setdefault((day, stamp), price) == price, "inconsistent mark")
    side, atr, anchor = r["side"], r["atr"], r["anchor"]
    check(0 < atr <= 10 and r["z_pts"] == min(20, max(6, ceil(24 * atr) / 4)), "base width")
    extension = side * (trigger - (hi if side == 1 else lo))
    buffer = max(0.5, atr / 2)
    if plan == "sweep":
        check(extension > 0 and (anchor < lo if side == 1 else anchor > hi), "sweep")
    else:
        check(buffer <= extension <= max(1.5, 1.75 * atr), "reaction extension")
    check(anchor <= lo if side == 1 else anchor >= hi, "adverse extreme")
    raw = max(4, 2 * atr, abs(trigger - anchor) + buffer)
    check(
        r["struct_pts"] == min(20, ceil(4 * raw) / 4) and r["struct_capped"] == (raw > 20),
        "structural width",
    )


def candidates(root, frozen, marks, gains, history, simple):
    """Rebuild annual calibration and sort each screen independently before reading fills."""
    pool = {name: defaultdict(list) for name in (*SCREENS, "first")}
    overlap, peaks, limits = {}, {}, {}
    counts = Counter()
    for table, fields in (("calibration", CALIBRATION), ("offers", OFFERS)):
        previous, contacts = (), {}
        for r in rows(root, table, fields, frozen):
            day, s, plan, t = (r[k] for k in SIGNAL)
            order = day, t, s, plan
            check(order > previous, f"{table} order")
            if not previous or day != previous[0]:
                contacts.clear()
            previous = order
            year = int(r["year"]) if table == "calibration" else int(day[:4])
            check(year in YEARS, f"{table} year")
            key = day, s, plan
            if table == "calibration":
                check(
                    r["year"] == year and f"{year - 1}-10-01" <= day < str(year),
                    "calibration dates",
                )
                if day >= "2021":
                    overlap[key] = tuple(r[k] for k in FIXED)
            elif year < max(YEARS) and day[5:7] >= "10":
                check(overlap.pop(key, None) == tuple(r[k] for k in FIXED), "calibration identity")
            signal(r, contacts, marks)
            simple_values(r, *simple[year])
            forecast(r, year, gains)
            window = r["window"]
            counts[year] += day < f"{year}-10-01"
            if table == "offers":
                offer = {k: r[k] for k in (*MATCH, "z_pts", "struct_pts", "choice")}
                offer["outputs"] = tuple(r[p + k] for k in MODELS for p in ("ev_", "p_"))
                offer.update(first=0, first_limit=0)
                pool["first"][day].append(offer)
            for name in SCREENS:
                score = r["score_" + name if name in ("base", "simple") else name] - 3.72
                key = year, name, window, day
                peaks[key] = max(peaks.get(key, score), score)
                if table == "calibration":
                    continue
                threshold = r[name + "_limit"]
                check(
                    threshold >= 0
                    and limits.setdefault((name, window, day), threshold) == threshold,
                    "changing threshold",
                )
                if score > threshold:
                    offer[name] = score
                    offer[name + "_limit"] = threshold
                    pool[name][day].append(offer)
    check(not overlap, "missing evaluation signals")
    validate_limits(peaks, limits)
    for year in YEARS[:-1]:
        cutoff = f"{year}-10-01"
        latest = max(day for day in pool["first"] if day < cutoff)
        check(
            history[year + 1] == (latest, history[year][1] + counts[year]),
            f"training history {year + 1}",
        )
    for screen, grid in pool.items():
        for eligible in grid.values():
            eligible.sort(key=lambda o: (o["trigger"], -o[screen], o["s"], o["plan"]))
    return pool


def method_for(policy, offer):
    if policy in (PRIMARY, "switch"):
        return offer["choice"]
    if policy == "rule":
        return "quick" if offer["family"] in FADE else "runner"
    return policy[4:] if policy.startswith("fix_") else "base"


def attempt(r, delay, fee):
    """Check each fill, including a delayed close after a barrier or interruption."""
    entry, start, end, barrier = (r[k] for k in ("entry", "entry_s", "exit_s", "barrier_s"))
    side, method, reason = r["side"], r["method"], r["reason"]
    trigger, limit = r["trigger"], session(r["date"])
    width, target = r["stop_pts"], r["target_pts"]
    check(
        trigger < end <= limit and all(t is None or t % 1 == 0 for t in (start, barrier, end)),
        "execution clock",
    )
    prices = (r["exit"], r["low"], r["high"], r["intra_drawdown"])
    if reason == "cancel":
        check(
            entry is start is barrier is r["stop"] is r["target"] is None
            and all(v is None for v in prices)
            and r["gross"] == r["net"] == r["cost"] == 0,
            "cancelled order",
        )
        return
    check(
        tick(entry)
        and start is not None
        and trigger + delay <= start < trigger + delay + 10
        and start < end,
        "entry delay",
    )
    check(
        r["stop"] == entry - side * width
        and r["target"] == (None if target is None else entry + side * target),
        "initial brackets",
    )
    due = min(start + 60 * r["max_minutes"], limit - 30)
    if barrier is not None:
        check(start < barrier < min(end, due), "barrier clock")
    if reason == "unresolved":
        check(
            end == limit
            and all(v is None for v in prices)
            and r["gross"] is r["net"] is None
            and r["cost"] == 0,
            "unresolved order",
        )
        return
    check(tick(r["exit"]) and end < limit, "closed trade")
    gross = side * (r["exit"] - entry) * 500
    check(
        r["gross"] == gross / 100 and r["cost"] == fee / 100 and r["net"] == (gross - fee) / 100,
        "trade cash",
    )
    low, high, draw = prices[1:]
    check(
        all(x is not None and x % 1.25 == 0 for x in (low, high, draw))
        and low <= 0 <= high
        and low <= r["gross"] <= high
        and max(-low, high - r["gross"]) <= draw <= high - low,
        "marked path",
    )
    if reason == "gap":
        return
    if barrier is not None and barrier + delay // 2 <= due:
        due = barrier + delay // 2
        check(
            (reason == "stop" and low <= -5 * width)
            or (reason == "target" and target is not None and high >= 5 * target)
            or (reason == method == "trail" and high >= 5 * width)
            or (
                reason == method == "stall"
                and start + 600 <= barrier < start + 610
                and low <= -5 * width / 4
            ),
            "barrier priority or method",
        )
    else:
        check(reason == "time", "time exit")
    check(due <= end < due + 10, "exit delay")


def replay(days, pool, orders, policy, scenario, shared):
    """Consume exactly one outcome for each feasible dispatch, in trigger order."""
    marks, entries, paths = shared
    pending = iter(orders)
    delay = 12 if scenario in ("delay", "both") else 6
    fee = 622 if scenario in ("fees", "both") else 372
    screen = PRIMARY if policy.startswith("fix_") else "base" if policy == "switch" else policy
    cash = START
    for day in days:
        used = set()
        ready = daily = 0
        for offer in pool[screen][day]:
            if cash < 2_000_000 or len(used) == 3:
                break
            if offer["window"] in used or offer["s"] < ready:
                continue
            method = method_for(policy, offer)
            base = offer["z_pts"]
            width = base if method in ("base", "uncap") else offer["struct_pts"]
            risk = 500 * width + fee
            if risk > min(12_000, 30_000 + daily):
                continue
            target = base if method in ("base", "stop") else None
            if method in ("quick", "scalp"):
                target = ceil(2 * base) / 4
            minutes = 10 if method == "quick" else 90
            r = next(pending, None)
            label = f"{day} {policy} {scenario}"
            check(r is not None, f"missing order {label}")
            check(
                all(r[k] == offer[k] for k in MATCH)
                and r["score"] == offer[screen]
                and r["threshold"] == offer[screen + "_limit"],
                f"selected offer {label}",
            )
            check(
                r["method"] == method
                and r["max_minutes"] == minutes
                and r["target_pts"] == target
                and r["stop_pts"] == width
                and r["risk"] == risk / 100,
                f"exit instruction {label}",
            )
            offset = 2 * MODELS.index("simple" if policy == "simple" else method)
            r["expected"], r["p"] = offer["outputs"][offset : offset + 2]
            attempt(r, delay, fee)
            key = day, r["trigger"], delay
            entry = r["entry_s"], r["entry"]
            check(entries.setdefault(key, entry) == entry, f"entry correspondence {label}")
            for k in ("entry", "exit"):
                if r[k] is not None:
                    stamp = day, r[k + "_s"]
                    check(marks.setdefault(stamp, r[k]) == r[k], "execution price")
            extra = method if method in ("stall", "trail") else None
            key = *key, r["side"], width, target, minutes, extra
            path = tuple(r[k] for k in PATH)
            check(paths.setdefault(key, path) == path, f"inconsistent path {label}")
            amount = round(100 * (r["net"] or 0))
            daily += amount
            cash += amount
            check(r["balance"] == cash / 100, f"balance {label}")
            if r["reason"] in ("gap", "cancel", "unresolved"):
                break
            used.add(offer["window"])
            ready = r["exit_s"] + 300
    check(next(pending, None) is None, f"extra order {policy} {scenario}")


def breakdown(rows, published, label):
    n = len(rows)
    expected = dict(
        n=n,
        net=sum(round(100 * r["net"]) for r in rows) / 100,
        predicted=round(fsum(r["expected"] - r["cost"] for r in rows), 2),
        gross_hit=sum(r["gross"] > 0 for r in rows) / n if n else None,
        p=fsum(r["p"] for r in rows) / n if n else None,
        stops=sum(r["reason"] == "stop" for r in rows),
        targets=sum(r["reason"] == "target" for r in rows),
        hit=sum(r["net"] > 0 for r in rows) / n if n else None,
    )
    check(all(same(published[k], v) for k, v in expected.items()), f"breakdown {label}")


def account(days, orders, stats, label):
    """Compute cash and marked risk separately, charging both fees upon entry."""
    pnl, counts = Counter(), Counter()
    marked_low = {}
    cash = high = marked_high = START
    gross = costs = risk = draw = marked_draw = 0
    done = [r for r in orders if r["reason"] not in ("cancel", "unresolved")]
    for r in done:
        day = r["date"]
        fee = round(100 * r["cost"])
        low, top = round(100 * r["low"]) - fee, round(100 * r["high"]) - fee
        marked_draw = max(marked_draw, marked_high - (cash + low), round(100 * r["intra_drawdown"]))
        marked_high = max(marked_high, cash + top)
        marked_low[day] = min(marked_low.get(day, 0), pnl[day] + low)
        cents = round(100 * r["net"])
        gross += round(100 * r["gross"])
        costs += fee
        risk += round(100 * r["risk"])
        pnl[day] += cents
        counts[day] += 1
        cash += cents
        high = max(high, cash)
        draw = max(draw, high - cash)
    n = len(done)
    net = gross - costs
    worst = min(days, key=pnl.__getitem__)
    trade = min(done, key=lambda r: r["net"], default=None)
    best = sorted(days, key=pnl.__getitem__, reverse=True)[:2]
    check(stats["best_two"] == {d: pnl[d] / 100 for d in best}, f"best dates {label}")
    check(
        stats["worst_day_date"] == worst
        and stats["worst_trade_date"] == (trade and trade["date"])
        and stats["unresolved_dates"] == [r["date"] for r in orders if r["reason"] == "unresolved"],
        f"risk dates {label}",
    )
    compare(
        stats,
        days,
        pnl,
        label,
        sessions=len(days),
        attempts=len(orders),
        n=n,
        longs=sum(r["side"] == 1 for r in done),
        active=len(counts),
        coverage=len(counts) / len(days),
        frequency=n / len(days),
        gaps=sum(r["reason"] == "gap" for r in orders),
        unresolved=sum(r["reason"] == "unresolved" for r in orders),
        gross=gross / 100,
        cost=costs / 100,
        ending=cash / 100,
        drawdown=draw / 100,
        per_fill=net / (100 * n) if n else None,
        hit=sum(r["net"] > 0 for r in done) / n if n else None,
        hold=median(r["exit_s"] - r["entry_s"] for r in done) if n else None,
        worst_day=pnl[worst] / 100,
        worst_trade=trade and trade["net"],
        net_without_best_day=(net - pnl[best[0]]) / 100,
        net_without_best_two=(net - sum(pnl[d] for d in best)) / 100,
        net_without_m7_dates=(net - pnl["2025-10-10"] - pnl["2026-11-05"]) / 100,
        risk_overruns=sum(r["net"] < -r["risk"] for r in done),
        cap_breaches=sum(r["net"] < -120 for r in done),
        session_breaches=sum(v < -30_000 for v in pnl.values()),
        planned_risk=risk / 100,
        net_per_risk=net / risk if risk else None,
        net_over_drawdown=net / draw if draw else None,
        marked_drawdown=marked_draw / 100,
        marked_session_breaches=sum(v < -30_000 for v in marked_low.values()),
        worst_marked_day=min(marked_low.values()) / 100 if n else None,
    )
    for key, field in (("methods", "method"), ("reasons", "reason"), ("plans", "plan")):
        check(stats[key] == Counter(r[field] for r in done), f"{key} {label}")
    windows = Counter(r["window"] for r in done)
    check(stats["windows"] == [windows[i] for i in range(3)], f"windows {label}")
    breakdown(done, stats["all"], label)
    for key, field in (("groups", "family"), ("by_window", "window")):
        groups = defaultdict(list)
        for r in done:
            groups[str(int(r[field])) if field == "window" else r[field]].append(r)
        check(stats[key].keys() == groups.keys(), f"{key} {label}")
        for name, rows in groups.items():
            breakdown(rows, stats[key][name], f"{label} {name}")
    annual = {}
    check(
        stats["counts"] == [sum(counts[d] == i for d in days) for i in range(4)], f"counts {label}"
    )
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
    check(stats["annual"] == annual, f"annual results {label}")
    return pnl


def gates(report, bounds):
    tables = {k: v[PRIMARY] for k, v in report["periods"].items()}
    final = tables["final"]
    normal = final["normal"]
    expected = dict(
        cadence=all(
            1 <= year["frequency"] <= 3 and year["coverage"] >= 0.8
            for t in tables.values()
            for year in t["normal"]["annual"].values()
        ),
        resolved=all(s["unresolved"] == 0 for t in tables.values() for s in t.values()),
        years=all(y["net"] > 0 for y in normal["annual"].values()),
        stress=all(s["net"] > 0 for s in final.values()),
        drawdown=normal["drawdown"] < 3000,
        concentration=normal["net_without_best_two"] > 0,
        net_bound=bounds[PRIMARY] > 0,
        base_bound=bounds["base"] > 0,
        first_bound=bounds["first"] > 0,
    )
    for period in ("development", "validation"):
        expected[period] = all(tables[period][s]["net"] > 0 for s in PAIRED)
    check(
        report["gates"].keys() == expected.keys()
        and all(report["gates"][k] is v for k, v in expected.items()),
        "primary gates",
    )


def fixed(summary, tables, pnl, days):
    """Reconcile rerouted returns to the reported fixed-entry and availability effects.

    A dropped entry's counterfactual fill is private. Only the totals, their signs,
    and the published cash identities are observable for these comparisons.
    """
    check(summary.keys() == set(PAIRED), "fixed scenarios")
    for scenario, comparisons in summary.items():
        check(comparisons.keys() == {"switch", *("fix_" + k for k in EXITS)}, "fixed coverage")
        for name, info in comparisons.items():
            reference = "base" if name == "switch" else PRIMARY
            original = tables[reference][scenario]
            other = tables[name][scenario]
            paired(days, pnl[name, scenario], pnl[reference, scenario], info, name)
            check(
                info["compared"] == original["n"] and 0 <= info["unresolved"] <= info["compared"],
                f"matched sample {name}",
            )
            if info["unresolved"] or original["unresolved"] or other["unresolved"]:
                check(
                    info["fixed_net"]
                    is info["fixed_change"]
                    is info["availability_change"]
                    is None,
                    f"unresolved comparison {name}",
                )
                continue
            families = info["families"]
            check(families.keys() == original["groups"].keys(), "fixed family coverage")
            for family, group in families.items():
                before = original["groups"][family]
                check(
                    group["n"] == before["n"]
                    and group["old_net"] == before["net"]
                    and same(group["new_net"] - group["old_net"], group["change"]),
                    f"fixed family {family}",
                )
            check(
                same(sum(f["new_net"] for f in families.values()), info["fixed_net"])
                and same(info["fixed_net"] - original["net"], info["fixed_change"])
                and same(info["fixed_net"] + info["availability_change"], other["net"])
                and same(info["improved"] + info["worsened"], info["fixed_change"])
                and info["improved"] >= 0 >= info["worsened"]
                and min(info["rescued"], info["forfeited"]) >= 0
                and info["rescued"] + info["forfeited"] <= info["compared"],
                f"fixed decomposition {name}",
            )


def verify(folder):
    root = Path(folder)
    frozen = manifest(root)
    report = read(root / "summary.json")
    check(report["primary"] == PRIMARY and report["days"] == CALENDAR, "calendar or primary")
    for section in ("periods", "paired", "fixed", "calibration"):
        check(report[section].keys() == PERIODS.keys(), f"{section} periods")
    shared = {}, {}, {}
    pool = candidates(root, frozen, shared[0], *fits(root))
    calendar, expected, results = {}, {}, defaultdict(dict)
    for period, (start, end) in PERIODS.items():
        days = calendar[period] = [d for d in CALENDAR if start <= d[:4] <= end]
        tables = report["periods"][period]
        check(tables.keys() == set(POLICIES) == report["paired"][period].keys(), "policy scope")
        for name, scenarios in tables.items():
            check(scenarios.keys() == set(SCENARIOS if name == PRIMARY else PAIRED), "scenarios")
            check(report["paired"][period][name].keys() == set(PAIRED), "paired scenarios")
            for scenario, stats in scenarios.items():
                expected[period, name, scenario] = stats
        choices, annual = Counter(), defaultdict(lambda: defaultdict(Counter))
        for day in days:
            for offer in pool["first"][day]:
                choices[offer["choice"]] += 1
                annual[day[:4]][offer["family"]][offer["choice"]] += 1
        info = report["calibration"][period]
        check(info["choice"] == choices and info["annual"] == annual, f"choice counts {period}")

    def key(r):
        period = next((p for p, (a, b) in PERIODS.items() if a <= r["date"][:4] <= b), None)
        return period, r["policy"], r["scenario"]

    def consume(group, orders):
        check(group in expected, f"unexpected or repeated ledger group {group}")
        period, name, scenario = group
        days = calendar[period]
        replay(days, pool, orders, name, scenario, shared)
        results[period][name, scenario] = account(
            days, orders, expected.pop(group), " ".join(group)
        )

    for group, records in groupby(rows(root, "ledger", LEDGER, frozen), key):
        consume(group, list(records))
    # A missing group is valid only if no order could have been dispatched.
    for group in list(expected):
        consume(group, [])
    bounds = {}
    for period, days in calendar.items():
        pnl = results[period]
        fixed(report["fixed"][period], report["periods"][period], pnl, days)
        for name, data in report["paired"][period].items():
            for scenario, comparison in data.items():
                ci = paired(days, pnl[PRIMARY, scenario], pnl[name, scenario], comparison, name)
                if period == "final" and scenario == "normal":
                    bounds[name] = ci[0]
    bounds[PRIMARY] = interval(calendar["final"], results["final"][PRIMARY, "normal"])[0]
    gates(report, bounds)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model9"))
    try:
        result = verify(cli.parse_args().folder)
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
    count = sum(sum(info["choice"].values()) for info in result["calibration"].values())
    print(
        f"Verified frozen files, annual fits, scores, choices and rolling limits on {count:,} offers."
    )
    print("Replayed 90 accounts, marked drawdowns, monthly intervals and primary gates.")
    print(
        "Private prices, omitted signals, fitted parameters and dropped-entry paths cannot be verified."
    )
