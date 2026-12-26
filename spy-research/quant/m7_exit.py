"""Symmetric, delayed MES exits on observed ES marks for Model 7."""

from __future__ import annotations

from math import ceil, isfinite

import numpy as np

from .m2_sim import MAX_GAP, USD
from .m5_exits import TICK, _continuous, _last_move, end
from .m5_exits import eligible as _eligible

HOLD = 5400
BUFFER = 30


def distance(atr: float) -> float:
    """Freeze the width on each side of the eventual fill, in index points."""
    if not isfinite(atr) or atr <= 0:
        raise ValueError("Expected a positive finite ATR")
    points = min(20, max(6, 6 * float(atr)))
    return TICK * ceil(points / TICK)


def eligible(day: str, s: int) -> bool:
    """Require 30 minutes plus 45 seconds before the segment ends at decision."""
    return _eligible(day, s, 30)


def replay(day: str, t: np.ndarray, p: np.ndarray, i: int, pts: float, delay: int = 6) -> dict:
    """Price one symmetric path from an observed trigger on validated session arrays.

    t contains strictly increasing integer seconds and p contains aligned ES
    tick prices. i is the index of the decision to enter. Gross is for one
    long MES before costs. The short has equal and opposite gross.
    """
    if (
        delay not in (6, 12)
        or pts is None
        or not 6 <= pts <= 20
        or pts % TICK
        or len(t) != len(p)
        or not 0 <= i < len(t)
        or not eligible(day, t[i])
        or t[i] != int(t[i])
        or not 0 < p[i] < float("inf")
        or p[i] % TICK
    ):
        raise ValueError("Expected an eligible trigger, tick prices, 6–20 points and a 6/12s delay")

    s = int(t[i])
    limit = end(day, s)
    # A continuous entry can be at most MAX_GAP - 1 seconds late. Check
    # through the first mark due at the latest possible time exit.
    latest = min(s + delay + MAX_GAP - 1 + HOLD, limit - BUFFER)
    upper = min(len(t), int(t.searchsorted(latest)) + 1)
    if t[upper - 1] >= limit:
        upper -= 1
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    e = int(t.searchsorted(s + delay))
    if e >= cut:
        return dict(
            entry_s=None,
            entry=None,
            exit_s=int(t[gap]) if gap is not None else limit,
            exit=None,
            barrier_s=None,
            reason="cancel",
            gross=0.0,
        )

    entry_s, entry = int(t[e]), float(p[e])
    due = min(entry_s + HOLD, limit - BUFFER)
    k = int(t.searchsorted(due))
    reason, barrier_s = "time", None
    # Pre-deadline touches submit one irrevocable market order. Keep its
    # trigger even if a time exit or interruption wins the race to fill.
    moves = p[e + 1 : min(k, cut)] - entry
    hit = abs(moves) >= pts
    j = int(hit.argmax()) if len(hit) else 0
    if len(hit) and hit[j]:
        barrier_s = int(t[e + 1 + j])
        ready = barrier_s + delay // 2
        if ready <= due:
            k = int(t.searchsorted(ready))
            reason = "upper" if moves[j] > 0 else "lower"
    if k >= cut:
        k, reason = gap, "gap" if gap is not None else "unresolved"
    price = float(p[k]) if k is not None else None
    return dict(
        entry_s=entry_s,
        entry=entry,
        exit_s=int(t[k]) if k is not None else limit,
        exit=price,
        barrier_s=barrier_s,
        reason=reason,
        gross=(price - entry) * USD if price is not None else None,
    )
