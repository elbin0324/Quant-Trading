"""Three MES with stops that can tighten while each contract remains open."""

from math import ceil, isfinite

import numpy as np

from .m2_sim import USD
from .m5_exits import TICK, _continuous, _last_move, end
from .m7_exit import BUFFER, HOLD
from .m9_runner import trail_points

METHODS = ("step", "trail", "early")


def ratchets(t, p, row, plans, delay, fee):
    """Return three ordered leg tuples from the same m9_exit.replay instructions.

    Each additional stop uses the signed path prefix and completed target fills.
    Earlier submissions remain binding. Stop fields describe initial protection.
    """
    if delay not in (6, 12) or not isfinite(fee) or fee < 0 or fee != int(fee):
        raise ValueError("Expected 6/12 seconds and nonnegative round-trip cents")
    legs = first, second, runner = plans["scalp"], plans["stop"], plans["runner"]
    start, entry, width = (first[k] for k in ("entry_s", "entry", "stop_pts"))
    if any((r["entry_s"], r["entry"], r["stop_pts"]) != (start, entry, width) for r in legs):
        raise ValueError("Legs must share an entry and initial risk")
    if start is None:
        return dict.fromkeys(METHODS, legs)
    limit = end(row.date, row.trigger)
    due = min(start + HOLD, limit - BUFFER)
    i, e, k = t.searchsorted([row.trigger, start, due])
    upper = min(k + 1, t.searchsorted(limit))
    cut, _ = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    if e >= cut or t[e] != start or p[e] != entry or t.searchsorted(row.trigger + delay) != e:
        raise ValueError("Mismatched delayed entry")
    # Only continuous marks strictly before the deadline can originate orders.
    move = row.side * (p[e : min(k, cut)] - entry)
    cover = TICK * ceil(fee / (100 * USD * TICK))
    distance = trail_points(width, row.atr)

    def amend(original, floor, trailing):
        levels = np.maximum(floor, trailing)
        hit = (levels > -width) & (move <= levels)
        j = int(hit.argmax())
        if not hit[j]:
            return original
        trigger = int(t[e + j])
        prior = original["barrier_s"]
        if prior is not None and prior <= trigger:
            # A simultaneous original order takes precedence when the raised
            # protection is only being armed on this observation.
            if prior < trigger or j == 0 or levels[j - 1] <= -width:
                return original
        ready = trigger + delay // 2
        fill = int(t.searchsorted(ready))
        if ready > due or fill >= cut:
            # The shared deadline or interruption also wins on the original path.
            return dict(original, barrier_s=trigger)
        marks = row.side * (p[e : fill + 1] - entry) * USD
        return dict(
            original,
            reason="trail" if trailing[j] > floor[j] else "lock",
            barrier_s=trigger,
            exit_s=int(t[fill]),
            exit=float(p[fill]),
            gross=float(marks[-1]),
            low=float(marks.min()),
            high=float(marks.max()),
            intra_drawdown=float((np.maximum.accumulate(marks) - marks).max()),
        )

    def protect(early):
        floor = np.full(len(move), -width, dtype=float)
        trailing = floor.copy()
        a = first
        if early:
            peak = np.maximum.accumulate(move)
            floor[peak >= width / 2] = cover
            trailing = np.where(peak >= width, peak - width, trailing)
            a = amend(first, floor, trailing)
        if a["reason"] == "target":
            floor[t.searchsorted(a["exit_s"]) - e :] = cover
        b = amend(second, floor, trailing)
        if b["reason"] == "target":
            j = t.searchsorted(b["exit_s"]) - e
            floor[j:] = np.maximum(floor[j:], first["target_pts"])
        stepped = a, b, amend(runner, floor, trailing)
        if b["reason"] != "target":
            return stepped, stepped
        # The post-sale high starts at the actual second fill, even if a
        # much better mark caused the order. Never relax earlier protection.
        peak = np.maximum.accumulate(move[j:])
        trailing[j:] = np.maximum(trailing[j:], peak - distance)
        return stepped, (a, b, amend(runner, floor, trailing))

    step, trail = protect(False)
    _, early = protect(True)
    return dict(step=step, trail=trail, early=early)
