"""Verify the frozen 6B comparison from the distributed scores and order ledgers."""

import csv
import gzip
from collections import Counter
from math import isfinite
from pathlib import Path

from quant.m6_verify import (
    EV,
    NUMBERS,
    OPTIONAL,
    PERIODS,
    PLANS,
    SCENARIOS,
    account,
    check,
    read,
    same,
)


def records(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def review(root, period):
    days = read(root / f"{period}.json")["days"]
    calendar = set(days)
    report = read(root / "joint.json")[period]
    diag = read(root / "joint-sensitivity.json")[period]
    offers, positive = Counter(), {}
    best = {"joint": -float("inf"), "prior": -float("inf")}
    seen = set()
    for r in records(root / f"joint-scores-{period}.csv.gz"):
        day, origin, plan, signal = r["date"], int(r["s"]), r["plan"], int(r["trigger"])
        key = (day, origin, plan)
        check(day in calendar and plan in PLANS and origin <= signal, "scope")
        check(key not in seen, "duplicate trigger")
        seen.add(key)
        score, prior, net = (float(r[k]) for k in ("score", "prior", "net"))
        check(all(map(isfinite, (score, prior, net))), "invalid dollars")
        # This release's two original policies both stayed in cash.
        check(score <= 0 and prior <= 0, "unexpected positive decision")
        best["joint"] = max(best["joint"], score)
        best["prior"] = max(best["prior"], prior)
        offers[plan] += 1
        expanded = prior + 2 * (score - prior)
        if expanded > 0:
            positive[key] = (signal, expanded, net)
    check(len(seen) == report["offers"] and len(positive) == diag["positive"], "signal totals")
    check(sum(1 for k in seen if k[2] == "touch") == report["contacts"], "contact count")
    check(not any(records(root / f"joint-{period}.csv.gz")), "unexpected original submission")
    for policy, peak in best.items():
        saved = report["policies"][policy]
        check(same(saved["peak"], peak) and saved["positive"] == 0, "best score")
        for p, n in offers.items():
            check(saved["plans"][p] == dict(offers=n, positive=0), "plan counts")
        for scenario in SCENARIOS:
            account([], saved["scenarios"][scenario], days, policy)
    groups = {k: [] for k in SCENARIOS}
    for r in records(root / f"unshrunk-{period}.csv.gz"):
        check(r["policy"] == "unshrunk" and r["scenario"] in groups, "diagnostic policy")
        for name in NUMBERS + OPTIONAL:
            r[name] = float(r[name]) if r.get(name) else None
        key = (r["date"], r["s"], r["plan"])
        check(key in positive, "order absent from qualifying offers")
        when, value, net = positive[key]
        check(r["trigger_s"] == when and same(r["score"], value), "trigger or score")
        if r["scenario"] == "normal":
            check(same(net, r["net"]), "realized net")
        # Reuse the path and accounting invariants for the selected fixed plan.
        r.update(policy=r["plan"], score=None)
        r.update(dict.fromkeys(EV))
        groups[r["scenario"]].append(r)
    for name, rows in groups.items():
        account(rows, diag["scenarios"][name], days, name)
    print(
        f"{period} matches, {len(seen):,} signals and {sum(map(len, groups.values())):,} diagnostic orders"
    )


if __name__ == "__main__":
    for period in PERIODS:
        review(Path("artifacts/model6"), period)
