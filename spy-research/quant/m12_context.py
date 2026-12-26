"""Market context at each observed Model 12 decision. See docs/m12-context.md."""

from datetime import date

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m5_exits import STALE, TICK
from .m12_swing import _history

OPEN, CLOSE = 55800, 79200
CLOCK = ("x_clock_cash", "x_clock_sin", "x_clock_cos")
HISTORY = ("x_history_coverage", "x_history_tests", "x_history_crosses", "x_history_beyond")
PRICE = (
    "x_price_5m_ok",
    "x_price_30m_ok",
    "x_price_1m",
    "x_price_5m",
    "x_price_30m",
    "x_price_pressure",
    "x_price_pace",
    "x_price_location",
    "x_price_volatility",
)
LEVEL = (
    "x_level_count",
    "x_level_near",
    "x_level_prior_ok",
    "x_level_overnight_ok",
    "x_level_opening_ok",
    "x_level_sma_count",
    "x_level_break_room",
    "x_level_fade_room",
    "x_level_vwap_ok",
    "x_level_vwap",
)
VOLUME = (
    "x_volume_ok",
    "x_volume_surge",
    "x_volume_pressure",
    "x_volume_progress",
    "x_volume_change_ok",
    "x_volume_change",
)
PEER = (
    "x_peer_nq_ok",
    "x_peer_nq_gap",
    "x_peer_nq_change_ok",
    "x_peer_nq_change",
    "x_peer_rty_ok",
    "x_peer_rty_gap",
    "x_peer_rty_change_ok",
    "x_peer_rty_change",
    "x_peer_vix_ok",
    "x_peer_vix_easing",
    "x_peer_vix_level",
)
FEATURES = CLOCK + HISTORY + PRICE + LEVEL + VOLUME + PEER
PLACEBO = ("placebo_level_count", "placebo_level_near")


def _prior_visits(out, t, p, start, origin, level, band, atr, d):
    """A new attack needs fresh separation. Do not recount noisy band reentries."""
    left = np.maximum(start[origin], t.searchsorted(t[origin] - 5400))
    result = np.zeros((len(origin), 4))
    for k, (a, b) in enumerate(zip(left, origin)):
        if b <= a:
            continue
        x = d[k] * (p[a:b] - level[k])
        away = x <= -band[k] - atr[k]
        test = away[away | (x >= -band[k])]
        cross = away[away | (x > band[k])]
        result[k] = (
            (t[b] - t[a]) / 5400,
            np.log1p(np.count_nonzero(test[:-1] & ~test[1:])),
            np.log1p(np.count_nonzero(cross[:-1] & ~cross[1:])),
            np.mean(x > band[k]),
        )
    out.update(zip(HISTORY, result.T))


def _price(out, t, p, start, i, atr, d):
    left = t.searchsorted(t[i, None] - [60, 300, 1800], side="right") - 1
    valid = left >= start[i, None]
    j, k, h = np.maximum(0, left).T
    ok = valid[:, 1]
    out["x_price_5m_ok"] = ok
    out["x_price_30m_ok"] = valid[:, 2]
    out["x_price_1m"] = np.where(ok, d * (p[i] - p[j]) / atr, 0)
    out["x_price_5m"] = np.where(ok, d * (p[i] - p[k]) / (atr * np.sqrt(5)), 0)
    out["x_price_30m"] = np.where(valid[:, 2], d * (p[i] - p[h]) / (atr * np.sqrt(30)), 0)
    step = np.diff(p, prepend=p[0])
    moves = np.cumsum(step != 0)
    signs = np.cumsum(np.sign(step))
    sq = np.cumsum(step**2)
    current = moves[i] - moves[j]
    prior = moves[j] - moves[k]
    pressure = (signs[i] - signs[j]) / np.maximum(1, current)
    out["x_price_pressure"] = np.where(ok, d * pressure, 0)
    out["x_price_pace"] = np.where(ok, np.log2((1 + current) / (1 + prior / 4)), 0)
    spans = (p[a : b + 1] for a, b in zip(k, i))
    loc = [(2 * v[-1] - v.min() - v.max()) / max(TICK, np.ptp(v)) for v in spans]
    out["x_price_location"] = np.where(ok, d * loc, 0)
    out["x_price_volatility"] = np.where(ok, np.sqrt(sq[i] - sq[k]) / (atr * np.sqrt(5)), 0)


def _peers(out, raw, t, p, start, i, origin, pivot, turn, atr, d):
    for name, q in zip(("nq", "rty", "vix"), raw[:, 2:].T):
        vix = name == "vix"
        valid = np.isfinite(q) & (q > 0)
        q = np.where(valid, q, 1.0)
        broken = (start == np.arange(len(t))) | ~valid
        broken[1:] |= ~valid[:-1] | (abs(np.diff(q)) > q[:-1] * (0.05 if vix else 0.005))
        # A first record, a resumed feed or a bad quote cannot establish freshness.
        changed = ~broken & np.r_[False, np.diff(q) != 0]
        moved = np.maximum.accumulate(np.where(changed, t, -STALE))
        broken[1:] |= (t[1:] - moved[:-1] >= STALE) & changed[1:]
        began = np.maximum.accumulate(np.where(broken, t, -1))
        fresh = valid & (moved > began) & (t - moved < (90 if vix else 30))
        ok = fresh[pivot] & fresh[i] & (t[pivot] >= began[i])
        out[f"x_peer_{name}_ok"] = ok
        if vix:
            easing = d * np.log(q[pivot] / q[i]) * 100
            out["x_peer_vix_easing"] = np.where(ok, easing, 0)
            out["x_peer_vix_level"] = np.where(ok, np.log2(q[i] / 20), 0)
            continue

        def gap(a, b):
            unit = atr * np.sqrt(np.maximum(1, (t[b] - t[a]) / 60))
            return d * (p[a] * (q[b] / q[a] - 1) - (p[b] - p[a])) / unit

        paired = ok & fresh[origin] & fresh[turn] & (t[origin] >= began[i])
        out[f"x_peer_{name}_gap"] = np.where(ok, gap(pivot, i), 0)
        out[f"x_peer_{name}_change_ok"] = paired
        out[f"x_peer_{name}_change"] = np.where(paired, gap(turn, i) - gap(origin, pivot), 0)


def _minutes(t, p, bars, seconds):
    """Use the number of elapsed whole minutes as an index. Zero denotes no bar."""
    # Index u holds the bar with label u-1. No price from minute zero.
    closes = np.zeros(1381)
    matched = np.zeros((1381, 5))
    boundary = 60 * np.arange(1381)
    j = t.searchsorted(boundary, side="right" if seconds else "left") - 1
    valid = (j >= 0) & (boundary - t[j] <= 6) & (boundary >= 120)
    closes[valid] = p[j[valid]]
    if bars is None or not len(bars):
        return closes, matched
    if bars.ndim != 2 or bars.shape[1] != 6:
        raise ValueError("Expected ES minute, open, high, low, close and volume")
    bars = bars[: bars[:, 0].searchsorted((t[-1] - 2) // 60)]
    m = bars[:, 0].astype(int)
    if (m != bars[:, 0]).any() or (m < 0).any() or (np.diff(m) <= 0).any():
        raise ValueError("Invalid ES minute labels")
    o, hi, lo, c, v = bars[:, 1:].T
    ok = (
        np.isfinite(bars).all(axis=1)
        & (lo > 0)
        & (v > 0)
        & (hi >= np.maximum(o, c))
        & (lo <= np.minimum(o, c))
        & valid[m + 1]
        & (abs(c - closes[m + 1]) <= 1.5)
    )
    matched[m[ok] + 1] = bars[ok, 1:]
    return closes, matched


def _volume(out, matched, u, v, first, d, atr):
    """Two independent as-of lookups, at the current stage and at the first pivot."""

    def completed(m):
        x = matched[np.maximum(0, m[:, None] - np.arange(16))]
        vol = x[:, :, 4]
        n = (vol[:, 1:] > 0).sum(axis=1)
        ok = (m - 16 >= first) & (n >= 10) & (vol[:, :5] > 0).all(axis=1)
        ratio = vol[:, 0] * n / np.maximum(1.0, vol[:, 1:].sum(axis=1))
        return ok, np.where(ok, ratio, 1.0), x[:, :5]

    ok, ratio, x = completed(u)
    prior_ok, prior, _ = completed(v)
    o, hi, lo, c, qty = x.transpose(2, 0, 1)
    body = (c - o) / np.maximum(TICK, hi - lo)
    pressure = (body * qty).sum(axis=1) / np.maximum(1.0, qty.sum(axis=1))
    out["x_volume_ok"] = ok
    out["x_volume_surge"] = np.log2(ratio)
    out["x_volume_pressure"] = np.where(ok, d * pressure, 0)
    out["x_volume_progress"] = np.where(ok, d * (c[:, 0] - o[:, 0]) / (atr * ratio), 0)
    out["x_volume_change_ok"] = ok & prior_ok
    out["x_volume_change"] = np.where(ok & prior_ok, np.log2(ratio / prior), 0)


def _extremes(t, p, start, u, left, right, seconds):
    side = "right" if seconds else "left"
    a, b = t.searchsorted([left, right], side=side)
    if a >= b or t[a] - left > MAX_GAP or right - t[b - 1] > MAX_GAP or start[b - 1] > a:
        return np.full((len(u), 2), np.nan)
    return np.where((60 * u >= right)[:, None], [p[a:b].min(), p[a:b].max()], np.nan)


def _levels(
    out, day, t, p, start, u, first, closes, matched, previous, level, atr, d, band, seconds
):
    n = len(u)
    fixed = [v for key, v, _ in previous if key.startswith("prior_")]
    daily = [v for key, v, _ in previous if key.startswith(("ema_", "sma_"))]
    night = _extremes(t, p, start, u, 60, OPEN, seconds)
    opening = _extremes(t, p, start, u, OPEN, OPEN + 900, seconds)
    out["x_level_prior_ok"] = bool(fixed)
    out["x_level_overnight_ok"] = np.isfinite(night[:, 0])
    out["x_level_opening_ok"] = np.isfinite(opening[:, 0])
    means = []
    for count in (20, 50, 200):
        x = closes[np.maximum(0, u[:, None] - np.arange(count))]
        ok = (u - count >= first) & (x > 0).all(axis=1)
        means.append(np.where(ok, x.mean(axis=1), np.nan))
    out["x_level_sma_count"] = np.isfinite(means).sum(axis=0)

    x = matched[np.maximum(0, u[:, None] - np.arange(20))]
    qty = x[:, :, 4]
    ok = (u - 20 >= first) & (qty > 0).all(axis=1)
    typ = x[:, :, 1:4].mean(axis=2)
    vwap = (typ * qty).sum(axis=1) / np.maximum(1.0, qty.sum(axis=1))
    out["x_level_vwap_ok"] = ok
    out["x_level_vwap"] = np.where(ok, d * (level - vwap) / atr, 0)

    # Translate all references together on the same date. Include the nearest
    # round numbers for both maps, even when the displacement is large.
    shift = (3 if date.fromisoformat(day).toordinal() % 2 == 0 else -3) * atr
    rounds = 25 * np.rint(np.stack((level, level - shift), axis=1) / 25)
    families = (
        np.column_stack((np.broadcast_to(fixed, (n, len(fixed))), night, opening)),
        np.column_stack((np.broadcast_to(daily, (n, len(daily))), *means)),
        np.where(ok, vwap, np.nan)[:, None],
        np.column_stack((rounds, rounds + 25, rounds - 25)),
    )
    real, sham = np.zeros(n), np.zeros(n)
    ahead, behind = np.full(n, 8.0), np.full(n, 8.0)
    for refs in families:
        dist = refs - level[:, None]
        real += (abs(dist) <= band[:, None]).any(axis=1)
        sham += (abs(dist + shift[:, None]) <= band[:, None]).any(axis=1)
        units = d[:, None] * dist / atr[:, None]
        outside = abs(dist) > band[:, None]
        ahead = np.minimum(ahead, np.where(outside & (units > 0), units, 8).min(axis=1))
        behind = np.minimum(behind, np.where(outside & (units < 0), -units, 8).min(axis=1))
    out["x_level_count"] = real
    out["x_level_near"] = real > 0
    out["x_level_break_room"] = ahead
    out["x_level_fade_room"] = behind
    out["placebo_level_count"] = sham
    out["placebo_level_near"] = sham > 0


def features(day, raw, events, bars, previous, *, seconds=False):
    """Return context only. Exclude placebo_* from all model fits.

    raw contains session seconds, ES, NQ, RTY and VIX in that order. bars is
    the optional m3bars matrix. Supply m3_daily.past(data, day) for previous.
    """
    columns = FEATURES + PLACEBO
    if not len(events):
        return pd.DataFrame(index=events.index, columns=columns, dtype=float)
    if raw.ndim != 2 or raw.shape[1] != 5:
        raise ValueError("Expected five snapshot columns")
    clocks = events[["origin_s", "pivot_s", "turn_s", "s", "trigger"]].to_numpy().T
    raw = raw[: raw[:, 0].searchsorted(clocks[-1].max(), side="right")]
    t, p = raw[:, 0].astype(int), raw[:, 1]
    idx = t.searchsorted(clocks)
    if (
        not len(t)
        or (t != raw[:, 0]).any()
        or (np.diff(t) <= 0).any()
        or t[0] < 0
        or t[-1] >= 82800
        or (idx >= len(t)).any()
        or (t[idx] != clocks).any()
        or (np.diff(idx[:4], axis=0) <= 0).any()
        or (idx[-1] < idx[-2]).any()
    ):
        raise ValueError("Invalid event clocks")
    origin, pivot, turn, _, i = idx
    d, level, atr, band, mark = events[["d", "level", "atr", "band", "mark"]].to_numpy(float).T
    if (
        (events.date != day).any()
        or not np.isin(d, (-1, 1)).all()
        or not np.isfinite([p[i], d, level, atr, band]).all()
        or (p[i] != mark).any()
        or (p[pivot] != level).any()
        or (atr <= 0).any()
        or (band <= 0).any()
    ):
        raise ValueError("Invalid swing alignment or scale")
    start, _, _ = _history(day, t, p)
    if (origin < start[i]).any():
        raise ValueError("Interrupted swing path")
    phase = 2 * np.pi * t[i] / 86400
    out = {
        "x_clock_cash": (t[i] >= OPEN) & (t[i] < CLOSE),
        "x_clock_cos": np.cos(phase),
        "x_clock_sin": np.sin(phase),
    }
    _prior_visits(out, t, p, start, origin, level, band, atr, d)
    _price(out, t, p, start, i, atr, d)
    _peers(out, raw, t, p, start, i, origin, pivot, turn, atr, d)
    closes, matched = _minutes(t, p, bars, seconds)
    u, v = (t[i] - 2) // 60, (t[pivot] - 2) // 60
    first = np.maximum(1, (t[start[i]] + 59) // 60)
    _volume(out, matched, u, v, first, d, atr)
    _levels(
        out, day, t, p, start, u, first, closes, matched, previous, level, atr, d, band, seconds
    )
    for key in PRICE + VOLUME + PEER:
        out[key] = np.clip(out[key], -4.0, 4.0)
    out["x_level_vwap"] = np.clip(out["x_level_vwap"], -8, 8)
    result = pd.DataFrame(out, index=events.index, columns=columns, dtype=float)
    if not np.isfinite(result.to_numpy()).all():
        raise ValueError("Nonfinite context")
    return result
