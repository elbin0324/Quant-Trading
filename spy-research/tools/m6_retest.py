"""Describe ordinary Always rank retests using only the existing compressed ledgers."""

import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median

LEDGERS = Path("artifacts/model6")
EXITS = ("stop", "target", "time", "gap")


def read(path):
    """Read the ordinary rank decisions once. Prices are quarter-point ES marks."""
    with gzip.open(path, "rt", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row["policy"], row["scenario"], row["plan"]) != ("rank", "normal", "retest"):
                continue
            yield row


def trade(row):
    reason = row["reason"]
    side, entry, price, stop, pts = (
        float(row[k]) for k in ("side", "entry", "exit", "stop", "pts")
    )
    begin, end, due = float(row["entry_s"]), float(row["exit_s"]), int(row["s"]) + 1800
    trigger = row["stop_trigger_s"]
    gross = int(500 * side * (price - entry))
    net = gross - 372
    if (
        reason not in EXITS
        or side not in (-1, 1)
        or float(row["gross"]) != gross / 100
        or float(row["cost"]) != 3.72
        or float(row["net"]) != net / 100
        or float(row["target"]) != entry + side * 2 * pts
        or not begin < end
        or (reason == "time" and end < due)
        or (reason == "stop" and not begin <= float(trigger) <= min(due, end) - 3)
        or (reason == "target" and not begin <= float(row["target_trigger_s"]) <= min(due, end) - 3)
    ):
        raise ValueError("Unexpected retest exit geometry or cash flow")
    return dict(
        reason=reason,
        gross=gross,
        net=net,
        seconds=int(end - begin),
        lag=int(end - float(trigger)) if trigger else None,
        difference=int(500 * side * (stop - price)),
        past_entry=side * (stop - entry) >= 0,
        over_budget=max(0, -gross - int(500 * pts)),
    )


def describe(closed):
    return dict(
        n=len(closed),
        gross=sum(x["gross"] for x in closed) / 100,
        net=sum(x["net"] for x in closed) / 100,
        median_seconds=median(x["seconds"] for x in closed) if closed else None,
        worse_than_stop=sum(x["difference"] > 0 for x in closed),
        overshoot=sum(max(x["difference"], 0) for x in closed) / 100,
    )


def summary(rows):
    attempts = Counter()
    closed = []
    for row in rows:
        attempts[row["reason"]] += 1
        if row["reason"] not in ("skip", "cancel", "unresolved"):
            closed.append(trade(row))
    wins = [x["net"] for x in closed if x["net"] > 0]
    losses = [-x["net"] for x in closed if x["net"] < 0]
    if not wins or not losses or len(wins) + len(losses) != len(closed):
        raise ValueError("Expected nonzero wins and losses for payoff comparison")
    total = describe(closed)
    groups = {k: describe([x for x in closed if x["reason"] == k]) for k in EXITS}
    if sum(v["n"] for v in groups.values()) != len(closed):
        raise ArithmeticError("Incomplete exit partition")
    # A fill already through the barrier can make the raw shortfall larger
    # than the actual trading loss. Never attribute more than the loss incurred.
    adverse = sum(max(0, min(x["difference"], -x["gross"])) for x in closed)
    stops = [x for x in closed if x["reason"] == "stop"]
    return dict(
        attempts=attempts.total(),
        skips=attempts["skip"],
        cancels=attempts["cancel"],
        unresolved=attempts["unresolved"],
        closed=total,
        by_exit=groups,
        fees=372 * len(closed) / 100,
        mean_seconds=mean(x["seconds"] for x in closed),
        wins=len(wins),
        win_rate=len(wins) / len(closed),
        avg_win=mean(wins) / 100,
        avg_loss=mean(losses) / 100,
        break_even=mean(losses) / (mean(wins) + mean(losses)),
        stop_delay_s=median(x["lag"] for x in stops),
        stop_after_three_s=describe([x for x in stops if x["lag"] > 3]),
        entry_at_or_through_stop=sum(x["past_entry"] for x in closed),
        stop_improvements=sum(max(0, -x["difference"]) for x in stops) / 100,
        stop_shortfall_net=sum(x["difference"] for x in stops) / 100,
        loss_beyond_stop=adverse / 100,
        share_of_net_deficit=adverse / (-sum(x["net"] for x in closed))
        if total["net"] < 0
        else None,
        share_of_losing_trades_usd=adverse / sum(losses),
        beyond_full_distance=sum(x["over_budget"] for x in closed) / 100,
    )


if __name__ == "__main__":
    stages = ("development", "validation", "final")
    print(json.dumps({k: summary(read(LEDGERS / f"{k}.csv.gz")) for k in stages}, indent=2))
