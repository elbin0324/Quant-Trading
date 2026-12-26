"""Counterfactual exits from V15 first contact, holding entry and invalidation fixed."""

from math import ceil

import numpy as np
import pandas as pd

from .m5_exits import TICK, _continuous, _last_move, eligible, end
from .m12_execution import DELAYS, _settle, _tape, _Window

KEY = ["date", "s", "d"]
INPUT = [*KEY, "visit", "level", "excursion"]
ARMS = ("wide", "bridge")
SIDES = {"follow": 1, "fade": -1}
HOLD = 1800
FIELDS = ("exit_s", "exit", "reason", "gross", "trigger", "mark", "low", "high")
COLUMNS = [
    *KEY,
    *(
        f"{arm}_{prefix}_{side}_{k}"
        for arm in ARMS
        for prefix in DELAYS
        for side in SIDES
        for k in FIELDS
    ),
]


def _window(day, t, p, i):
    """Stop observing at the first unusable mark or after the common deadline fill."""
    s = t[i]
    due, limit = s + HOLD, end(day, s)
    deadline = t.searchsorted(due)
    upper = min(deadline + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    return _Window(due, deadline, limit, cut, gap)


def _exit(t, p, w, s, j, side, why, delay):
    """Both legs are committed even when the first observed hit precedes entry."""
    trigger, mark = (np.nan, np.nan) if j is None else (t[j], p[j])
    e = t.searchsorted(s + delay)
    if j is not None and trigger + delay < w.due:
        due = trigger + delay
        w = w._replace(due=due, deadline=t.searchsorted(due))
    else:
        why = "time"
    leg = _settle(t, p, w, e, delay, side, None)
    reason = why if leg.reason == "time" else leg.reason
    if leg.exit is None:
        low = high = np.nan
    else:
        observed = p[e : t.searchsorted(leg.exit_s) + 1]
        low, high = observed.min(), observed.max()
    return (leg.exit_s, leg.exit, reason, leg.gross, trigger, mark, low, high)


def _visit(day, t, p, row):
    s, d, h = int(row.s), int(row.d), row.excursion
    i = t.searchsorted(s)
    if (
        s != row.s
        or d != row.d
        or d not in (-1, 1)
        or not eligible(day, s, 30)
        or i == len(t)
        or t[i] != s
        or p[i] != row.visit
        or not np.isfinite([h, row.level]).all()
        or row.level <= 0
        or h <= 0
        or row.level % TICK
        or h % TICK
    ):
        raise ValueError("Invalid visit price, direction, scale or trading clock")
    b = TICK * ceil(h / (2 * TICK))
    if abs(row.visit - row.level) >= b or h <= b:
        raise ValueError("Expected an open first contact and wider favorable barrier")
    w = _window(day, t, p, i)
    # A first mark strictly after the deadline can fill a time exit, but cannot
    # initiate a new order. An earlier disruption terminates all monitoring.
    until = min(w.cut, t.searchsorted(w.due, side="right"))
    move = p[i:until] - row.level
    result = {}
    for arm in ARMS:
        target = h if arm == "wide" else b
        for name, sign in SIDES.items():
            side = d * sign
            x = side * move
            hits = np.flatnonzero((x <= -b) | (x >= target))
            j = i + hits[0] if len(hits) else None
            why = "time" if j is None else "stop" if x[hits[0]] < 0 else "target"
            for prefix, delay in DELAYS.items():
                values = _exit(t, p, w, s, j, side, why, delay)
                result.update(
                    (f"{arm}_{prefix}_{name}_{k}", v) for k, v in zip(FIELDS, values, strict=True)
                )
    for prefix, delay in DELAYS.items():
        e = t.searchsorted(s + delay)
        result[f"{prefix}_entry_s"], result[f"{prefix}_entry"] = (
            (t[e], p[e]) if e < w.cut else (np.nan, np.nan)
        )
    return result


def paths(day, raw, visits):
    """Rebuild both payoffs. Only the six INPUT columns can affect the paths.

    Return the shared entry marks too so callers can reconcile the V15 tape.
    """
    if visits.duplicated(KEY).any() or not visits.date.eq(day).all():
        raise ValueError("Expected unique visits on one date")
    t, p = _tape(raw)
    records = []
    for row in visits[INPUT].itertuples(index=False):
        result = _visit(day, t, p, row)
        records.append(dict(date=day, s=row.s, d=row.d, **result))
    extra = [f"{prefix}_{k}" for prefix in DELAYS for k in ("entry_s", "entry")]
    out = pd.DataFrame(records, columns=[*COLUMNS, *extra], index=visits.index)
    for k in out.select_dtypes(include="object"):
        if k != "date" and not k.endswith("_reason"):
            out[k] = out[k].astype(float)
    return out
