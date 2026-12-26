"""Delayed one-MES outcomes for structural reactions and three matched exit controls."""

from math import ceil, isfinite

import numpy as np
import pandas as pd

from .m5_exits import TICK, _continuous, _last_move, eligible, end
from .m12_execution import COLUMNS as CORE
from .m12_execution import DELAYS, _settle, _tape, _Window

HOLD = 120 * 60
QUICK = 10 * 60
CONTROLS = ("quick", "target", "trail")
OUTCOMES = ("exit_s", "exit", "reason", "gross", "net")
COLUMNS = [
    *CORE,
    *(
        f"{prefix}_{name}_{control}_{field}"
        for prefix in DELAYS
        for name in ("long", "short")
        for control in CONTROLS
        for field in OUTCOMES
    ),
]


def distance(current_atr):
    """Freeze one risk unit using the minute range available at the decision."""
    if not isfinite(current_atr) or current_atr <= 0:
        raise ValueError("Expected a positive finite decision-time range")
    return TICK * ceil(min(20, max(8, 8 * current_atr)) / TICK)


def _windows(day, t, p, trigger, mark):
    if not eligible(day, trigger, 30):
        raise ValueError("Insufficient trading time at the decision")
    i = int(t.searchsorted(trigger))
    if i == len(t) or t[i] != trigger or p[i] != mark:
        raise ValueError("Decision does not match an observed mark")
    limit = end(day, trigger)
    due = min(int(trigger) + HOLD, limit - 30)
    deadline = int(t.searchsorted(due))
    upper = min(deadline + 1, int(t.searchsorted(limit)))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    # The short clock stops inspecting marks at its own deadline. Only a
    # disruption on or before that fill can preempt it.
    quick = int(trigger) + QUICK
    return (
        _Window(due, deadline, limit, cut, gap),
        _Window(quick, int(t.searchsorted(quick)), limit, cut, gap),
    )


def _trail(t, p, window, e, delay, side, pts, base):
    """Activate a one-risk-unit trail at +1R, preserving any earlier pending stop."""
    if e >= window.cut:
        return base
    move = side * (p[e : min(window.cut, window.deadline)] - p[e])
    peak = np.maximum.accumulate(move)
    hits = (peak >= pts) & (move <= peak - pts)
    j = int(hits.argmax())
    if not hits[j]:
        return base
    at = int(t[e + j])
    if base.stop_s is not None and base.stop_s < at:
        return base
    # A single lock at the first crossing reproduces the moving line. The
    # ordinary settlement engine handles order delays, ties and interruptions.
    locks = [(at, peak[j] - pts)]
    result = _settle(t, p, window, e, delay, side, pts, locks=locks)
    if result.reason == "stop":
        result = result._replace(reason="trail")
    return result


def paths(day, raw, events):
    """Price both sides, retaining cancellations and incomplete trades.

    The first 51 columns match the Model 12 schema. Only pts is known at
    decision time. Every n_ and z_ column is a future execution outcome.
    """
    records = []
    if len(events):
        if "date" in events and not events.date.eq(day).all():
            raise ValueError("Expected a single session")
        t, p = _tape(raw)
        fields = events[["trigger", "mark", "current_atr"]]
        for trigger, mark, atr in fields.itertuples(index=False, name=None):
            pts = distance(atr)
            window, quick = _windows(day, t, p, trigger, mark)
            row, controls = [pts], []
            for delay in DELAYS.values():
                e = int(t.searchsorted(trigger + delay))
                row.extend((int(t[e]), float(p[e])) if e < window.cut else (None, None))
                for side in (1, -1):
                    base = _settle(t, p, window, e, delay, side, pts)
                    row.extend(base[:-1])
                    controls.extend(_settle(t, p, quick, e, delay, side, pts)[:5])
                    controls.extend(_settle(t, p, window, e, delay, side, pts, pts)[:5])
                    controls.extend(_trail(t, p, window, e, delay, side, pts, base)[:5])
                row.extend(_settle(t, p, window, e, delay, 1, None)[:5])
            records.append(row + controls)
    frame = pd.DataFrame(records, index=events.index, columns=COLUMNS)
    for key in frame.select_dtypes(include="object"):
        if not key.endswith("_reason"):
            frame[key] = frame[key].astype(float)
    return frame
