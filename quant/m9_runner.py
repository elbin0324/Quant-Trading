"""Manage a second whole MES only after the first target has actually filled."""

from math import ceil, isfinite

import numpy as np

from .m2_sim import USD
from .m5_exits import TICK, _continuous, _last_move, end
from .m7_exit import BUFFER, HOLD

ACTIONS = ("hold", "lock", "close", "trail")


def eligible(first, runner):
    """At the fill mark, is the second leg open with no stop already ordered?

    Only events observed by now matter. The first leg can have reached its
    target and ultimately sold at a loss, which still counts as a target fill.
    """
    if first["reason"] != "target":
        return False
    now, pending = first["exit_s"], runner["barrier_s"]
    if runner["exit_s"] <= now or (pending is not None and pending <= now):
        return False
    return True


def trail_points(stop_pts, atr):
    """Give the second leg half its initial risk or 1.5 ATRs, rounded up."""
    if not isfinite(atr) or atr <= 0 or not 0 < stop_pts <= 20 or stop_pts % TICK:
        raise ValueError("Expected a positive ATR and tick-aligned initial stop")
    return TICK * ceil(max(stop_pts / 2, 1.5 * atr) / TICK)


def alternatives(t, p, row, first, runner, delay, fee):
    """Return second-leg paths for a scalp and runner from m9_exit.replay.

    delay is the entry delay in seconds. fee is round-trip cents per MES.
    A new market instruction waits half the entry delay. Each returned
    path represents just one contract before fees, on the original clock.
    """
    if delay not in (6, 12) or not isfinite(fee) or fee < 0 or fee != int(fee):
        raise ValueError("Expected 6/12 second delay and nonnegative cents")
    if any(first[key] != runner[key] for key in ("entry_s", "entry", "stop_pts")):
        raise ValueError("The two contracts must share an entry and initial stop")
    if not eligible(first, runner):
        return dict.fromkeys(ACTIONS, runner)

    limit = end(row.date, row.trigger)
    due = min(runner["entry_s"] + HOLD, limit - BUFFER)
    now = first["exit_s"]
    i, e, j, k = t.searchsorted([row.trigger, runner["entry_s"], now, due])
    upper = min(k + 1, t.searchsorted(limit))
    cut, _ = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    if (
        j >= min(k, cut)
        or t[j] != now
        or p[j] != first["exit"]
        or p[e] != runner["entry"]
        or row.side not in (-1, 1)
    ):
        raise ValueError("Expected an observed target fill and an open second leg")

    def submit(index, kind):
        trigger = int(t[index])
        ready = trigger + delay // 2
        fill = int(t.searchsorted(ready))
        if ready > due or fill >= cut:
            # The original deadline or interruption also governs this leg.
            # Preserve the published tighten control's barrier convention.
            if kind == "lock":
                return runner
            return dict(runner, barrier_s=trigger)
        if t[fill] > runner["exit_s"]:
            raise ValueError("An earlier exit order cannot delay the second fill")
        # Excursions end at this fill. Nothing learned on the unused suffix
        # of the original runner belongs in the amended path.
        marks = (p[e : fill + 1] - runner["entry"]) * row.side * USD
        return dict(
            runner,
            reason=kind,
            barrier_s=trigger,
            exit_s=int(t[fill]),
            exit=float(p[fill]),
            gross=float(marks[-1]),
            low=float(marks.min()),
            high=float(marks.max()),
            intra_drawdown=float((np.maximum.accumulate(marks) - marks).max()),
        )

    def protect(crossed, kind):
        idx = int(crossed.argmax())
        return submit(j + idx, kind) if crossed[idx] else runner

    # Start the new high-water mark exactly at the first fill. Ignore
    # earlier prices, including the mark that triggered that target.
    moves = (p[j : min(k, cut)] - runner["entry"]) * row.side
    floor = TICK * ceil(fee / (100 * USD * TICK))
    distance = trail_points(runner["stop_pts"], row.atr)
    trail = np.maximum(floor, np.maximum.accumulate(moves) - distance)
    return dict(
        hold=runner,
        lock=protect(moves <= floor, "lock"),
        close=submit(j, "close"),
        trail=protect(moves <= trail, "trail"),
    )
