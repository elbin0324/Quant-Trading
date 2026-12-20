"""Replay each private Model 13 decision independently, one ES mark at a time."""

import argparse
import json
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd


def stream(tape, start, sign, risk, delay, rule, limit=82800):
    """Independent scalar valuation with no call to the production execution code."""
    trigger = tape[start][0]
    deadline = min(limit - 30, trigger + (600 if rule == "quick" else 7200))
    result = dict(
        entry_s=None,
        entry=None,
        exit_s=limit,
        exit=None,
        reason="cancel",
        gross=0.0,
        net=0.0,
        stop_s=None,
        high=0.0,
        low=0.0,
        intra_drawdown=0.0,
    )
    last, previous = tape[start]
    moved = last
    for j in range(start - 1, -1, -1):
        at, mark = tape[j]
        if moved - at > 10 or mark != previous:
            break
        moved = at
    pending = None
    high = low = draw = 0
    for j in range(start + 1, len(tape)):
        at, mark = tape[j]
        if at >= limit:
            break
        stale = at - moved >= 180
        if stale and mark == previous:
            continue
        gap = stale or at - last > 10 or abs(mark - previous) > previous / 200
        if mark != previous:
            moved = at
        last, previous = at, mark
        if result["entry"] is None:
            if gap:
                result["exit_s"] = at
                break
            if at >= trigger + delay:
                result.update(
                    entry_s=at,
                    entry=mark,
                    reason="unresolved",
                    gross=None,
                    net=None,
                    high=None,
                    low=None,
                    intra_drawdown=None,
                )
            continue
        move = (mark - result["entry"]) * sign
        if move > high:
            high = move
        if move < low:
            low = move
        if high - move > draw:
            draw = high - move
        if gap:
            reason = "gap"
        elif pending and pending[1] <= min(at, deadline):
            reason = pending[0]
        elif at >= deadline:
            reason = "time"
        else:
            if not pending and rule != "fixed":
                ready = at + delay // 2
                if rule == "trail" and high >= risk and move <= high - risk:
                    pending = ("trail", ready)
                elif move <= -risk:
                    result["stop_s"] = at
                    pending = ("stop", ready)
                elif rule == "target" and move >= risk:
                    pending = ("target", ready)
            continue
        result.update(
            exit_s=at,
            exit=mark,
            reason=reason,
            gross=move * 5,
            net=(move * 500 - (372 if delay == 6 else 622)) / 100,
            high=5 * high,
            low=5 * low,
            intra_drawdown=5 * draw,
        )
        break
    return result


def _verify(row, tape, times, limit):
    start = bisect_left(times, row.trigger)
    width = ceil(max(32, min(80, 32 * row.current_atr))) / 4
    if (
        row.trigger > limit - 1845
        or start == len(tape)
        or times[start] != row.trigger
        or tape[start][1] != row.mark
        or width != row.pts
    ):
        raise ValueError(f"Incorrect decision or distance on {row.date} at {row.trigger}")
    expected = {"pts": width}
    for prefix, delay in (("n", 6), ("z", 12)):
        for name, side in (("long", 1), ("short", -1)):
            for rule in ("base", "quick", "target", "trail", "fixed"):
                if rule == "fixed" and side == -1:
                    continue
                result = stream(tape, start, side, width, delay, rule, limit)
                label = name if rule == "base" else f"{name}_{rule}"
                if rule == "fixed":
                    label = "fixed"
                for key, value in result.items():
                    if key in ("entry_s", "entry"):
                        expected[f"{prefix}_{key}"] = value
                    elif rule == "base" or key in ("exit_s", "exit", "reason", "gross", "net"):
                        expected[f"{prefix}_{label}_{key}"] = value
    if len(expected) != 111:
        raise ValueError("Incomplete reference replay")
    for field, value in expected.items():
        actual = getattr(row, field)
        if not (pd.isna(actual) if value is None else actual == value):
            raise ValueError(f"{row.date} at {row.trigger}, {field} saved {actual}, replay {value}")


def _part(part):
    import duckdb

    directory = Path("data") / ("m3_second" if part == "seconds" else "m2")
    with duckdb.connect(config={"threads": 1}) as db:
        records = (
            db.read_parquet(str(Path("artifacts/m13_private") / (part + ".parquet")))
            .project("date,trigger,mark,current_atr,pts,COLUMNS('^[nz]_.*$')")
            .df()
        )
    for day, group in records.groupby("date"):
        raw = np.load(directory / (day + ".npy"), allow_pickle=False)
        times = raw[:, 0].astype(int).tolist()
        tape = list(zip(times, raw[:, 1].tolist()))
        # The old 16:30 reopening is too short for the 1,845-second cutoff.
        limit = 80100 if day < "2021-06-28" else 82800
        for row in group.itertuples(index=False):
            _verify(row, tape, times, limit)
    return dict(decisions=len(records), dates=int(records.date.nunique()))


if __name__ == "__main__":
    parts = [*map(str, range(2020, 2027)), "seconds"]
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--parts", nargs="+", choices=parts, default=parts)
    args = cli.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        for key, result in zip(args.parts, pool.map(_part, args.parts), strict=True):
            print(json.dumps({key: result}), flush=True)
