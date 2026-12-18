"""Model 6. Price independent, touch-time trade plans on fresh ES observations."""

from __future__ import annotations

from math import ceil, isfinite

import numpy as np

from .m2_sim import USD
from .m3_levels import TICK, Zone
from .m4_touch import _Visit
from .m5_exits import _continuous, _last_move, distance, eligible, end

PLANS = ("touch", "delay", "reject", "sweep", "break", "retest")
# All deadlines start at contact. The three timing controls share one exit.
HOLD = dict(touch=600, delay=600, reject=600, sweep=900, **{"break": 1800}, retest=1800)
REWARD = {"sweep": 1.5, "break": 3, "retest": 2}


def _watch(t, p, lo, hi, price, d, atr, moved, limit):
    """First causal trigger and structural stop for each independent watch."""
    s = int(t[0])
    signals = {"touch": (s, None)}
    later = int(t.searchsorted(s + 30))
    if later < len(t):
        signals["delay"] = (int(t[later]), None)

    # Reuse exactly the single-level Model 5 reaction state machine. No new
    # map, bar close or subsequent level can change this contact's geometry.
    zone = Zone("frozen", price, lo, hi, (), 4)
    visit = _Visit(s, 0, zone, (), atr, [], (d, s, float(p[0]), 0))
    primary = s + 240
    expiry = dict.fromkeys(PLANS[2:], primary)
    previous = float(p[0])
    upper = int(t.searchsorted(primary + 720, side="right"))
    for stamp, mark in zip(t[:upper].tolist(), p[:upper].tolist()):
        now = int(stamp)
        if now > expiry["retest"]:
            break
        if mark != previous:
            moved, previous = now, mark
        reaction = visit.observe(now, mark)
        if (
            "sweep" not in signals
            and visit.broken is None
            and visit.peak > hi - lo
            and d * (mark - visit.near) < 0
        ):
            signals["sweep"] = (now, visit.near + d * (visit.peak + TICK))

        # Model 5 suppresses submissions after 30s unchanged. Its internal
        # acceptance still arms a possible retest on this same frozen band.
        if reaction == "break":
            expiry["sweep"] = expiry["break"] = now
            expiry["retest"] = now + 720
        if reaction and now - moved < 30 and now <= expiry[reaction]:
            stop = None
            if reaction == "break":
                stop = visit.far - d * TICK
            elif reaction == "retest":
                stop = visit.near + d * (visit.bottom - TICK)
            signals[reaction] = (now, stop)
        if visit.dead:
            expiry = {key: min(now, at) for key, at in expiry.items()}
            break

    # A fixed wait always submits at the first continuous observation due.
    # If that observation is missing the interruption cancels the wait.
    expiry["delay"] = limit
    return signals, expiry


def _first(mask):
    if not len(mask):
        return 0
    j = int(mask.argmax())
    return j if mask[j] else len(mask)


def _fill(row, plan, t, p, e, anchor, risk, delay, gap_s, gap_price):
    """Resolve an irrevocable entry and the earliest resulting exit instruction."""
    side = row["side"]
    entry = float(p[e])
    stop = entry - side * risk
    if anchor is not None:
        stop = side * max(side * anchor, side * stop)
    row.update(entry_s=int(t[e]), entry=entry, stop=stop)

    due = int(t[0]) + HOLD[plan]
    k = int(t.searchsorted(due))
    # Include the entry itself. A delayed fill may already violate the thesis.
    # Touching a barrier submits a market exit, never a fill at that barrier.
    move = side * (p[e:k] - entry)
    breached = move <= side * (stop - entry)
    if plan == "break":
        best = np.maximum.accumulate(move)
        breached |= (best >= risk) & (move <= best - risk)
    hit = _first(breached)
    target = len(move)
    if plan in REWARD:
        points = TICK * ceil(REWARD[plan] * risk / TICK)
        row["target"] = entry + side * points
        target = _first(move >= points)

    reason = "time"
    j = min(hit, target)
    if j < len(move):
        trigger = int(t[e + j])
        if j == target:
            row["target_trigger_s"] = trigger
            barrier = "target"
        else:
            row["stop_trigger_s"] = trigger
            barrier = "trail" if plan == "break" and best[j] >= risk else "stop"
        if trigger + delay // 2 <= due:
            k = int(t.searchsorted(trigger + delay // 2))
            reason = barrier

    if k < len(t):
        exit_s, price = int(t[k]), float(p[k])
    else:
        exit_s, price = gap_s, gap_price
        reason = "gap" if price is not None else "unresolved"
    gross = side * (price - entry) * USD if price is not None else None
    row.update(exit_s=exit_s, exit=price, reason=reason, gross=gross)


def replay(day, t, p, i, lo, hi, price, d, atr, delay=6):
    """Replay alternatives on aligned, validated session seconds and ES marks.

    Contact at i, band [lo, hi], reference price, approach sign d and ATR
    must be known at the decision. t and p are strictly time-ordered NumPy
    session arrays. A longer suffix can resolve an open position but cannot
    change a prior trigger, fill or completed trade.

    Unfilled plans release at exit_s with gross 0. An unresolved position has
    gross None. Completed results are gross USD on one MES before costs.
    """
    if (
        delay not in (6, 12)
        or d not in (-1, 1)
        or len(t) != len(p)
        or not 0 <= i < len(t)
        or t[i] != int(t[i])
        or not eligible(day, int(t[i]), 30)
        or not lo <= p[i] <= hi
        or not lo <= price <= hi
        or any(not isfinite(x) or x <= 0 or x % TICK for x in (lo, hi, price, p[i]))
    ):
        raise ValueError("Expected an eligible contact, tick prices, approach sign and 6/12s delay")
    risk = distance(atr, 10)
    if risk is None:
        raise ValueError("Touch risk exceeds the Model 5 cap")
    d, s = int(d), int(t[i])
    limit = end(day, s)
    # Include the first observation at or after the last scheduled exit.
    upper = min(len(t), int(t.searchsorted(s + max(HOLD.values()))) + 1)
    if t[upper - 1] >= limit:
        upper -= 1
    moved = _last_move(day, t, p, i)
    cut, gap = _continuous(t, p, i, upper, moved, limit)
    gap_s, gap_price = (int(t[gap]), float(p[gap])) if gap is not None else (limit, None)
    u, v = t[i:cut], p[i:cut]
    signals, expiry = _watch(u, v, lo, hi, price, d, atr, moved, limit)

    result = {}
    for plan in PLANS:
        trigger, anchor = signals.get(plan, (None, None))
        row = result[plan] = dict(
            side=d if plan in ("break", "retest") else -d,
            trigger_s=trigger,
            entry_s=None,
            entry=None,
            exit_s=gap_s,
            exit=None,
            stop=None,
            target=None,
            stop_trigger_s=None,
            target_trigger_s=None,
            reason="cancel",
            gross=0.0,
        )
        if trigger is None:
            if expiry[plan] < gap_s:
                row.update(reason="skip", exit_s=expiry[plan])
            continue
        e = int(u.searchsorted(trigger + delay))
        if e < len(u):
            _fill(row, plan, u, v, e, anchor, risk, delay, gap_s, gap_price)
    return result
