"""Causal ES swing returns and a single optional recheck. No fills or outcome screens."""

from __future__ import annotations

from math import ceil, sqrt

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import STALE, TICK, eligible, end
from .m5_market import _atr

LIFETIME = 1800
WAIT = 120
_KEYS = (
    "date",
    "s",
    "d",
    "stage",
    "trigger",
    "mark",
    "level",
    "atr",
    "kind",
    "rule",
    "origin_s",
    "pivot_s",
    "turn_s",
    "band",
)
_LEG = ("seconds", "size", "speed", "eff", "dip", "late")
_RESPONSE = (
    "g_decision",
    "g_wait_seconds",
    "g_move",
    "g_eff",
    "g_peak",
    "g_trough",
    "g_band_share",
    "g_side_share",
)
FEATURES = (
    *(f"g_{leg}_{metric}" for leg in ("attack", "pullback", "return") for metric in _LEG),
    "g_speed_change",
    "g_eff_change",
    "g_rule",
    "g_touch",
    "g_through",
    *_RESPONSE,
)


def _history(day, t, p):
    """Clock, most recent price change and range as of each mark."""
    delta = np.diff(p)
    moved = np.maximum.accumulate(np.where(np.r_[True, delta != 0], t, 0))
    closed = t < 60  # The first evening minute can still carry a previous closing price.
    if not end(day, 80100):
        closed |= (t >= 80100) & (t < 81000)
    reset = np.r_[
        True,
        closed[1:]
        | closed[:-1]
        | (np.diff(t) > MAX_GAP)
        | (abs(delta) > 0.005 * p[:-1])
        | (t[1:] - moved[:-1] >= STALE),
    ]
    start = np.maximum.accumulate(np.where(reset, np.arange(len(t)), 0))
    # Compute each estimate only once, from the preceding 20 whole minutes.
    # Never carry that estimate across a reset within the current minute.
    new = np.r_[True, np.diff(t // 60) != 0]
    first = np.flatnonzero(new)
    minute = new.cumsum() - 1
    a, ready = _atr(t, p, first, start)
    ok = ready[minute] & (start <= first[minute]) & (t - t[start] >= 1200)
    return start, moved, np.where(ok, a[minute], 0.0)


def _contacts(t, p, start, atr):
    """Yield first returns, with the origin and confirmed pivot known at each return."""
    # Flat observations cannot set a strict new extreme or make first contact.
    change = np.r_[True, (np.diff(p) != 0) | (atr[:-1] == 0)]
    indices = np.flatnonzero((atr > 0) & change)
    prices, ranges = p.tolist(), atr.tolist()
    segment = -1
    pending = {}
    for i in indices.tolist():
        if start[i] != segment:
            segment = start[i]
            pending.clear()
            high = low = i
            trend = 0
            continue

        price = prices[i]
        d = 1 if price > prices[i - 1] else -1
        if d in pending:
            base, pivot, radius = pending[d]
            if t[i] - t[pivot] > LIFETIME:
                del pending[d]
            elif d * (price - prices[pivot]) >= -radius:
                # No upper limit on penetration. A jump past the far edge counts.
                del pending[d]
                yield i, d, base, pivot, radius

        if trend == 0:
            # Seed the first leg without assuming an initial direction. Its
            # origin can anchor an attack but has no preceding attack of its own.
            if price > prices[high]:
                high = i
            if price < prices[low]:
                low = i
            if price - prices[low] >= max(1.0, 1.5 * ranges[low]):
                trend, origin, extreme = 1, low, i
            elif prices[high] - price >= max(1.0, 1.5 * ranges[high]):
                trend, origin, extreme = -1, high, i
            continue

        retreat = trend * (prices[extreme] - price)
        if retreat < 0:
            extreme = i
        elif retreat >= max(1.0, 1.5 * ranges[extreme]):
            # Differences are on the tick grid, so the threshold rounds up.
            radius = TICK * ceil(0.25 * ranges[extreme] / TICK)
            pending[trend] = origin, extreme, radius
            trend, origin, extreme = -trend, extreme, i


def _leg(t, p, left, right, d, a):
    """Net progress, speed, directional efficiency, giveback and late progress."""
    x = d * p[left : right + 1]
    duration = int(t[right] - t[left])
    size = x[-1] - x[0]
    dip = (np.maximum.accumulate(x) - x).max()
    middle = t.searchsorted(t[left] + duration // 2, side="right") - 1
    return (
        duration,
        size / a,
        size / (a * sqrt(duration / 60)),
        size / abs(np.diff(x)).sum(),
        dip / a,
        d * (p[right] - p[middle]) / size,
    )


def _recheck(t, p, start, moved, i, d, level, band):
    """The first sustained move through +120s, otherwise the next observed timeout."""
    until = t[i] + WAIT
    run = count = 0
    for j in range(i, len(t)):
        if start[j] != start[i]:
            return None
        offset = d * (p[j] - level)
        side = 1 if offset > band else -1 if offset < -band else 0
        if side != run:
            run, since, count = side, t[j], 0
        count += 1
        confirmed = run and count >= 5 and t[j] - since >= 18 and t[j] <= until
        if confirmed or t[j] >= until:
            if t[j] - moved[j] >= 30:
                return None
            return j, run if confirmed else 0
    return None


def _response(t, p, i, j, d, level, band, a, decision):
    """Integrate dwell only over intervals with both observed endpoints on one side."""
    x = d * (p[i : j + 1] - level)
    move = x[-1] - x[0]
    dt = np.diff(t[i : j + 1])
    duration = t[j] - t[i]

    def share(mask):
        return dt[mask[1:] & mask[:-1]].sum() / duration

    return (
        decision,
        duration,
        move / a,
        move / max(TICK, abs(np.diff(x)).sum()),
        x.max() / a,
        x.min() / a,
        share(abs(x) <= band),
        share(x > band) - share(x < -band),
    )


def events(day, raw):
    """Return observed stage rows in (s, d, stage) order on one five-column M2 tape.

    The caller supplies scheduled days and applies roll and minute-file checks.
    A parent is emitted without requiring a valid future check or executable path.
    """
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] != 5:
        raise ValueError("Expected seconds, ES, NQ, RTY and VIX")
    columns = [*_KEYS, *FEATURES]
    if not len(raw):
        return pd.DataFrame(columns=columns)
    t, p = raw[:, :2].astype(float).T
    if (
        not np.isfinite([t, p]).all()
        or (np.diff(t) <= 0).any()
        or (t % 1).any()
        or t[0] < 0
        or t[-1] >= 82800
        or (p <= 0).any()
        or (p % TICK).any()
    ):
        raise ValueError("Expected increasing session seconds and positive ES tick prices")
    t = t.astype(int)
    start, moved, atr = _history(day, t, p)
    rows = []
    for i, d, base, pivot, band in _contacts(t, p, start, atr):
        s = t[i]
        if not eligible(day, s, 10):
            continue
        level, a = p[pivot], atr[pivot]
        # The deepest intervening move so far need not be a confirmed pivot.
        turn = pivot + int(np.argmin(d * p[pivot:i]))
        attack = _leg(t, p, base, pivot, d, a)
        pullback = _leg(t, p, pivot, turn, -d, a)
        incoming = _leg(t, p, turn, i, d, a)
        # Equal distances squared per second can round to distinct speeds after
        # taking square roots. Compare the tick ratios exactly before voting.
        prior_ticks = int((p[pivot] - p[base]) / TICK)
        live_ticks = int((p[i] - p[turn]) / TICK)
        equal = live_ticks**2 * attack[0] == prior_ticks**2 * incoming[0]
        speed = 0.0 if equal else (incoming[2] - attack[2]) / (incoming[2] + attack[2])
        efficiency = incoming[3] - attack[3]
        vote = 1 if min(speed, efficiency) > 0 else -1 if max(speed, efficiency) < 0 else 0
        touch = d * (p[i] - level)
        geometry = (
            t[base],
            t[pivot],
            t[turn],
            band,
            *attack,
            *pullback,
            *incoming,
            speed,
            efficiency,
            vote,
            touch / a,
            float(touch > band),
        )
        rows.append(
            (
                day,
                s,
                d,
                0,
                s,
                p[i],
                level,
                a,
                "return",
                d * vote,
                *geometry,
                *((0.0,) * len(_RESPONSE)),
            )
        )
        later = _recheck(t, p, start, moved, i, d, level, band)
        if later is not None:
            j, decision = later
            kind = {1: "break", -1: "reject", 0: "timeout"}[decision]
            reaction = _response(t, p, i, j, d, level, band, a, decision)
            rows.append(
                (
                    day,
                    s,
                    d,
                    1,
                    t[j],
                    p[j],
                    level,
                    a,
                    kind,
                    d * decision,
                    *geometry,
                    *reaction,
                )
            )
    return pd.DataFrame(rows, columns=columns)
