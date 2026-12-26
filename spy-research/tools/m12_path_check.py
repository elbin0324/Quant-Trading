"""Independently replay a private sample of Model 12 outcomes and dispatched orders."""

import json
from bisect import bisect_left
from collections import Counter
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

PRIVATE = Path("artifacts/m12_private")
PUBLIC = Path("artifacts/model12")


def stream(raw, s, trigger, width, side, delay, target=None, day="2021-06-28", locks=()):
    """Scalar reference on an array of marks or a pair of clock and price lists."""
    t, p = raw if isinstance(raw, tuple) else raw[:, :2].T.tolist()
    i = bisect_left(t, trigger)
    if i == len(t) or t[i] != trigger:
        raise ValueError("Decision mark missing")
    old = day < "2021-06-28"
    limit = 80100 if old and s < 81000 else 82800
    start = 81000 if old and s >= 81000 else 0
    if s < start or s + 645 > limit:
        raise ValueError("Insufficient segment time")
    last, previous = t[i], p[i]
    moved = last
    for j in range(i - 1, -1, -1):
        if t[j] < start or moved - t[j] > 10 or previous != p[j]:
            break
        moved = t[j]
    r = dict(
        stop_pts=width,
        target_pts=target,
        entry_s=None,
        entry=None,
        exit_s=limit,
        exit=None,
        reason="cancel",
        gross=0,
        net=0,
        stop_s=None,
        high=0,
        low=0,
        intra_drawdown=0,
        target_s=None,
    )
    high = low = draw = 0
    due = s + 600
    pending = None
    for j in range(i + 1, len(t)):
        at, price = t[j], p[j]
        if at >= limit:
            break
        stale = at - moved >= 180
        if stale and price == previous:
            continue
        failed = stale or at - last > 10 or abs(price - previous) > previous / 200
        if price != previous:
            moved = at
        last, previous = at, price
        if r["entry"] is None:
            if failed:
                r["exit_s"] = at
                break
            if at >= trigger + delay:
                r.update(
                    entry_s=at,
                    entry=price,
                    reason="unresolved",
                    gross=None,
                    net=None,
                    high=None,
                    low=None,
                    intra_drawdown=None,
                )
            continue
        move = side * (price - r["entry"])
        gross = 5 * move
        high, low = max(high, gross), min(low, gross)
        draw = max(draw, high - gross)
        if failed:
            reason = "gap"
        elif pending and pending[1] <= min(at, due):
            reason = pending[0]
        elif at >= due:
            reason = "time"
        else:
            if not pending and width is not None:
                floor = -width
                for filled, level in locks:
                    if at >= filled:
                        floor = max(floor, level)
                if move <= floor:
                    r["stop_s"] = at
                    pending = ("stop", at + delay // 2)
                elif target is not None and move >= target:
                    r["target_s"] = at
                    pending = ("target", at + delay // 2)
            continue
        cost = 372 if delay == 6 else 622
        r.update(
            reason=reason,
            exit_s=at,
            exit=price,
            gross=gross,
            net=(round(100 * gross) - cost) / 100,
            high=high,
            low=low,
            intra_drawdown=draw,
        )
        break
    return r


def _raw(day, seconds=False):
    name = "m3_second" if seconds else "m2"
    t, p = np.load(Path("data") / name / f"{day}.npy", allow_pickle=False)[:, :2].T.tolist()
    return t, p


def _compare(row, expected):
    for field, value in expected.items():
        result = getattr(row, field)
        if not (pd.isna(result) if value is None else result == value):
            raise ValueError(
                f"{row.date} at {row.trigger}, {field}: saved {result}, replay {value}"
            )


def _check_paths(row, raw):
    t, p = raw
    i = bisect_left(t, row.trigger)
    width = ceil(min(80, max(12, 8 * row.atr))) / 4
    expected = dict(pts=width, mark=p[i])
    for prefix, delay in (("n", 6), ("z", 12)):
        for name, side in (("long", 1), ("short", -1), ("fixed", 1)):
            pts = None if name == "fixed" else width
            leg = stream(raw, row.s, row.trigger, pts, side, delay, day=row.date)
            for key in ("entry_s", "entry"):
                expected[f"{prefix}_{key}"] = leg[key]
            fields = ["exit_s", "exit", "reason", "gross", "net"]
            if pts is not None:
                fields.extend(["stop_s", "low", "high", "intra_drawdown"])
            for key in fields:
                expected[f"{prefix}_{name}_{key}"] = leg[key]
    _compare(row, expected)


def _panels():
    import duckdb

    counts = {"main": Counter(), "seconds": Counter()}
    rng = np.random.default_rng(12026)
    with duckdb.connect(config={"threads": 1}) as db:
        for part in [*map(str, range(2020, 2027)), "seconds"]:
            secondary = part == "seconds"
            count = counts["seconds" if secondary else "main"]
            panel = (
                db.read_parquet(str(PRIVATE / f"{part}.parquet"))
                .project("date,s,d,stage,trigger,mark,atr,pts,COLUMNS('^[nz]_.*$')")
                .order("date,s,d,stage")
                .df()
            )
            reasons = [key for key in panel if key.endswith("_reason")]
            unusual = panel[reasons].isin(["gap", "cancel", "unresolved"]).any(axis=1)
            sample = np.full(len(panel), secondary)
            if not secondary:
                for group in panel.groupby(["date", "stage"]).indices.values():
                    sample[rng.choice(group, min(2, len(group)), replace=False)] = True
            chosen = panel.loc[sample | unusual]
            count.update(
                population=len(panel),
                disrupted=int(unusual.sum()),
                decisions=len(chosen),
                sessions=int(chosen.date.nunique()),
                rechecks=int(chosen.stage.sum()),
            )
            for day, group in chosen.groupby("date"):
                raw = _raw(day, secondary)
                for row in group.itertuples(index=False):
                    _check_paths(row, raw)
    return counts


def ledger(path):
    """Verify every dispatched leg against the underlying ES tape, including failed attempts."""
    rows = pd.read_csv(path, float_precision="round_trip")
    for day, group in rows.groupby("date"):
        raw = _raw(day)
        for row in group.itertuples(index=False):
            delay, cost = {"normal": (6, 3.72), "both": (12, 6.22)}[row.scenario]
            if row.side not in (-1, 1):
                raise ValueError("Expected a dispatched long or short")
            leg = stream(raw, row.s, row.trigger, row.pts, row.side, delay, day=day)
            charged = 0 if leg["reason"] in ("cancel", "unresolved") else cost
            expected = {
                k: leg[k]
                for k in (
                    "entry_s",
                    "entry",
                    "exit_s",
                    "exit",
                    "reason",
                    "gross",
                    "net",
                    "high",
                    "low",
                    "intra_drawdown",
                )
            }
            _compare(row, dict(expected, cost=charged, risk=round(5 * row.pts + cost, 2)))
    return dict(attempts=len(rows), sessions=int(rows.date.nunique()))


if __name__ == "__main__":
    results = _panels()
    for name in ("ledger", "boost-ledger"):
        path = PUBLIC / f"{name}.csv.gz"
        if name == "ledger" or path.exists():
            results[name] = ledger(path)
    print(json.dumps(results, sort_keys=True, indent=2))
