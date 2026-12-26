"""Delayed long and short MES proxy outcomes on predeclared half-hour ES clocks."""

import numpy as np
import pandas as pd

from .m5_exits import TICK, _continuous, _last_move, end
from .m12_execution import DELAYS, _settle, _tape, _Window

KEY = ["date", "s"]
INPUT = [*KEY, "mark_s", "mark", "pts"]
HOLD = 1790
SIDES = {"long": 1, "short": -1}
FIELDS = ("exit_s", "exit", "reason", "gross", "trigger", "mark", "low", "high", "stop")
COLUMNS = [
    *KEY,
    *(
        f"{pre}_{k}"
        for pre in DELAYS
        for k in ("entry_s", "entry", *(f"{side}_{field}" for side in SIDES for field in FIELDS))
    ),
]


def _window(day, t, p, s, mark_s, mark, pts):
    limit = end(day, s)
    if not 3600 <= s <= 79200 or s % 1800 or limit - s < 1800 or not 4 <= pts <= 20 or pts % TICK:
        raise ValueError("Invalid half-hour anchor, stop or session runway")
    i = t.searchsorted(s, side="right") - 1
    if i < 0 or t[i] != mark_s or p[i] != mark or s - mark_s > 6:
        raise ValueError("Clock must use the latest timely observed ES mark")
    due = s + HOLD
    deadline = t.searchsorted(due)
    upper = min(deadline + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    return _Window(due, deadline, limit, cut, gap)


def _leg(t, p, w, e, delay, side, pts):
    """Freeze the stop at the actual delayed fill. Monitor only until the scheduled exit."""
    trigger = mark = stop = np.nan
    fired = False
    if e < w.cut:
        stop = p[e] - side * pts
        until = min(w.cut, t.searchsorted(w.due, side="right"))
        hit = np.flatnonzero(side * (p[e + 1 : until] - stop) <= 0)
        if len(hit):
            j = e + 1 + hit[0]
            trigger, mark = t[j], p[j]
            if trigger + delay < w.due:
                fired = True
                due = trigger + delay
                w = w._replace(due=due, deadline=t.searchsorted(due))
    # A pending protective order uses full latency on both legs. An interruption
    # can preempt the order, including during either delay.
    leg = _settle(t, p, w, e, delay, side, None)
    reason = "stop" if fired and leg.reason == "time" else leg.reason
    if leg.exit is None:
        low = high = np.nan
    else:
        observed = p[e : t.searchsorted(leg.exit_s) + 1]
        low, high = observed.min(), observed.max()
    return (leg.exit_s, leg.exit, reason, leg.gross, trigger, mark, low, high, stop)


def paths(day, raw, clock):
    """Price both sides of every valid slot. The complete clock is not required."""
    if clock.duplicated(KEY).any() or not clock.date.eq(day).all():
        raise ValueError("Expected distinct anchors for one session")
    t, p = _tape(raw)
    rows = []
    for _, s, mark_s, mark, pts in clock[INPUT].itertuples(index=False, name=None):
        w = _window(day, t, p, s, mark_s, mark, pts)
        result = [day, s]
        for delay in DELAYS.values():
            e = t.searchsorted(s + delay)
            result.extend((t[e], p[e]) if e < w.cut else (np.nan, np.nan))
            for side in SIDES.values():
                result.extend(_leg(t, p, w, e, delay, side, pts))
        rows.append(result)
    frame = pd.DataFrame(rows, index=clock.index, columns=COLUMNS)
    for k in frame.select_dtypes(include="object"):
        if k != "date" and not k.endswith("_reason"):
            frame[k] = frame[k].astype(float)
    return frame
