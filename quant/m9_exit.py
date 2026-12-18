"""Model 9. Eight delayed exit rules on one MES, measured on the ES tape."""

from __future__ import annotations

from math import ceil, isfinite

import numpy as np

from .m2_sim import MAX_GAP, USD
from .m5_exits import TICK, _continuous, _last_move, end
from .m7_exit import BUFFER, HOLD, distance, eligible

EXITS = ("base", "stop", "uncap", "runner", "scalp", "trail", "stall", "quick")
QUICK = 10  # minutes after the actual entry


def _round_up(points):
    return TICK * ceil(points / TICK)


def _freeze(t, p, row):
    """Use only the band, contact ATR and observed prices through the trigger."""
    s, trigger = int(row.s), int(row.trigger)
    a, i = int(t.searchsorted(s)), int(t.searchsorted(trigger))
    if (
        len(p) != len(t)
        or not 0 <= s <= trigger
        or i >= len(t)
        or t[a] != row.s
        or t[i] != row.trigger
        or s != row.s
        or trigger != row.trigger
        or not eligible(row.date, trigger)
        or row.side not in (-1, 1)
        or p[i] != row.trigger_mark
        or not row.lo <= p[a] <= row.hi
        or any(not isfinite(x) or x <= 0 or x % TICK for x in (row.lo, row.hi, p[i]))
    ):
        raise ValueError("Expected aligned contact, band, trigger mark and eligible trade side")
    base = distance(row.atr)
    if base != row.z_pts:
        raise ValueError("Original stop disagrees with the contact ATR")

    # The chosen side may oppose the setup. Use its adverse extreme, even on
    # a failed setup, including both the original contact and today's trigger.
    prefix = p[a : i + 1]
    if row.side == 1:
        anchor = min(float(prefix.min()), float(row.lo))
    else:
        anchor = max(float(prefix.max()), float(row.hi))
    adverse = abs(float(p[i]) - anchor)
    raw = max(4.0, 2 * row.atr, adverse + max(0.5, 0.5 * row.atr))
    risk = _round_up(min(20, raw))
    scalp = _round_up(base / 2)

    def plan(stop, target=None, minutes=HOLD // 60, *, trail=False, stall=False):
        return dict(
            stop_pts=stop,
            target_pts=target,
            max_minutes=minutes,
            arm_pts=risk if trail else None,
            lock_pts=_round_up(risk / 4) if trail else None,
            trail_pts=risk if trail else None,
            stall_minutes=QUICK if stall else None,
            anchor=anchor,
            clipped=bool(raw > 20),
        )

    return i, dict(
        base=plan(base, base),
        stop=plan(risk, base),
        uncap=plan(base),
        runner=plan(risk),
        scalp=plan(risk, scalp),
        trail=plan(risk, trail=True),
        stall=plan(risk, stall=True),
        quick=plan(risk, scalp, QUICK),
    )


def plans(t: np.ndarray, p: np.ndarray, row) -> dict:
    """Decision-time instructions. A prefix ending at row.trigger suffices.

    t and p are validated, aligned session seconds and ES tick prices. The
    initial distances will be placed around the eventual delayed fill.
    anchor and clipped describe the same structural calculation across all
    plans, including the two controls which do not use it for their stops.
    """
    return _freeze(t, p, row)[1]


def _first(mask):
    """Index of first qualifying mark or an index just past the last one."""
    j = int(mask.argmax())
    return j if mask[j] else len(mask)


def _orders(move, peak, check, rules):
    """First exit signal in the continuous, strictly pre-deadline prefix.

    Indices are relative to the entry mark at zero. The short clock is
    enforced in replay, so scalp and quick can share the first passage.
    """
    base, risk = rules["base"]["stop_pts"], rules["runner"]["stop_pts"]
    old_stop, new_stop = _first(move <= -base), _first(move <= -risk)
    target = _first(move >= base)
    scalp = _first(move >= rules["scalp"]["target_pts"])
    trail = rules["trail"]
    ratchet = _first(
        (peak >= trail["arm_pts"])
        & ((move <= trail["lock_pts"]) | (peak - move >= trail["trail_pts"]))
    )
    # Check once, with priority to any stop already touched on this mark.
    stalled = check < new_stop and peak[check] < risk / 2 and move[check] <= -risk / 4

    def bracket(stop, take):
        return (take, "target") if take < stop else (stop, "stop")

    return dict(
        base=bracket(old_stop, target),
        stop=bracket(new_stop, target),
        uncap=(old_stop, "stop"),
        runner=(new_stop, "stop"),
        scalp=bracket(new_stop, scalp),
        trail=(ratchet, "trail") if ratchet <= new_stop else (new_stop, "stop"),
        stall=(check, "stall") if stalled else (new_stop, "stop"),
        quick=bracket(new_stop, scalp),
    )


def replay(t: np.ndarray, p: np.ndarray, row, delay: int = 6) -> dict:
    """Price each alternative separately on a shared Model 7 execution clock.

    Gross, low, high and intra_drawdown are signed to the selected side in
    USD on one MES, before costs. Drawdown is a nonnegative loss magnitude.
    The stop field always records initial protection, even on a trail exit.
    """
    if delay not in (6, 12):
        raise ValueError("Expected a 6- or 12-second entry delay")
    i, rules = _freeze(t, p, row)
    trigger, side = int(row.trigger), int(row.side)
    limit = end(row.date, trigger)
    latest = min(trigger + delay + MAX_GAP - 1 + HOLD, limit - BUFFER)
    upper = min(int(t.searchsorted(latest)) + 1, int(t.searchsorted(limit)))
    cut, gap = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    e = int(t.searchsorted(trigger + delay))
    if e >= cut:
        for rule in rules.values():
            rule.update(
                entry_s=None,
                entry=None,
                exit_s=int(t[gap]) if gap is not None else limit,
                exit=None,
                reason="cancel",
                barrier_s=None,
                gross=0.0,
                stop=None,
                target=None,
                low=None,
                high=None,
                intra_drawdown=None,
            )
        return rules

    entry_s, entry = int(t[e]), float(p[e])
    due = min(entry_s + HOLD, limit - BUFFER)
    quick_due = min(entry_s + QUICK * 60, limit - BUFFER)
    timeout, check = int(t.searchsorted(due)), int(t.searchsorted(quick_due))
    n = min(timeout, cut) - e
    # Include actual exits in excursion measurements, including a return
    # after stale prices. Only the preceding continuous marks can send orders.
    last = timeout if timeout < cut else (gap if gap is not None else cut - 1)
    move = (p[e : last + 1] - entry) * side
    peak = np.maximum.accumulate(move)
    trough = np.minimum.accumulate(move)
    draw = np.maximum.accumulate(peak - move)
    signals = _orders(move[:n], peak[:n], check - e, rules)

    for name, rule in rules.items():
        j, kind = signals[name]
        deadline, k = (quick_due, check) if name == "quick" else (due, timeout)
        barrier, reason = None, "time"
        if j < n and e + j < k:
            barrier = int(t[e + j])
            ready = barrier + delay // 2
            if ready <= deadline:
                k, reason = int(t.searchsorted(ready)), kind
        if k >= cut:
            k, reason = gap, "gap" if gap is not None else "unresolved"

        target = rule["target_pts"]
        rule.update(
            entry_s=entry_s,
            entry=entry,
            exit_s=limit if k is None else int(t[k]),
            exit=None if k is None else float(p[k]),
            reason=reason,
            barrier_s=barrier,
            gross=None if k is None else float(move[k - e]) * USD,
            stop=entry - side * rule["stop_pts"],
            target=None if target is None else entry + side * target,
            low=None if k is None else float(trough[k - e]) * USD,
            high=None if k is None else float(peak[k - e]) * USD,
            intra_drawdown=None if k is None else float(draw[k - e]) * USD,
        )
    return rules
