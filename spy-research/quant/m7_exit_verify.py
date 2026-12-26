"""Offline audit of Model 7 exploratory exits, using Python 3.11+.

Replay all accounts against published signal scores and thresholds. This does
not reproduce private fitting, threshold calibration, first barrier hits, fill
availability or signals absent from both offer files.
"""

import argparse
import csv
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path

from . import m7_verify as core
from .m6_verify import PERIODS, check, file_hash, interval, read, same, session

BASE = "original_refit"
MODES = ("fast", "runner", "adaptive")
POLICIES = (
    BASE,
    *(m + "_" + k for m in MODES for k in ("reuse", "refit")),
)
FORECASTS = [*core.SIGNAL, *MODES, *(m + "_limit" for m in MODES)]
FIELDS = [k for k in core.LEDGER if k not in core.NAMES] + ["trigger_s", "max_minutes"]
SCENARIOS = ("normal", "both")


def identity(r):
    return tuple(r[k] for k in core.SIGNAL)


def model(policy):
    return "linear" if policy == BASE or policy.endswith("_reuse") else policy.split("_")[0]


def mode(policy, plan):
    name = policy.split("_")[0]
    if name == "adaptive":
        return "runner" if plan in ("break", "retest") else "fast"
    return name


def width(name, pts):
    return ceil(2 * pts) / 4 if name == "fast" else pts


def instruction(r, offer):
    core.signal(r)
    name = mode(r["policy"], r["plan"])
    pts, side, t = r["pts"], r["side"], r["trigger"]
    delay, fee = (6, 372) if r["scenario"] == "normal" else (12, 622)
    minutes = 10 if name == "fast" else 90
    check(r["trigger_s"] == t and r["max_minutes"] == minutes, "exit clock")
    check(r["score"] > r["threshold"] >= 0 and side in (-1, 1), "trade decision")
    check(r["d"] in (-1, 1) and r["quality"] in ("aligned", "unverified") and r["level"], "contact")
    check(r["lo"] <= r["mark"] <= r["hi"] and r["lo"] <= r["price"] <= r["hi"], "zone")
    check(
        0 < r["atr"] <= 10 and offer["pts"] == min(20, max(6, ceil(24 * r["atr"]) / 4)),
        "contact width",
    )
    check(pts == width(name, offer["pts"]) and r["risk"] == (pts * 500 + fee) / 100, "risk")
    for k in ("entry", "exit", "trigger_mark", "price", "mark", "lo", "hi"):
        check(r[k] is None or r[k] > 0 and r[k] % 0.25 == 0, "price")
    start, end, hit = r["entry_s"], r["exit_s"], r["barrier_s"]
    entry, reason, limit = r["entry"], r["reason"], session(r["date"])
    check(all(x is None or x % 1 == 0 for x in (start, end, hit)) and t < end <= limit, "timing")
    if reason == "cancel":
        check(start is entry is hit is r["stop"] is r["target"] is r["exit"] is None, "cancel")
        check(r["cost"] == r["gross"] == r["net"] == 0, "cancel economics")
        return
    check(start is not None and t + delay <= start < t + delay + 10 and start < end, "entry")
    check(entry is not None and r["stop"] == entry - side * pts, "stop")
    target = None if name == "runner" else entry + side * pts
    check(r["target"] == target and (target is not None or reason != "target"), "profit target")
    deadline = min(start + minutes * 60, limit - 30)
    check(hit is None or start < hit < min(end, deadline), "barrier time")
    if reason == "unresolved":
        check(
            end == limit and r["exit"] is r["gross"] is r["net"] is None and r["cost"] == 0,
            "unresolved",
        )
        return
    check(end < limit and r["exit"] is not None, "closed trade")
    if reason != "gap":
        if hit is not None and hit + delay // 2 <= deadline:
            check(reason in ("stop", "target"), "barrier")
            deadline = hit + delay // 2
        else:
            check(reason == "time", "timeout")
        check(deadline <= end < deadline + 10, "exit delay")
    gross = side * (r["exit"] - entry) * 500
    check(
        r["gross"] == gross / 100 and r["cost"] == fee / 100 and r["net"] == (gross - fee) / 100,
        "cash",
    )


def ledgers(root, offers):
    reference = {
        (identity(r), r["scenario"]): r
        for r in core.rows(root / "ledger.csv.gz", core.LEDGER)
        if r["policy"] == "linear" and r["scenario"] in SCENARIOS
    }
    groups = defaultdict(list)
    contacts, entries, outcomes = {}, {}, {}
    for r in core.rows(root / "exit-ledger.csv.gz", FIELDS):
        key = identity(r)
        policy, scenario = r["policy"], r["scenario"]
        check(policy in POLICIES and scenario in SCENARIOS and key in offers, "ledger scope")
        offer = offers[key]
        instruction(r, offer)
        if policy == BASE:
            ref = reference.pop((key, scenario), None)
            check(
                ref and all(r[k] == ref[k] for k in FIELDS if k not in ("policy", "max_minutes")),
                "original replay",
            )
        contact = tuple(r[k] for k in core.CONTACT if k != "pts") + (r["trigger_mark"],)
        check(contacts.setdefault(key, contact) == contact, "contact identity")
        fill = r["entry_s"], r["entry"]
        check(entries.setdefault((key, scenario), fill) == fill, "entry identity")
        path = key, scenario, mode(policy, r["plan"]), r["side"]
        outcome = tuple(r[k] for k in core.PATH)
        check(outcomes.setdefault(path, outcome) == outcome, "exit identity")
        # Carry the published model columns only to join on the source signal.
        r.update({k: offer[k] for k in core.NAMES})
        check(r["side"] * offer[model(policy)] > 0, "forecast direction")
        period = next(p for p, (a, b) in PERIODS.items() if a <= r["date"][:4] <= b)
        groups[period, policy, scenario].append(r)
    check(not reference, "missing original orders")
    return groups


def verify(folder):
    root = Path(folder)
    hashes = read(root / "sha256.json")
    for name in (
        "offers.csv.gz",
        "exit-offers.csv.gz",
        "ledger.csv.gz",
        "exit-ledger.csv.gz",
        "alternatives.json",
    ):
        check(file_hash(root, name) == hashes[name], name)
    report = read(root / "alternatives.json")
    check(report.keys() == PERIODS.keys(), "periods")
    offers, limits = {}, {}
    source = core.rows(root / "offers.csv.gz", core.OFFERS)
    refits = core.rows(root / "exit-offers.csv.gz", FORECASTS)
    for r, extra in zip(source, refits, strict=True):
        core.signal(r)
        key = identity(r)
        check(
            key == identity(extra) and key not in offers and r["date"] >= "2021", "offer identity"
        )
        r.update(extra)
        for name in ("linear", *MODES):
            window = name, r["date"], r["window"]
            cutoff = r[name + "_limit"]
            check(cutoff >= 0 and limits.setdefault(window, cutoff) == cutoff, "window threshold")
        offers[key] = r
    groups = ledgers(root, offers)
    baseline = {}
    for policy in POLICIES:
        pool = defaultdict(list)
        name = model(policy)
        for o in offers.values():
            score, cutoff = abs(o[name]) - 3.72, o[name + "_limit"]
            if score > cutoff:
                pts = width(mode(policy, o["plan"]), o["pts"])
                pool[o["date"]].append(dict(o, pts=pts, score=score, threshold=cutoff))
        for rows in pool.values():
            rows.sort(
                key=lambda o: (o["trigger"], -o["score"], o["s"], core.PLANS.index(o["plan"]))
            )
        for period, (first, last) in PERIODS.items():
            table = report[period]
            check(set(table) == set(POLICIES) and set(table[policy]) == set(SCENARIOS), "accounts")
            days = [d for d in core.CALENDAR if first <= d[:4] <= last]
            for scenario in SCENARIOS:
                label = f"{period} {policy} {scenario}"
                stats = table[policy][scenario]
                daily = core.account(
                    days, pool, groups[period, policy, scenario], scenario, stats, label
                )
                ref = baseline.setdefault((period, scenario), daily)
                delta = {d: daily[d] - ref[d] for d in days}
                check(stats["change"] == sum(delta.values()) / 100, label + " change")
                check(
                    all(
                        same(x, y)
                        for x, y in zip(stats["paired_ci"], interval(days, delta), strict=True)
                    ),
                    label + " paired interval",
                )
    return Counter(r["reason"] for orders in groups.values() for r in orders)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model7"))
    try:
        counts = verify(cli.parse_args().folder)
    except (ValueError, KeyError, IndexError, TypeError, OSError, EOFError, csv.Error) as exc:
        cli.error(str(exc))
    print(
        f"Verified 42 exit accounts and {counts.total():,} attempts including {counts['unresolved']} unresolved and {counts['cancel']} cancelled."
    )
    print("Replayed all selections from published scores and thresholds.")
    print("Private fits, threshold calibration and market observations were not reproduced.")
