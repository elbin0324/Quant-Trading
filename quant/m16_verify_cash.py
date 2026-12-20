"""Independent one-contract admission, cash and calendar verification for V16 and V17."""

import csv
import gzip
from collections import Counter, defaultdict
from statistics import median

from .m6_verify import check, interval, read
from .m6c_verify import CALENDAR
from .m15_verify_archive import equal
from .m16_verify_inputs import CASES, FEATURES

LEGACY = {"v15": "early", "v15_veto": "early", "v15_bridge": "bridge", "v15_wide": "wide"}
POLICIES = {**LEGACY, **{path + "_" + k: path for k in FEATURES for path in ("early", "wide")}}
PAIRS = (
    "early_full_vs_early_geometry early_full_vs_v15 early_structure_vs_early_geometry "
    "early_full_vs_early_structure wide_full_vs_wide_geometry wide_full_vs_wide_structure "
    "wide_full_vs_early_full wide_full_vs_v15_wide v15_veto_vs_v15 v15_bridge_vs_v15 "
    "v15_wide_vs_v15_bridge v15_wide_vs_v15"
).split()
YEARS = sorted({d[:4] for d in CALENDAR})


def vetoed(row):
    return row["full_reject"] > row["geometry_reject"] + 1e-12


def offers(rows, policy):
    for r in rows.values():
        if policy in LEGACY:
            if policy == "v15_veto" and vetoed(r):
                continue
            side, forecast = r["v15_side"], abs(r["v15_gross"])
        else:
            side = r[policy + "_side"]
            forecast = r[policy + "_common"] + abs(r[policy + "_direction"])
        if side:
            reserve = round(500 * (r["b"] + side * (r["visit"] - r["level"])))
            yield r, side, forecast, reserve


def resolution(r, side, p, policy):
    path = POLICIES[policy]
    if path == "early":
        return r[p + "_split_s"], r[p + "_split"], r[p + "_split_reason"], r["trigger"]
    name = "follow" if r["d"] == side else "fade"
    return tuple(r[f"{path}_{p}_{name}_{k}"] for k in ("exit_s", "exit", "reason", "trigger"))


def priority(proposal):
    r, _, forecast, _ = proposal
    return (r["date"], r["s"], -forecast, r.get("d"))


def route(pending, policy, case, resolve):
    """Generate the approval ledger using only the prior position at each decision."""
    cash = 3_000_000
    day = None
    p, delay, fee = CASES[case]
    for r, side, forecast, reserve in sorted(pending, key=priority):
        t = r["s"]
        if day != r["date"]:
            day, free, halt, pnl = r["date"], 0, False, 0
        risk = reserve + fee
        qualified = forecast > 3.72 + 1e-12
        check(side in (-1, 1) and (qualified or policy == "pace") and reserve > 0, "admission")
        event = dict(
            policy=policy,
            scenario=case,
            date=day,
            s=t,
            side=side,
            forecast=forecast,
            risk=risk / 100,
            status="sent",
            reason=None,
            entry_s=None,
            entry=None,
            exit_s=None,
            exit=None,
            gross=None,
            cost=None,
            net=None,
            balance=None,
        )
        if "d" in r:
            event.update(path=POLICIES[policy], d=r["d"], cross_in_transit=None)
        else:
            event.update(cash=r["cash"], pts=r["pts"])
        if free > t:
            event["status"] = "occupied"
        elif halt:
            event["status"] = "halt"
        elif cash - risk < 2_000_000:
            event["status"] = "floor"
        elif risk > 12_000 or pnl - risk < -30_000:
            event["status"] = "loss_budget"
        else:
            free, exit_mark, reason, hit = resolve(r, side, p, policy)
            halt = reason in ("gap", "unresolved")
            event.update(exit_s=free, reason=reason)
            if reason != "cancel":
                when, entry = r[p + "_entry_s"], r[p + "_entry"]
                check(t + delay <= when <= free, "execution sequence")
                event.update(entry_s=when, entry=entry)
                if "d" in r:
                    event["cross_in_transit"] = str(hit is not None and hit <= when)
                if reason != "unresolved":
                    gross = round(side * (exit_mark - entry) * 500)
                    cash += gross - fee
                    pnl += gross - fee
                    event.update(
                        exit=exit_mark, gross=gross / 100, cost=fee / 100, net=(gross - fee) / 100
                    )
            event["balance"] = cash / 100
        yield event


def orders(folder, filename="portfolio.csv.gz"):
    found = defaultdict(list)
    with gzip.open(folder / filename, "rt", newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream, strict=True)
        check(len(reader.fieldnames) == len(set(reader.fieldnames)), "portfolio header")
        for r in reader:
            check(None not in r and None not in r.values(), "portfolio width")
            for k, v in r.items():
                if not v:
                    r[k] = None
                elif k not in (
                    "date",
                    "reason",
                    "status",
                    "path",
                    "cross_in_transit",
                    "added",
                    "policy",
                    "scenario",
                ):
                    r[k] = float(v)
            found[r["policy"], r["scenario"]].append(r)
    return found


def pace(days, filled):
    counts = Counter(r["date"] for r in filled)
    n = [counts[d] for d in days]
    good = [1 <= x <= 3 for x in n]
    width = min(len(days), 60)
    rolling = [sum(good[i : i + width]) for i in range(len(days) - width + 1)]
    hist = Counter(min(i, 4) for i in n)
    result = dict(
        hist=[hist[k] for k in range(5)],
        in_band=sum(good),
        share=sum(good) / len(n),
        median=median(n),
        maximum=max(n),
        rolling_min=min(rolling),
        rolling_max=max(rolling),
    )
    result["pass"] = len(days) <= len(filled) <= 3 * len(days) and sum(good) > len(n) / 2
    return result


def daily(orders):
    pnl = Counter()
    for r in orders:
        if r["net"] is not None:
            pnl[r["date"]] += round(r["net"] * 100)
    return pnl


def summarize(report, log, days, v16):
    scope = set(days)
    rows = [r for r in log if r["date"] in scope]
    filled = [r for r in rows if r["net"] is not None]
    pnl = daily(filled)
    net = peak = dd = 0
    reasons = Counter(r["reason"] for r in rows)
    path = defaultdict(list)
    for r in filled:
        net += round(r["net"] * 100)
        peak = max(peak, net)
        dd = max(dd, peak - net)
        path[r["reason"]].append(round(r["net"] * 100))
    values = sorted(pnl[d] for d in days)
    n = len(filled)
    s = len(days)
    fields = dict(
        approval_count=len(rows),
        routing=dict(Counter(r["status"] for r in rows)),
        n=n,
        attempts=len(rows) - reasons[None],
        sessions=s,
        active=len(pnl),
        unresolved=reasons["unresolved"],
        gaps=reasons["gap"],
        gross=sum(r["gross"] for r in filled),
        cost=sum(r["cost"] for r in filled),
        net=net / 100,
        drawdown=dd / 100,
        per_day=net / 100 / s,
        ci=interval(days, pnl),
        hit=sum(r["net"] > 0 for r in filled) / n if n else None,
        hold=median(r["exit_s"] - r["entry_s"] for r in filled) if n else None,
        frequency=n / s,
        worst_day=values[0] / 100,
        per_fill=net / 100 / n if n else None,
        net_without_best_day=(net - values[-1]) / 100,
        ex_two=sum(values[:-2]) / 100,
        activity=pace(days, filled),
        beyond_reserve=sum(r["net"] < -r["risk"] for r in filled),
        longs=sum(r["side"] == 1 for r in filled),
        losses=sum(r["net"] < 0 for r in filled),
        worst=min((r["net"] for r in filled), default=None),
        planned=round(sum(r["forecast"] - r["cost"] for r in filled), 2),
        exits={k: dict(n=len(v), net=sum(v) / 100) for k, v in path.items()},
    )
    if v16:
        fields.update(
            following=sum(r["side"] == r["d"] for r in filled),
            in_transit=sum(r["cross_in_transit"] == "True" for r in rows),
        )
    else:
        fields.update(
            cash_n=sum(r["cash"] for r in filled),
            cash_net=sum(r["net"] for r in filled if r["cash"]),
            at_floor=sum(r["pts"] == 4 for r in filled),
            at_cap=sum(r["pts"] == 20 for r in filled),
        )
    if days == CALENDAR:
        fields["ending"] = 30_000 + net / 100
    equal(report, "account", **fields)


def compare(report, left, right, days):
    a, b = daily(left), daily(right)
    delta = {d: a[d] - b[d] for d in days}
    total = sum(delta.values())
    drop = [
        (total - sum(v for k, v in delta.items() if k.startswith(y))) / 100
        for y in sorted({d[:4] for d in days})
    ]
    valid = set(days)
    unresolved = [
        sum(r["reason"] == "unresolved" and r["date"] in valid for r in log)
        for log in (left, right)
    ]
    equal(
        report,
        "paired accounts",
        net=total / 100,
        per_day=total / 100 / len(days),
        ci=interval(days, delta),
        changed_pnl_dates=sum(v != 0 for v in delta.values()),
        unresolved=unresolved,
        without_a_year=[min(drop), max(drop)] if len(drop) > 1 else None,
    )


def verify_decision(checks, accounts):
    financial = {}
    for case in CASES:
        q = accounts[case]
        flags = dict(
            net=q["net"] > 0,
            concentration=q["ex_two"] > 0,
            years=sum(v["net"] > 0 for v in q["annual"].values()) >= 4,
            complete=q["unresolved"] == 0,
            uncertainty=q["ci"][0] > 0,
        )
        flags["pass"] = all(flags.values())
        financial[case] = flags
    normal = accounts["normal"]
    active = normal["activity"]["pass"] and normal["recent"]["activity"]["pass"]
    passed = active and all(v["pass"] for v in financial.values())
    check(checks == {"activity": active, "economics": financial, "pass": passed}, "account verdict")


def accounts(folder, rows, policies=POLICIES, pairs=PAIRS, propose=offers, resolve=resolution):
    v16 = propose is offers
    report = read(folder / "accounts.json")
    check(
        report["days"] == CALENDAR
        and set(report["accounts"]) == set(policies) == set(report["checks"]),
        "accounts",
    )
    periods = {"all": CALENDAR, "recent": [d for d in CALENDAR if d >= "2025"]}
    if v16:
        periods["no_volume"] = [d for d in CALENDAR if d >= "2026-08"]
    exported = orders(folder)
    books = {}
    for policy in policies:
        pending = list(propose(rows, policy))
        for case in CASES:
            log = list(route(pending, policy, case, resolve))
            books[policy, case] = log
            published = exported.pop((policy, case), [])
            check(len(published) == len(log), "approval count")
            for index, (found, event) in enumerate(zip(published, log, strict=True)):
                check(found.keys() == event.keys(), "order fields")
                equal(found, f"{policy} {case} approval {index}", **event)
            summary = report["accounts"][policy][case]
            check(set(summary["annual"]) == set(YEARS), "account years")
            for name, days in periods.items():
                summarize(summary if name == "all" else summary[name], log, days, v16)
            for y in YEARS:
                summarize(summary["annual"][y], log, [d for d in CALENDAR if d.startswith(y)], v16)
        verify_decision(report["checks"][policy], report["accounts"][policy])
    check(not exported and set(pairs) == set(report["differences"]), "policy comparisons")
    for name in pairs:
        a, b = name.split("_vs_")
        for case in CASES:
            for label, days in periods.items():
                compare(
                    report["differences"][name][case][label], books[a, case], books[b, case], days
                )
    return books
