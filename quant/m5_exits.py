"""Two-sided, delayed stop and time exits for the Model 5 research replay."""

from __future__ import annotations

from math import ceil, isfinite

import numpy as np

from .m2_sim import MAX_GAP, USD

TICK = 0.25
MINUTES = (10, 30)
STALE = 180


def end(day, s):
    """End of this trading segment, in ET seconds since 18:00, or zero if closed."""
    if not 0 <= s < 82800:
        return 0
    if day < "2021-06-28" and s < 81000:
        return 80100 if s < 80100 else 0
    return 82800


def eligible(day, s, minutes):
    """Reserve a full hold and a 45-second buffer before the next scheduled close."""
    if minutes not in MINUTES:
        raise ValueError("Expected a 10- or 30-minute horizon")
    limit = end(day, s)
    return bool(limit and limit - s >= 60 * minutes + 45)


def distance(atr, minutes):
    """Freeze a stop distance from the range known at confirmation, independently of side."""
    if minutes not in MINUTES or not isfinite(atr) or atr <= 0:
        raise ValueError("Expected a positive ATR and a 10- or 30-minute horizon")
    raw = max(3, 2 * atr) if minutes == 10 else max(5, 3.5 * atr)
    return None if raw > 20 else TICK * ceil(raw / TICK)


def _signal(day, t, p, i, minutes, pts, delay):
    if (
        delay not in (6, 12)
        or pts is None
        or not 0 < pts <= 20
        or pts % TICK
        or len(t) != len(p)
        or not 0 <= i < len(t)
        or not eligible(day, t[i], minutes)
        or t[i] != int(t[i])
        or not 0 < p[i] < float("inf")
        or p[i] % TICK
    ):
        raise ValueError("Expected an eligible signal, tick prices and a 6- or 12-second delay")
    return int(t[i]), end(day, t[i])


def _last_move(day, t, p, i):
    # A flat run can begin before the decision. Never carry it over a reset.
    j = i
    start = 81000 if day < "2021-06-28" and t[i] >= 81000 else 0
    while (
        j > 0
        and t[j - 1] >= start
        and p[j - 1] == p[i]
        and t[j] - t[j - 1] <= MAX_GAP
        and t[i] - t[j] < STALE
    ):
        j -= 1
    return int(t[j])


def _continuous(t, p, i, upper, moved, limit):
    """First unusable index and the index of a tradable return, if observed."""
    u, v = t[i:upper], p[i:upper]
    if len(u) < 2:
        return upper, None
    delta = np.diff(v)
    changed = np.empty_like(u)
    changed[0] = moved
    changed[1:] = np.where(delta != 0, u[1:], moved)
    np.maximum.accumulate(changed, out=changed)
    stale = u[1:] - changed[:-1] >= STALE
    bad = (np.diff(u) > MAX_GAP) | (abs(delta) > 0.005 * v[:-1]) | stale
    j = int(bad.argmax())
    if not bad[j]:
        return upper, None
    cut = i + j + 1
    if stale[j] and delta[j] == 0:
        # No exit at a frozen price. A changed mark can arrive after the deadline.
        later = p[cut : t.searchsorted(limit)] != p[cut]
        k = int(later.argmax())
        return cut, cut + k if later[k] else None
    return cut, cut


def replay(day, t, p, i, minutes, pts, delay=6):
    """Price both market sides on validated, strictly increasing session arrays.

    i indexes the observed decision. pts is the signal-time stop distance in
    index points. Only after a delayed fill do we know the absolute stop.
    Returns gross USD for one simulated MES, before round-trip costs.
    """
    s, limit = _signal(day, t, p, i, minutes, pts, delay)
    # On a continuous path the first eligible sample is at most MAX_GAP-1
    # seconds late. Include one observation at or after the latest deadline.
    latest = s + delay + MAX_GAP - 1 + 60 * minutes
    upper = min(len(t), int(t.searchsorted(latest)) + 1)
    if t[upper - 1] >= limit:
        upper -= 1
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    e = int(t.searchsorted(s + delay))
    if e >= cut:
        return {
            side: dict(
                entry_s=None,
                entry=None,
                exit_s=int(t[gap]) if gap is not None else limit,
                exit=None,
                reason="cancel",
                stop=None,
                stop_trigger_s=None,
                gross=0.0,
            )
            for side in (1, -1)
        }

    entry_s, entry = int(t[e]), float(p[e])
    due = entry_s + 60 * minutes
    deadline = int(t.searchsorted(due))
    observed = p[e + 1 : min(deadline, cut)]
    result = {}
    for side in (1, -1):
        stop = float(entry - side * pts)
        hit = observed <= stop if side == 1 else observed >= stop
        j = int(hit.argmax()) if len(hit) else 0
        k, reason, trigger = deadline, "time", None
        if len(hit) and hit[j]:
            trigger = int(t[e + 1 + j])
            if trigger + delay // 2 <= due:
                k = int(t.searchsorted(trigger + delay // 2))
                reason = "stop"
        if k >= cut:
            k, reason = gap, "gap" if gap is not None else "unresolved"
        price = float(p[k]) if k is not None else None
        result[side] = dict(
            entry_s=entry_s,
            entry=entry,
            exit_s=int(t[k]) if k is not None else limit,
            exit=price,
            reason=reason,
            stop=stop,
            stop_trigger_s=trigger,
            gross=side * (price - entry) * USD if price is not None else None,
        )
    return result


def single(day, t, p, i, minutes, pts, side, delay=6):
    """Independent audit of one side, processing observations one at a time."""
    if side not in (-1, 1):
        raise ValueError("Expected a long or short market side")
    s, limit = _signal(day, t, p, i, minutes, pts, delay)
    last, previous, moved = s, float(p[i]), s
    for j in range(i - 1, -1, -1):
        if moved - t[j] > MAX_GAP or p[j] != previous or end(day, t[j]) != limit:
            break
        moved = int(t[j])

    entry_s = entry = stop = trigger = price = gross = None
    exit_s = limit
    reason = "cancel"
    for j in range(i + 1, len(t)):
        now = int(t[j])
        if now >= limit:
            break
        mark = float(p[j])
        stale = now - moved >= STALE
        if stale and mark == previous:
            continue
        if stale or now - last > MAX_GAP or abs(mark - previous) > previous * 0.005:
            exit_s = now
            if entry is not None:
                price, reason = mark, "gap"
            break
        if mark != previous:
            moved = now
        last, previous = now, mark
        if entry is None:
            if now >= s + delay:
                entry_s, entry = now, mark
                stop = float(entry - side * pts)
                due, reason = entry_s + minutes * 60, "unresolved"
            continue
        if trigger is not None and trigger + delay // 2 <= min(now, due):
            exit_s, price, reason = now, mark, "stop"
            break
        if now >= due:
            exit_s, price, reason = now, mark, "time"
            break
        if trigger is None and side * (mark - stop) <= 0:
            trigger = now
    if entry is None:
        gross = 0.0
    elif price is not None:
        gross = (price - entry) * side * USD
    return dict(
        entry_s=entry_s,
        entry=entry,
        exit_s=exit_s,
        exit=price,
        reason=reason,
        stop=stop,
        stop_trigger_s=trigger,
        gross=gross,
    )
