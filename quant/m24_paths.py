"""V24 one-minute review on the first outward sweep. No reversal or order cancellation."""

from math import log2

import numpy as np
import pandas as pd

from .m21_paths import _LEG, DELAYS, MANAGEMENT, _contact_window, _leg
from .m21_traces import readback

KEY = ["date", "s", "delay"]
FEATURES = [
    "is_open",
    "direction",
    "risk",
    "age",
    "sweep_depth",
    "response",
    "move",
    "fill_slip",
    "mae",
    "mfe",
    "giveback",
    "at_r",
    "efficiency",
    "recent",
]
COLUMNS = [
    *KEY,
    "d",
    "r",
    "eligible",
    "review_s",
    "review_mark",
    *FEATURES,
    "hold_gross",
    "hold_net",
    *("flat_" + k for k in _LEG),
    "gain",
]


def _require(test, why):
    if not test:
        raise ValueError("V24 review: " + why)


def _state(t, ticks, w, event, lag):
    """Read only the prefix through the first timely print. Existing triggers win ties."""
    s, d, risk = int(event.s), int(event.d), int(event.r)
    e = int(t.searchsorted(s + lag))
    j = int(t.searchsorted(s + 60))
    if j >= w.cut or t[j] > s + 69 or e >= j:
        return None
    gain = d * (ticks[e : j + 1] - ticks[e])
    peak = np.maximum.accumulate(gain)
    floor = np.where(peak >= risk, peak - (3 * risk + 3) // 4, -risk)
    if (gain <= floor).any() or (gain >= 3 * risk).any():
        return None
    old = max(e, int(t.searchsorted(t[j] - 15, side="right")) - 1)
    length = int(np.abs(np.diff(gain)).sum())
    at = int(t[j])
    mark = int(ticks[j])
    features = [
        int(event.kind == "open"),
        d,
        log2(risk / 12),
        (at - int(t[e])) / 60,
        d * (event.mark - event.level_tick) / event.band,
        d * (mark - event.level_tick) / event.band,
        d * (mark - event.mark) / risk,
        d * (int(ticks[e]) - event.mark) / risk,
        -int(gain.min()) / risk,
        int(peak[-1]) / risk,
        int(peak[-1] - gain[-1]) / risk,
        int(peak[-1] >= risk),
        int(gain[-1]) / max(1, length),
        d * (mark - int(ticks[old])) / risk,
    ]
    return e, at, mark, int(floor[-1]), np.clip(features, -4, 4)


def _review(t, ticks, w, event, p):
    state = _state(t, ticks, w, event, p.delay)
    keys = (p.date, p.s, p.delay, p.side, event.r)
    hold = (p.trail_gross, p.trail_net)
    if state is None:
        flat = tuple(getattr(p, "trail_" + k) for k in _LEG)
        return (*keys, False, *([np.nan] * (2 + len(FEATURES))), *hold, *flat, np.nan)
    e, at, mark, floor, x = state
    _require(
        not p.entry_gap
        and t[e] == p.entry_s
        and ticks[e] == p.entry
        and (pd.isna(p.trail_trigger_s) or p.trail_trigger_s > at)
        and (pd.isna(p.trail_exit_s) or p.trail_exit_s > at)
        and bool(x[FEATURES.index("at_r")]) == (pd.notna(p.touch_s) and p.touch_s <= at),
        "live state conflicts with the incumbent path",
    )
    flat = _leg(t, ticks, w, e, p.side, p.delay, at, "review", floor)
    gain = (p.trail_gross - flat[_LEG.index("gross")]) / 100
    return (*keys, True, at, mark, *x, *hold, *flat, gain)


def reviews(events, paths, traces):
    """One row per outward sweep and delay. gain is hold minus flatten in USD.

    Ineligible states have no model features or training gain. The two path
    outcomes coincide because there is no discretionary management action.
    """
    keys = ["date", "s"]
    _require(
        not events.duplicated(keys).any()
        and events.d.isin((-1, 1)).all()
        and events.kind.isin(["pre", "open"]).all()
        and events.r.ge(12).all()
        and events.band.ge(2).all()
        and (events.d * (events.mark - events.level_tick) >= events.band).all()
        and len(paths) == 4 * len(events)
        and not paths.duplicated([*KEY, "side"]).any(),
        "invalid event geometry or duplicate clocks",
    )
    lookup = {(p.date, p.s, p.side, p.delay): p for p in paths.itertuples(index=False)}
    rows = []
    ordered = events.sort_values(keys).itertuples(index=False)
    for event, (day, s, dt, dp) in zip(ordered, readback(traces), strict=True):
        _require(
            (event.date, event.s) == (day, s)
            and len(dt) == len(dp)
            and all(type(v) is int for v in dt + dp)
            and all(a < b for a, b in zip(dt, dt[1:])),
            "trace keys or observations",
        )
        t = np.array(dt, dtype=np.int64) + s
        ticks = np.array(dp, dtype=np.int64) + int(event.mark)
        w = _contact_window(day, t, ticks / 4, s, event.mark, 1800)
        for lag in DELAYS:
            _require(all((day, s, d, lag) in lookup for d in (-1, 1)), "incomplete paths")
            p = lookup[day, s, event.d, lag]
            rows.append(_review(t, ticks, w, event, p))
    return pd.DataFrame.from_records(rows, columns=COLUMNS)


def apply(paths, reviews, actions):
    """Return edited alternatives for the prescribed side. Never alter fixed legs."""
    a = actions[[*KEY, "eligible", "flatten"]]
    _require(
        len(a) == len(reviews)
        and len(paths) == 2 * len(a)
        and not paths.duplicated([*KEY, "side"]).any()
        and a.eligible.isin((0, 1)).all()
        and a.flatten.isin((0, 1)).all(),
        "invalid actions or path count",
    )
    joined = reviews.merge(a, on=KEY, validate="1:1", suffixes=("", "_action"))
    _require(
        len(joined) == len(a)
        and joined.eligible.eq(joined.eligible_action).all()
        and (joined.flatten <= joined.eligible).all()
        and joined.d.isin((-1, 1)).all(),
        "changed keys or action outside the review window",
    )
    index = pd.MultiIndex.from_frame(paths[[*KEY, "side"]])
    selected = pd.MultiIndex.from_frame(joined[[*KEY, "d"]])
    positions = index.get_indexer(selected)
    _require((positions >= 0).all(), "missing prescribed side")
    result = paths.reset_index(drop=True).copy()
    joined.index = positions
    take = joined.loc[joined.flatten.eq(1)]
    if not take.empty:
        original = result.loc[take.index]
        when = take.review_s
        _require(
            when.between(take.s + 60, take.s + 69).all()
            and take.flat_trigger_s.eq(when).all()
            and take.flat_due_s.eq(when + take.delay).all()
            and take.flat_reason.isin(["review", "gap", "unresolved"]).all()
            and original.entry_s.lt(when).all()
            and (original.trail_trigger_s.isna() | original.trail_trigger_s.gt(when)).all(),
            "would replace an earlier instruction",
        )
        # An earlier +1R order remains binding, including a trigger on this mark.
        early = original.early_trigger_s.isna() | original.early_trigger_s.gt(when)
        for key in _LEG:
            value = take["flat_" + key]
            result.loc[take.index, "trail_" + key] = value
            if key == "floor":
                value = -take.r
            result.loc[take.index[early], "early_" + key] = value.loc[early]
        # +1R reached after the liquidation instruction is no longer actionable.
        clear = original.touch_s.gt(when)
        result.loc[take.index[clear], ["touch_s", *MANAGEMENT]] = np.nan
    result.index = paths.index
    return result
