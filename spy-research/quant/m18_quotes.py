"""Prospective check of a displayed MES quote against an ES mid. No trading."""

import argparse
import csv
import json
from collections import Counter, deque
from datetime import timedelta
from pathlib import Path

from .m4_quotes import STEP, observations

DELAYS = (0, 6, 12)


def frames(stream):
    """Sample strictly before each UTC boundary. Never process half a receipt batch."""
    latest = {}
    at = None
    for recv, wire, symbol, quote in observations(csv.reader(stream), both_books=True):
        if at is None:
            at = recv.replace(microsecond=0) + STEP
        if recv - at > timedelta(days=1):
            raise ValueError("Multi-day capture gap")
        while at <= recv:
            # IB source is second-resolution. Require fresh packets *and* fresh wire stamps.
            fresh = len(latest) == 2 and all(
                at - r <= STEP and timedelta(0) <= at - t <= 2 * STEP for r, t, _ in latest.values()
            )
            if fresh:
                bid, ask = latest["MES"][2]
                es = sum(latest["ES"][2])  # half ticks
                # Positive values are a favorable concession in half-ticks on that side.
                yield (es - 2 * ask, 2 * bid - es)
            else:
                yield None
            at += STEP
        latest[symbol] = (recv, wire, quote)


def summarize(stream):
    """One observation per fresh pair, with overlapping clocks and no fill assumption."""
    seen = Counter(total=0, fresh=0, buy=0, sell=0)
    history = deque(maxlen=max(DELAYS) + 1)
    cases = {
        str(k): Counter(
            known=0,
            missing=0,
            favorable=0,
            above_fee=0,
            above_fee_plus_tick=0,
            continuous=0,
            continuous_and_above_fee=0,
            continuous_and_above_fee_plus_tick=0,
        )
        for k in DELAYS
    }
    for pair in frames(stream):
        seen["total"] += 1
        history.append(pair)
        if pair is not None:
            seen["fresh"] += 1
            if max(pair) > 0:
                seen["buy" if pair[0] > 0 else "sell"] += 1
        for k in DELAYS:
            if len(history) <= k:
                continue
            trigger = history[-k - 1]
            if trigger is None or max(trigger) <= 0:
                continue
            side = int(trigger[1] > 0)
            case = cases[str(k)]
            if pair is None:
                case["missing"] += 1
                continue
            case["known"] += 1
            amount = pair[side] * 125  # half-cents per MES, no floating fee rounding
            case["favorable"] += int(amount > 0)
            case["above_fee"] += int(amount > 244)
            case["above_fee_plus_tick"] += int(amount > 494)
            continuous = all(
                history[-i] is not None and history[-i][side] > 0 for i in range(1, k + 2)
            )
            case["continuous"] += int(continuous)
            case["continuous_and_above_fee"] += int(continuous and amount > 244)
            case["continuous_and_above_fee_plus_tick"] += int(continuous and amount > 494)
    if not seen["fresh"]:
        raise ValueError("No complete, fresh paired ES and MES book second.")
    for case in cases.values():
        case["right_censored"] = seen["buy"] + seen["sell"] - case["known"] - case["missing"]
    return dict(seconds=seen, by_delay=cases)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("file", type=Path, help="CSV from quant.m4_capture --both-books")
    path = cli.parse_args().file
    with path.open(encoding="ascii", newline="") as stream:
        print(json.dumps(summarize(stream), indent=2))


if __name__ == "__main__":
    main()
