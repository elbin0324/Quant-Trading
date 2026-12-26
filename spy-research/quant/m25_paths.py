"""Closing and overnight studies. Replace the fixed +2R target with a timed, stop-only exit."""

import numpy as np
import pandas as pd

from .m21_paths import _LEG, DELAYS, KEY, _contact_window, _leg, _whole
from .m21_traces import readback

STATIC = ["static_" + k for k in _LEG]


def _require(test, why):
    if not test:
        raise ValueError("Timed path: " + why)


def _timed(t, ticks, w, p, risk):
    """Keep irreversible submissions. A target never competes with the initial stop."""
    e = int(t.searchsorted(p.s + p.delay))
    if e >= w.cut:
        # A pre-arrival interruption forces the same recovery or unresolved
        # settlement in every V21 arm. There was no opportunity to set a target.
        _require(
            p.entry_gap and p.static_gap and p.static_reason in ("gap", "unresolved"),
            "missing interrupted entry",
        )
        return tuple(getattr(p, k) for k in STATIC)
    _require(
        not p.entry_gap and p.entry_s == t[e] and p.entry == ticks[e],
        "entry clock or reference differs",
    )
    gains = p.side * (ticks[e : min(w.cut, w.deadline)] - ticks[e])
    hits = np.flatnonzero(gains <= -risk)
    trigger = int(t[e + hits[0]]) if len(hits) else None
    return _leg(t, ticks, w, e, p.side, p.delay, trigger, "stop", -risk)


def convert(events, paths, traces, *, horizon=1800):
    """Convert all observations, including zero-signal dates, retaining both market sides.

    endpoint_s and endpoint are a descriptive, barrier-free reference. Both are
    missing unless a continuous path to the first mark at or after s+horizon exists.
    V25 uses the 1800-second closing interval. V26 uses 7200 seconds overnight.
    """
    horizon = _whole(horizon)
    _require(horizon in (1800, 7200), "expected closing or overnight horizon")
    clock = 77380 if horizon == 1800 else 27000
    _require(
        not events.duplicated("date").any()
        and events.s.between(clock, clock + 9).all()
        and events.d.isin((-1, 0, 1) if horizon == 1800 else (0, 1)).all()
        and events.r.ge(12).all()
        and events[["s", "r", "mark"]].mod(1).eq(0).all().all()
        and not paths.duplicated(KEY).any()
        and len(paths) == 4 * len(events),
        "expected one valid daily clock with four path keys",
    )
    lookup = {(p.date, p.s, p.side, p.delay): p for p in paths.itertuples(index=False)}
    rows = []
    ordered = events.sort_values("date").itertuples(index=False)
    for event, (day, s, offsets, changes) in zip(ordered, readback(traces), strict=True):
        _require(
            (event.date, event.s) == (day, s)
            and len(offsets) == len(changes)
            and all(type(v) is int for v in offsets + changes)
            and all(x < y for x, y in zip(offsets, offsets[1:])),
            "trace keys or observations",
        )
        t = np.array(offsets, dtype=np.int64) + s
        ticks = np.array(changes, dtype=np.int64) + int(event.mark)
        w = _contact_window(day, t, ticks / 4, s, event.mark, horizon)
        endpoint = (np.nan, np.nan)
        if w.deadline < w.cut:
            endpoint = (int(t[w.deadline]), int(ticks[w.deadline]))
            _require(w.due <= endpoint[0] <= w.due + 9, "endpoint outside scheduled window")
        for lag in DELAYS:
            for side in (1, -1):
                key = (day, s, side, lag)
                _require(key in lookup, "missing market side or delay")
                sale = _timed(t, ticks, w, lookup[key], int(event.r))
                rows.append((*key, *sale, *endpoint))
    cols = [*STATIC, "endpoint_s", "endpoint"]
    prices = pd.DataFrame.from_records(rows, columns=[*KEY, *cols])
    result = paths.copy()
    result[cols] = (
        paths[KEY].merge(prices, how="left", on=KEY, validate="1:1")[cols].set_axis(paths.index)
    )
    return result
