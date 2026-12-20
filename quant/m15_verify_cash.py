"""Rebuild V15 approval routing and cash from the evidence ZIP with Python alone."""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path


def read(path):
    with gzip.open(path, "rt", newline="") as f:
        yield from csv.DictReader(f)


def key(row):
    return row["date"], int(row["s"]), int(row["d"])


def require(condition, context):
    if not condition:
        raise ValueError(f"Failed account check at {context}")


def replay(policy, mode, scores, visits, orders, report):
    strategy = policy.split("_")[0]
    prefix, fee = ("n_", 372) if mode == "normal" else ("z_", 622)
    pending = []
    for event, record in scores.items():
        gross = float(record[strategy + "_gross"])
        side = event[2] * (1 if gross > 0 else -1) if abs(gross) > 3.72 + 1e-12 else 0
        require(int(record[strategy + "_side"]) == side, event)
        if side:
            day, t, d = event
            pending.append((day, t, -abs(gross), d, side))
    require(len(pending) == len(orders) == report["approval_count"], (policy, mode))
    cash = 3000000
    session = None
    daily = Counter()
    fills = miss = 0
    for (day, t, _, d, side), row in zip(sorted(pending), orders, strict=True):
        event = (day, t, d)
        require(key(row) == event and side == int(row["side"]), event)
        require(float(row["forecast"]) == float(scores[event][strategy + "_gross"]), event)
        if day != session:
            session, halt, release = day, False, 0
        path = visits[event]
        b = (int(4 * float(path["excursion"])) + 1) // 2
        offset = round(4 * (float(path["visit"]) - float(path["level"])))
        planned = (b + side * offset) * 125 + fee
        status = "sent"
        if release > t:
            status = "occupied"
        elif halt:
            status = "halt"
        elif cash - planned < 2000000:
            status = "floor"
        elif planned > 12000 or daily[day] - planned < -30000:
            status = "loss_budget"
        require(row["status"] == status and float(row["risk"]) == planned / 100, event)
        if status != "sent":
            require(not row["net"] and not row["exit_s"], event)
            continue
        release = int(float(path[prefix + "split_s"]))
        reason = path[prefix + "split_reason"]
        if (
            policy.endswith("_cancel")
            and path["trigger"]
            and path[prefix + "entry_s"]
            and float(path["trigger"]) <= float(path[prefix + "entry_s"])
        ):
            reason, release = "cancel", int(float(path[prefix + "entry_s"]))
        halt = reason in ("gap", "unresolved")
        require(reason == row["reason"] and float(row["exit_s"]) == release, event)
        if reason in ("cancel", "unresolved"):
            require(not row["net"], event)
            continue
        end = float(path[prefix + "split"])
        start = float(path[prefix + "entry"])
        net = round((end - start) * side * 500) - fee
        daily[day] += net
        fills += 1
        miss += int(net < -planned)
        cash += net
        require(
            float(row["entry"]) == start
            and float(row["exit"]) == end
            and float(row["net"]) == net / 100
            and float(row["balance"]) == cash / 100,
            event,
        )
    require(
        report["n"] == fills
        and report["net"] == sum(daily.values()) / 100
        and report["ending"] == cash / 100
        and report["beyond_reserve"] == miss,
        (policy, mode),
    )
    return fills, cash


def audit(root):
    accounts = json.loads((root / "accounts.json").read_text())
    extra = json.loads((root / "ablation.json").read_text())
    visits = {
        key(q): q for q in read(root / "timing.csv.gz") if q["stage"] == "1" and q["date"] >= "2021"
    }
    scores = {key(q): q for q in read(root / "learn.csv.gz")}
    require(len(scores) == 30188 and set(scores) <= visits.keys(), "first visits")
    for r in read(root / "ablation.csv.gz"):
        scores[key(r)].update(r)
    routed = defaultdict(list)
    for source in ("portfolio", "reduced-orders"):
        for q in read(root / (source + ".csv.gz")):
            routed[q["policy"], q["scenario"]].append(q)
    for policy in ("hit", "direct", "hit_cancel", "direct_cancel", "reduced"):
        for mode in ("normal", "stress"):
            info = (
                extra["results"][mode]["all"]["reduced"]
                if policy == "reduced"
                else accounts["accounts"][policy][mode]
            )
            replay(policy, mode, scores, visits, routed.pop((policy, mode), []), info)
    require(not routed, "unexpected accounts")
    print("Verified approval gates, cash, risk routing and ten V15 account replays.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    audit(cli.parse_args().folder)
