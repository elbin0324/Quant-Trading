"""Paired ES-mark exits. Delayed market instructions, one MES per alternative."""

from datetime import date
from operator import index

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import STALE, _continuous, _last_move, eligible, end
from .m12_execution import _tape, _Window, _window

KEY = ["date", "s", "side", "delay"]
DELAYS = (6, 12)
FEES = {6: 372, 12: 622}
ARMS = ("static", "early", "trail")
HORIZONS = (600, 1800, 7200)
MANAGEMENT = [
    "m_elapsed",
    "m_fill_lag",
    "m_fill_slip",
    "m_gain",
    "m_adverse",
    "m_efficiency",
    "m_recent",
    "m_count",
]
_INPUT = ["date", "s", "d", "mark", "r"]
_LEG = (
    "exit_s",
    "exit",
    "trigger_s",
    "reason",
    "gap",
    "gap_s",
    "due_s",
    "floor",
    "gross",
    "net",
)
COLUMNS = [
    *KEY,
    "entry_s",
    "entry",
    "entry_gap",
    "touch_s",
    *MANAGEMENT,
    *(f"{arm}_{field}" for arm in ARMS for field in _LEG),
]
_EMPTY = (np.nan,) * (1 + len(MANAGEMENT))


def _whole(value):
    if isinstance(value, (bool, np.bool_)):
        raise ValueError("Expected an integer")
    try:
        return index(value)
    except TypeError as exc:
        raise ValueError("Expected an integer") from exc


def _first(mask):
    """The exclusive end sentinel is also valid for an empty observed prefix."""
    if len(mask):
        i = int(mask.argmax())
        if mask[i]:
            return i
    return len(mask)


def _state(t, gain, e, j, s, slip, risk):
    """Features end at the first actionable +1R observation, never a later fill."""
    at = int(t[e + j])
    prefix = gain[: j + 1]
    old = max(0, int(t.searchsorted(at - 30, side="right")) - 1 - e)
    distance = int(np.abs(np.diff(prefix)).sum())
    return (
        at,
        at - int(t[e]),
        int(t[e]) - s,
        slip / risk,
        int(prefix[-1]) / risk,
        -int(prefix.min()) / risk,
        int(prefix[-1]) / distance,
        int(prefix[-1] - prefix[old]) / risk,
        j + 1,
    )


def _after_gap(t, ticks, w, i):
    """Conditional recovery price. Never use a frozen mark or cross a session break."""
    if w.gap is None:
        return None
    k = max(i, int(w.gap))
    if k >= len(t) or t[k] >= w.limit:
        return None
    # A second disruption can occur while the forced liquidation is in flight.
    # A returned mark can be inside an existing flat run. Count the part
    # before that disruption too, without reaching across a previous break.
    if k > w.gap:
        base = k
        while base and ticks[base - 1] == ticks[k] and t[k] - t[base] < STALE:
            if base < w.gap and t[base] - t[base - 1] > MAX_GAP:
                break
            base -= 1
        if t[k] - t[base] >= STALE:
            while k < len(t) and t[k] < w.limit and ticks[k] == ticks[base]:
                k += 1
            if k >= len(t) or t[k] >= w.limit:
                return None
    return k


def _gap_stamp(t, w):
    return int(t[w.cut]) if w.cut < len(t) and t[w.cut] < w.limit else np.nan


def _leg(t, ticks, w, e, side, delay, trigger, reason, floor):
    """An earlier submission is binding. The prequeued deadline wins ties."""
    due = w.due
    if trigger is not None and trigger + delay < due:
        due = trigger + delay
    else:
        reason = "time"
    k = int(t.searchsorted(due))
    gap = k >= w.cut
    gap_s = np.nan
    if gap:
        gap_s = _gap_stamp(t, w)
        # A committed entry can itself wait through an interruption. Issue
        # emergency liquidation no earlier than the fill or the first bad mark.
        if not np.isnan(gap_s):
            due = min(due, max(int(t[e]), gap_s) + delay)
            k = int(t.searchsorted(due))
        k = _after_gap(t, ticks, w, k)
        reason = "gap" if k is not None else "unresolved"
    stamp = trigger if trigger is not None else np.nan
    if k is None:
        exit_s = price = gross = net = np.nan
    else:
        exit_s, price = int(t[k]), int(ticks[k])
        gross = side * (price - int(ticks[e])) * 125
        net = gross - FEES[delay]
    return exit_s, price, stamp, reason, gap, gap_s, due, floor, gross, net


def _alternatives(t, ticks, w, s, mark, risk, e, side, delay):
    interrupted = e >= w.cut
    if interrupted:
        e = _after_gap(t, ticks, w, e)
    if e is None or t[e] >= w.due:
        # No usable entry before the horizon. Pricing both legs at a later
        # returned mark would hide the entire missing exposure.
        missing = (
            np.nan,
            np.nan,
            np.nan,
            "unresolved",
            True,
            _gap_stamp(t, w),
            w.due,
            -risk,
            np.nan,
            np.nan,
        )
        return (np.nan, np.nan, True, *_EMPTY, *(missing * len(ARMS)))
    start, entry = int(t[e]), int(ticks[e])
    if interrupted:
        forced = _leg(t, ticks, w, e, side, delay, None, "gap", -risk)
        return (start, entry, True, *_EMPTY, *(forced * len(ARMS)))

    # No new order at or beyond the scheduled time exit. A trigger remains
    # recorded even when its delay makes it too late to beat that exit.
    gain = side * (ticks[e : min(w.deadline, w.cut)] - entry)
    n = len(gain)
    stop = _first(gain <= -risk)
    touch = _first(gain >= risk)
    actionable = touch < stop and t[e + touch] + delay < w.due
    state = _EMPTY
    if actionable:
        state = _state(t, gain, e, touch, s, side * (entry - mark), risk)

    def settle(j, reason, floor=-risk):
        at = int(t[e + j]) if j < n else None
        return _leg(t, ticks, w, e, side, delay, at, reason, floor)

    early = settle(min(stop, touch), "stop" if stop < touch else "target")
    target = _first(gain >= 2 * risk)
    static = settle(min(stop, target), "stop" if stop < target else "target")
    trail = static
    if actionable:
        # No resting target. The manager may switch on a jump through +2R.
        # Once activated, peak and floor depend only on the observed prefix.
        suffix = gain[touch:]
        floor = np.maximum.accumulate(suffix) - (3 * risk + 3) // 4
        cap = _first(suffix >= 3 * risk)
        hit = _first(suffix <= floor)
        j = min(hit, cap)
        level = int(floor[min(j, len(floor) - 1)])
        trail = settle(touch + j, "trail" if hit < cap else "target", level)
    return (start, entry, False, *state, *static, *early, *trail)


def _contact_window(day, t, p, s, mark, horizon):
    """Keep the original ten-minute window and reserve two hours only for V26."""
    if horizon == 600:
        return _window(day, t, p, s, s, mark / 4)
    if horizon == 7200:
        if not 27000 <= s <= 27009 or end(day, s) - s < horizon + 45:
            raise ValueError("Two-hour decisions require the 01:30 overnight clock")
    elif horizon != 1800 or not eligible(day, s, 30):
        raise ValueError("Insufficient runway before the session break")
    i = int(t.searchsorted(s))
    if i == len(t) or t[i] != s or p[i] != mark / 4:
        raise ValueError("Decision does not match an observed mark")
    due, limit = s + horizon, end(day, s)
    deadline = int(t.searchsorted(due))
    upper = min(deadline + 1, int(t.searchsorted(limit)))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    return _Window(due, deadline, limit, cut, gap)


def paths(day, raw, events, *, horizon=600):
    """One row per (date, decision second, market side, delay) on one day.

    raw starts with observed session seconds and ES prices in index points.
    events supplies date, s, approach d, mark and r in integer quarter ticks.
    horizon is seconds from the decision, 600 for V21, 1800 for V22–25
    and 7200 at V26's designated overnight clock.
    Only the management columns at touch_s are available to the exit model.
    All output prices use ticks. All cash amounts use integer cents.
    """
    horizon = _whole(horizon)
    if horizon not in HORIZONS:
        raise ValueError("Expected a hold of 600, 1800 or 7200 seconds")
    if (
        not isinstance(day, str)
        or date.fromisoformat(day).isoformat() != day
        or not events.columns.is_unique
        or not set(_INPUT).issubset(events.columns)
        or events.date.isna().any()
        or not events.date.eq(day).all()
        or events.s.duplicated().any()
    ):
        raise ValueError("Expected unique decision seconds for one ISO session date")
    t, p = _tape(np.asarray(raw))
    if len(t) and (t[-1] >= 82800 or p.max() >= 2**31):
        raise ValueError("Outside the session clock or price range")
    ticks = (4 * p).astype(np.int64)
    records = []
    for _, s, d, mark, risk in events[_INPUT].itertuples(index=False, name=None):
        s, d, mark, risk = map(_whole, (s, d, mark, risk))
        if d not in (-1, 1) or not 12 <= risk < 2**31:
            raise ValueError("Invalid approach or risk distance")
        w = _contact_window(day, t, p, s, mark, horizon)
        for delay in DELAYS:
            e = int(t.searchsorted(s + delay))
            for side in (1, -1):
                values = _alternatives(t, ticks, w, s, mark, risk, e, side, delay)
                records.append((day, s, side, delay, *values))
    return pd.DataFrame.from_records(records, columns=COLUMNS)
