"""Decision-time cross-session ES context and signed interactions at V13 levels."""

from datetime import date
from typing import NamedTuple

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import end
from .m5_quality import roll_window
from .m12_context import CLOSE, OPEN
from .m12_execution import _tape
from .m12_swing import _history
from .m13_execution import HOLD
from .m13_grid import _ratio, _training

CLOCK = ("f_sin", "f_cos", "f_sin2", "f_cos2")
FEATURES = CLOCK + (
    "f_short_day",
    "f_prior_return",
    "f_location",
    "f_gap",
    "f_night",
    "f_open_night",
    "f_cash",
    "f_twap",
    "f_breadth",
    "f_hour",
    "f_volatility",
)
EVENTS = (
    "f_attack",
    "f_rule",
    "f_outside",
    "f_acceptance",
    "f_retest",
    "f_sweep",
    "f_volume",
    "f_efficiency",
    "f_body",
)
# Audit only. Never use availability indicators or raw outcomes as model inputs.
COVERAGE = ("has_prior", "has_gap", "has_night", "has_cash", "has_breadth", "has_hour")
REQUIRED = (
    "date",
    "trigger",
    "mark",
    "current_atr",
    "d",
    "stage",
    "rule",
    "level",
    "band",
    "visit_s",
    "g_eff",
    "e_sweep",
    "x_volume_ok",
    "x_volume_surge",
    "x_volume_pressure",
)


class Cash(NamedTuple):
    day: str
    opening: float
    high: float
    low: float
    close: float


def prior_cash(day, raw):
    """Summarize the prior scheduled session only if its cash hours are intact."""
    if raw is None or roll_window(day):
        return None
    t, p = _tape(raw)
    first, stop = t.searchsorted([OPEN, CLOSE])
    if first >= stop or t[first] - OPEN > MAX_GAP or CLOSE - t[stop - 1] > MAX_GAP:
        return None
    start, moved, _ = _history(day, t, p)
    if start[stop - 1] > first or t[stop - 1] - moved[stop - 1] >= 30:
        return None
    prices = p[first:stop]
    return Cash(day, prices[0], prices.max(), prices.min(), prices[-1])


def _market(day, raw, t, p, start, moved, atr, i, prior):
    """Shared terms on grid and event clocks. Missing observations contribute zero."""
    s, price, a = t[i], p[i], atr[i]
    angle = 2 * np.pi * s / 86400
    left = np.array([end(day, u) for u in s]) - s - 30
    out = dict(
        f_sin=np.sin(angle),
        f_cos=np.cos(angle),
        f_sin2=np.sin(2 * angle),
        f_cos2=np.cos(2 * angle),
        f_short_day=1 - np.minimum(1, left / HOLD),
        f_volatility=np.clip(np.log2(a), -2, 2),
    )
    # Integrate the last observed price over each elapsed interval in this segment.
    area = np.r_[0.0, np.cumsum(np.diff(t) * p[:-1])]
    duration = s - t[start[i]]
    mean = (area[i] - area[start[i]]) / duration
    out["f_twap"] = (price - mean) / (a * np.sqrt(duration / 60))

    h = t.searchsorted(s - 3600, side="right") - 1
    hour_ok = h >= start[i]
    h = np.maximum(0, h)
    nq, rty = (_ratio(q, t, start, h, i) for q in raw[:, 2:4].T)
    peer = p[h] * ((nq + rty) / 2 - 1)
    breadth_ok = hour_ok & np.isfinite(peer)
    unit = a * np.sqrt(60)
    out["f_hour"] = np.where(hour_ok, (price - p[h]) / unit, 0.0)
    out["f_breadth"] = np.where(breadth_ok, 2 * (peer - (price - p[h])) / unit, 0.0)
    out.update(has_breadth=breadth_ok, has_hour=hour_ok)

    # Stop the overnight move strictly before 09:30 and cash strictly before 16:00.
    evening, opening, close = t.searchsorted([60, OPEN, CLOSE])
    night = np.minimum(i, max(0, opening - 1))
    cash = np.minimum(i, max(0, close - 1))
    opening = min(opening, len(t) - 1)
    evening_ok = (t[evening] <= 60 + MAX_GAP) & (t[evening] - moved[evening] < 30)
    night_ok = (
        evening_ok
        & (night >= evening)
        & (t[night] < OPEN)
        & (np.minimum(s, OPEN) - t[night] <= MAX_GAP)
        & (t[night] - moved[night] < 30)
        & (start[night] <= evening)
    )
    cash_ok = (
        (t[opening] >= OPEN)
        & (t[opening] <= OPEN + MAX_GAP)
        & (cash >= opening)
        & (np.minimum(s, CLOSE) - t[cash] <= MAX_GAP)
        & (t[cash] - moved[cash] < 30)
        & (start[cash] <= opening)
    )
    out["f_night"] = np.where(night_ok, 200 * (p[night] / p[evening] - 1), 0.0)
    out["f_open_night"] = out["f_night"] * ((s >= OPEN) & (s < OPEN + 3600))
    out["f_cash"] = np.where(cash_ok, 200 * (p[cash] / p[opening] - 1), 0.0)
    out.update(has_night=night_ok, has_cash=cash_ok)

    out.update(has_prior=prior is not None, has_gap=prior is not None and evening_ok)
    out.update(f_prior_return=0.0, f_location=0.0, f_gap=0.0)
    if prior is not None:
        width = max(8, prior.high - prior.low)
        out["f_prior_return"] = 2 * (prior.close - prior.opening) / width
        out["f_location"] = (2 * price - prior.high - prior.low) / width
        if evening_ok:
            out["f_gap"] = 4 * (p[evening] - prior.close) / width
    return pd.DataFrame(out, columns=FEATURES + COVERAGE)


def _levels(t, p, start, ev, prior):
    """Orient each interaction toward the long. Use only the known visit and reaction."""
    visit = t.searchsorted(ev.visit_s)
    d, r, level, band = ev[["d", "rule", "level", "band"]].to_numpy().T
    if (
        not np.isin([d, r], [-1, 1]).all()
        or not ev.stage.isin([1, 2]).all()
        or not (ev.visit_s <= ev.trigger).all()
        or (t[visit] != ev.visit_s).any()
        or (band <= 0).any()
    ):
        raise ValueError("Invalid level observations")
    # The approach is visible, the visit itself and subsequent reaction are excluded.
    begin = np.maximum(start[visit], t.searchsorted(t[visit] - HOLD))
    share = np.array(
        [
            np.mean(abs(p[a:b] - boundary) <= w) if a < b else 0.0
            for a, b, boundary, w in zip(begin, visit, level, band, strict=True)
        ]
    )
    outside = False if prior is None else (level > prior.high) | (level < prior.low)
    matched = ev.x_volume_ok.to_numpy(bool)
    return np.column_stack(
        (
            d,
            r,
            r * outside,
            r * np.sqrt(10 * share),
            r * ev.stage.eq(2),
            r * ev.e_sweep,
            np.where(matched, r * ev.x_volume_surge, 0.0),
            3 * r * abs(ev.g_eff),
            np.where(matched, 3 * d * ev.x_volume_pressure, 0.0),
        )
    )


def observations(day, raw, levels, prior=None, *, train=False):
    """Return unlabelled grid samples and features aligned to the supplied V13 rows."""
    if prior is not None:
        age = (date.fromisoformat(day) - date.fromisoformat(prior.day)).days
        if not 1 <= age <= 4 or roll_window(prior.day):
            raise ValueError("Expected an earlier, non-roll cash reference")
    if raw.ndim != 2 or raw.shape[1] != 5 or not len(raw) or raw[-1, 0] >= 82800:
        raise ValueError("Expected a session of ES and peer observations")
    t, p = _tape(raw)
    start, moved, atr = _history(day, t, p)
    grid = _training(day, raw, t, atr) if train else np.empty(0, dtype=int)
    ev = levels.loc[:, REQUIRED]
    event = t.searchsorted(ev.trigger.to_numpy())
    if (
        not ev.date.eq(day).all()
        or (event == len(t)).any()
        or (t[event] != ev.trigger).any()
        or (p[event] != ev.mark).any()
        or (atr[event] <= 0).any()
        or (atr[event] != ev.current_atr).any()
    ):
        raise ValueError("Decision and tape disagree")
    i = np.r_[grid, event]
    if len(i):
        frame = _market(day, raw, t, p, start, moved, atr, i, prior)
    else:
        frame = pd.DataFrame(columns=FEATURES + COVERAGE, dtype=float)
    interactions = np.zeros((len(i), len(EVENTS)))
    if len(ev):
        interactions[len(grid) :] = _levels(t, p, start, ev, prior)
    frame[list(EVENTS)] = interactions
    predictors = list(FEATURES + EVENTS)
    frame[predictors] = frame[predictors].clip(-4, 4)
    if not np.isfinite(frame[predictors].to_numpy(float)).all():
        raise ValueError("Incomplete feature matrix")
    samples = frame.iloc[: len(grid)].assign(
        date=day, trigger=t[grid], mark=p[grid], current_atr=atr[grid]
    )
    observed = frame.iloc[len(grid) :].set_axis(levels.index)
    return samples, observed
