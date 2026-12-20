"""Price-confirmed swing boundaries and their first opposite-side tests. No fills."""

from collections import Counter
from math import sqrt

import numpy as np
import pandas as pd

from . import m5_quality, m12_context, m12_swing
from .m2_sim import COST, USD
from .m5_exits import TICK, eligible, end
from .m12_execution import _tape
from .m12_swing import _history, _leg, _response
from .m13_execution import HOLD

KEY = ("date", "s", "d", "stage")
_FIELDS = (
    *KEY,
    "trigger",
    "mark",
    "level",
    "atr",
    "current_atr",
    "kind",
    "rule",
    "origin_s",
    "pivot_s",
    "turn_s",
    "band",
    "excursion",
    "base_trigger",
    "visit_s",
)
_LAGS = (15, 30, 90)
EXTRA = (
    "e_runway",
    "e_center",
    "e_sweep",
    "e_instant",
    "e_retest_seconds",
    "e_retest_extension",
    "e_retest_speed",
    "e_retest_eff",
    "e_retest_through",
    *(f"e_trend_{m}m{suffix}" for m in _LAGS for suffix in ("_ok", "")),
)
GEOMETRY = ("d", "atr", "current_atr", "stage", *m12_swing.FEATURES, *EXTRA)
FEATURES = GEOMETRY + m12_context.FEATURES
_COLUMNS = _FIELDS + m12_swing.FEATURES + EXTRA


def _contacts(p, start, atr):
    """Consume the latest confirmed boundary per direction on its first return."""
    # Freeze both widths at the extreme. Four round trips set the minimum
    # excursion even in the quietest markets. Faster execution never changes it.
    heights = (TICK * np.ceil(4 * np.maximum(COST / USD, atr) / TICK)).tolist()
    radii = (TICK * np.ceil(0.5 * atr / TICK)).tolist()
    prices, segments = p.tolist(), start.tolist()
    change = np.r_[True, (np.diff(p) != 0) | (atr[:-1] == 0)]
    pending, segment = {}, -1
    for i in np.flatnonzero((atr > 0) & change).tolist():
        if segments[i] != segment:
            pending.clear()
            segment = segments[i]
            high = low = i
            trend = 0
            continue

        price = prices[i]
        d = 1 if price > prices[i - 1] else -1
        if d in pending:
            base, pivot = pending[d]
            if d * (price - prices[pivot]) >= -radii[pivot]:
                del pending[d]
                yield i, d, base, pivot, heights[pivot], radii[pivot]

        if trend == 0:
            # The first confirmed leg provides an origin, never a test by itself.
            if price > prices[high]:
                high = i
            if price < prices[low]:
                low = i
            if price - prices[low] >= heights[low]:
                trend, origin, extreme = 1, low, i
            elif prices[high] - price >= heights[high]:
                trend, origin, extreme = -1, high, i
            continue

        retreat = trend * (prices[extreme] - price)
        if retreat < 0:
            extreme = i
        elif retreat >= heights[extreme]:
            pending[trend] = origin, extreme
            trend, origin, extreme = -trend, extreme, i


def _resolve(day, t, x, height, band, audit):
    """Indices relative to initial contact, within a single uninterrupted segment."""
    audit["contacts"] += 1
    # A jump through a boundary may resolve the visit on the same observed mark.
    crossings = np.flatnonzero(abs(x) >= height / 2)
    if not len(crossings):
        audit["primary_pending"] += 1
        return
    j = crossings[0]
    if not eligible(day, t[j], 30):
        audit["primary_late"] += 1
        return
    audit["primary"] += 1
    if x[j] < 0:
        yield j, 0, j, "sweep" if x[: j + 1].max() > band else "reject"
        return
    yield j, 0, j, "break"

    # The break itself supplied the separation. Only a fresh return from above
    # the far edge can now arm a retest. Never replace a previously emitted row.
    back = np.flatnonzero(x[j + 1 :] <= band)
    if not len(back):
        audit["retest_absent"] += 1
        return
    audit["retest_contacts"] += 1
    k = j + 1 + back[0]
    which = crossings.searchsorted(k)
    if which == len(crossings):
        audit["retest_pending"] += 1
        return
    last = crossings[which]
    if not eligible(day, t[last], 30):
        audit["retest_late"] += 1
        return
    audit["retests"] += 1
    yield j, k, last, "hold" if x[last] > 0 else "fail"


def _attacks(t, p, base, pivot, i, d, a, band):
    """Compare approach paths measured through the first visit only."""
    turn = pivot + np.argmin(d * p[pivot:i])
    attack = _leg(t, p, base, pivot, d, a)
    pullback = _leg(t, p, pivot, turn, -d, a)
    incoming = _leg(t, p, turn, i, d, a)
    old = int((p[pivot] - p[base]) / TICK)
    live = int((p[i] - p[turn]) / TICK)
    equal = live**2 * attack[0] == old**2 * incoming[0]
    speed = 0.0 if equal else (incoming[2] - attack[2]) / (incoming[2] + attack[2])
    efficiency = incoming[3] - attack[3]
    vote = 1 if min(speed, efficiency) > 0 else -1 if max(speed, efficiency) < 0 else 0
    touch = d * (p[i] - p[pivot])
    return t[turn], (
        *attack,
        *pullback,
        *incoming,
        speed,
        efficiency,
        vote,
        touch / a,
        float(touch > band),
    )


def _trends(t, p, left, j, d, a):
    """Signed departure from exponentially weighted, one-minute lagged observations."""
    lags = np.arange(1, _LAGS[-1] + 1)
    indices = t.searchsorted(t[j] - lags * 60, side="right") - 1
    for m in _LAGS:
        if indices[m - 1] < left:
            yield from (0, 0.0)
        else:
            weights = np.exp2(-2 * lags[:m] / m)
            move = np.average(p[j] - p[indices[:m]], weights=weights)
            yield from (1, d * move / (a * sqrt(m)))


def events(day, raw, *, audit=None):
    """Detect decisions on one M2 tape, before the independent minute-quality screen.

    Pass a Counter for aggregate watch diagnostics. No terminal watch status,
    time of a subsequent decision or realized trade count enters a decision row.
    """
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5 or (len(raw) and raw[-1, 0] >= 82800):
        raise ValueError("Expected session seconds, ES, NQ, RTY and VIX")
    if not len(raw):
        return pd.DataFrame(columns=_COLUMNS)
    t, p = _tape(raw)
    start, _, atr = _history(day, t, p)
    if audit is None:
        audit = Counter()
    rows = []
    for i, d, base, pivot, height, band in _contacts(p, start, atr):
        stop = start.searchsorted(start[i], side="right")
        level, a = p[pivot], atr[pivot]
        x = d * (p[i:stop] - level)
        for parent, revisit, last, kind in _resolve(day, t[i:stop], x, height, band, audit):
            k, j = i + revisit, i + last
            if not revisit:
                turn_s, attacks = _attacks(t, p, base, pivot, i, d, a, band)
                retest = (0, 0.0, 0.0, 0.0, 0)
                center = x[: last + 1].max() >= 0
            else:
                top = parent + np.argmax(x[parent:revisit])
                leg = _leg(t, p, i + top, k, -d, a)
                retest = (
                    t[k] - t[i + parent],
                    x[top] / a,
                    leg[2],
                    leg[3],
                    int(x[revisit] < -band),
                )
                center = x[revisit : last + 1].min() <= 0
            direction = 1 if x[last] > 0 else -1
            if k == j:
                at = x[last] / a
                response = (direction, 0, 0.0, 0.0, at, at, 0.0, 0.0)
            else:
                response = _response(t, p, k, j, d, level, band, a, direction)
            rows.append(
                (
                    day,
                    t[i],
                    d,
                    2 if revisit else 1,
                    t[j],
                    p[j],
                    level,
                    a,
                    atr[j],
                    kind,
                    d * direction,
                    t[base],
                    t[pivot],
                    turn_s,
                    band,
                    height,
                    t[i + parent],
                    t[k],
                    *attacks,
                    *response,
                    min(HOLD, end(day, t[j]) - 30 - t[j]) / HOLD,
                    int(center),
                    int(kind == "sweep"),
                    int(k == j),
                    *retest,
                    *_trends(t, p, start[j], j, d, atr[j]),
                )
            )
    out = pd.DataFrame(rows, columns=_COLUMNS)
    if len(out):
        audit["simultaneous"] += int(out.trigger.duplicated().sum())
        out.sort_values(["trigger", "s", "d", "stage"], inplace=True, ignore_index=True)
    return out


def screen(day, raw, events, seconds=False):
    """Check every contact and confirmation clock in the observed episode prefix."""
    if events.duplicated(list(KEY)).any() or not events.date.eq(day).all():
        raise ValueError("Duplicate or misdated decision")
    clocks = events[["s", "base_trigger", "visit_s", "trigger"]].to_numpy()
    indices = raw[:, 0].searchsorted(clocks)
    if (indices >= len(raw)).any() or not np.array_equal(raw[indices, 0], clocks):
        raise ValueError("Decision clock missing from tape")
    check = m5_quality.assess(day, raw, indices.ravel(), seconds=seconds)
    ok = check.ok.to_numpy().reshape(-1, 4).all(axis=1)
    quality = check.quality.to_numpy().reshape(-1, 4)[:, -1]
    return events.loc[ok].assign(quality=quality[ok]).reset_index(drop=True)
