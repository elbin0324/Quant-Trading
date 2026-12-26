"""Prefix-causal, price-relative features on a regular SPY decision grid.

Each column indexes a completed bar. Historical seasonality never uses the
current date. Volume-weighted candle direction is a proxy, not signed trades.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TIMES = np.arange(14, 380, 5)
HORIZONS = (15, 45, 90)
ZONE_D = (
    "room",
    "defense",
    "memory",
    "fatigue",
    "rejection",
    "acceptance",
    "pullback",
    "breakout",
    "retest",
    "interaction",
)
ZONE_U = ("contact", "strength", "freshness", "repeat", "cluster")
CTX_D = ("noise", "gapvol", "ma_bias", "prebreak", "prior5")
CTX_U = ("vix", "term", "vvix", "skew", "expiry")


@dataclass
class Panel:
    dates: np.ndarray
    times: np.ndarray
    valid: np.ndarray
    spot: np.ndarray
    risk: np.ndarray
    features: dict[str, np.ndarray]
    groups: dict[str, list[str]]
    y: np.ndarray | None = None

    def select(self, names, rows):
        """Flatten in row-major order so labels and market states align."""
        return np.stack([self.features[k][rows].reshape(-1) for k in names], axis=1)


def past_sum(x, lookback):
    """Prior scheduled rows [i-lookback, i). EXCLUDES today's row."""
    c = np.cumsum(np.r_[np.zeros_like(x[:1]), x], axis=0, dtype=np.float64)
    return c[:-1] - c[np.maximum(0, np.arange(len(x)) - lookback)]


def rolling(x, times, window):
    """Totals of up to window observations including each completed minute."""
    c = np.cumsum(np.c_[np.zeros_like(x[:, :1]), x], axis=1, dtype=np.float64)
    return c[:, times + 1] - c[:, np.maximum(0, times + 1 - window)]


def _seasonal(dret, volume, valid, times):
    """Forecast of local variability using only previous days and current prefix."""
    missing = ~valid
    # A skipped bar also invalidates that close-to-close observation's successor.
    observed = valid.copy()
    observed[:, 1:] &= ~missing[:, :-1]
    n = past_sum(observed, 40)
    prior_abs = past_sum(np.where(observed, np.minimum(np.abs(dret), 0.005), 0.0), 40)
    # One weak pseudo-observation per time of day, preventing division by zero.
    prior_abs = (prior_abs + 0.00030) / (n + 1.0)
    prior_volume = (past_sum(np.where(valid, volume, 0.0), 40) + 200_000.0) / (
        past_sum(valid, 40) + 1.0
    )
    sigma = prior_abs * np.sqrt(np.pi / 2)
    # Smooth the seasonal shape with neighboring minutes ON PREVIOUS DATES.
    nearby = np.arange(dret.shape[1])
    width = np.minimum(390, nearby + 3) - np.maximum(0, nearby - 2)
    sigma = rolling(sigma, np.minimum(389, nearby + 2), 5) / width
    sigma[:, -2:] = prior_abs[:, -2:] * np.sqrt(np.pi / 2)
    sigma = sigma.clip(0.00007, 0.01)
    basis = (np.abs(dret) * np.sqrt(np.pi / 2) / sigma).clip(0.0, 6.0)
    local = rolling(basis, times, 30) / np.minimum(times + 1, 30)
    elapsed = rolling(basis, times, 390) / (times + 1)
    adj = (0.30 + 0.45 * local + 0.25 * elapsed).clip(0.5, 4.0)
    # At the end of the day scale the available prior minutes back to 30.
    end = np.minimum(389, times + 31)
    variance = np.cumsum(sigma * sigma, axis=1)
    forecast = np.sqrt((variance[:, end] - variance[:, times + 1]) * 30 / (end - times - 1))
    return sigma, prior_volume, local, elapsed, adj, forecast


def _inputs(data, times):
    dates, bars, valid = (np.asarray(data[k]) for k in ("dates", "bars", "valid"))
    if (
        bars.shape != (len(dates), 390, 5)
        or valid.shape != bars.shape[:2]
        or not (np.diff(dates) > 0).all()
        or not (np.diff(times) > 0).all()
        or times.min() < 14
        or times.max() > 379
        or len(dates) == 0
    ):
        raise ValueError("Expected ordered full sessions and completed grid minutes 14..379")
    # Upstream contract carries the last close only for context after a gap.
    if not (np.isfinite(bars).all() and (bars[:, :, :4] > 0).all() and (bars[:, :, 4] >= 0).all()):
        raise ValueError("Malformed SPY bars")
    return dates, bars, valid.astype(bool)


def make_panel(data, zones=None, context=None, labels=True, *, times=TIMES):
    """Build all causal states, then optional labels in a separate operation."""
    times = np.asarray(times, int)
    dates, bars, valid = _inputs(data, times)
    opening, high, low, close, volume = np.moveaxis(bars, -1, 0)
    x = {}
    groups = {}
    spot = close[:, times]
    ready = np.logical_and.accumulate(valid, axis=1)[:, times] & (
        past_sum(valid.all(axis=1).astype(int), 40)[:, None] >= 20
    )

    def put(group, name, value):
        a = np.broadcast_to(value, spot.shape)
        if name in x or not np.isfinite(a).all():
            raise ValueError(f"Invalid or duplicate feature {name}")
        groups.setdefault(group, []).append(name)
        x[name] = a.clip(-6, 6).astype(np.float32)

    first = opening[:, :1]
    prev = np.concatenate([first, close[:, :-1]], axis=1)
    dret = np.log(close / prev)
    sigma, prior_v, local, elapsed, adj, forecast = _seasonal(dret, volume, valid, times)
    risk = spot * np.maximum(0.001, 1.4 * forecast * adj)
    day_sigma = np.sqrt((sigma**2).sum(axis=1, keepdims=True))
    price_scale = np.maximum(0.0005, forecast * adj)

    def move(h):
        vol = np.sqrt(rolling(sigma**2, times, h))
        return (rolling(dret, times, h) / np.maximum(vol * adj, 0.0001)).clip(-4.0, 4.0)

    def activity(h):
        return np.log((1 + rolling(volume, times, h)) / (1 + rolling(prior_v, times, h))).clip(
            -2.0, 2.0
        )

    def vwap(t):
        # Close-weighted minute turnover proxy avoids isolated high/low prints.
        amount = rolling(close * volume, t, 390)
        vol = rolling(volume, t, 390)
        return np.where(vol > 0.0, amount / np.maximum(vol, 1.0), first)

    m1, m5, m15, m45, total = (move(h) for h in (1, 5, 15, 45, 390))
    a5, a30 = activity(5), activity(30)
    loc = np.log(local.clip(0.1, 8))
    day = np.log(elapsed.clip(0.1, 8))
    vwap_now = vwap(times)
    stretch = (np.log(spot / vwap_now) / price_scale).clip(-4.0, 4.0)
    slope = (np.log(vwap_now / vwap(times - 10)) / price_scale).clip(-2.0, 2.0)
    prevclose = np.r_[first[:1], close[:-1, -1:]]
    prev_ok = np.r_[False, valid[:-1, -1]][:, None]
    gap = np.where(prev_ok, np.log(first / prevclose) / day_sigma, 0.0).clip(-3.0, 3.0)
    prior = np.r_[0.0, np.log(close[:-1, -1] / first[:-1, 0])][:, None]
    prior = np.where(prev_ok, prior / day_sigma, 0.0).clip(-4.0, 4.0)
    first30 = (
        np.log(close[:, np.minimum(times, 29)] / first)
        / np.sqrt(rolling(sigma**2, np.minimum(times, 29), 30))
        / adj
    ).clip(-4.0, 4.0)
    daystart = gap + 0.5 * first30
    # No fill direction inferred. The body is bounded by that bar's range.
    body = (close - opening) / np.maximum(high - low, 0.01)
    clv = (2.0 * close - high - low) / np.maximum(high - low, 0.01)

    def weighted(z, h):
        return rolling(z * volume, times, h) / np.maximum(1.0, rolling(volume, times, h))

    body5, body30, clv5 = weighted(body, 5), weighted(body, 30), weighted(clv, 5)
    efficiency = rolling(dret, times, 30) / np.maximum(1e-7, rolling(np.abs(dret), times, 30))
    late = ((times + 1 - 300) / 60).clip(0.0, 1.0)
    early = ((75 - times) / 45).clip(0.0, 1.0)
    trend = np.tanh(0.6 * total + 0.4 * stretch)
    impulse = np.tanh(0.5 * m15 + 0.5 * m5)
    # Sparse, economically distinct predictors for the small reference model.
    for key, value in {
        "session_move": total,
        "gap": gap,
        "recent": m15,
        "vwap_dist": stretch,
        "late_flow": daystart * late,
        "active_trend": trend * a30,
        "active_move": impulse * a5,
        "opening": early,
        "closing": late,
    }.items():
        put("flow", key, value)
    for key, value in {
        "m1": m1,
        "m5": m5,
        "m45": m45,
        "open30": first30,
        "vwap_slope": slope,
        "prev_session": prior,
        "candle5": body5,
        "candle30": body30,
        "clv5": clv5,
        "local_vol": loc,
        "day_vol": day,
        "activity5": a5,
        "activity30": a30,
        "abs_move": np.abs(total),
        "abs_recent": np.abs(m15),
        "clock": times / 390.0,
        "late_rebalance": (times >= 344).astype(float),
        "early_gap": gap * early,
        "late_session": total * late,
        "late_impulse": m15 * late,
        "volatile_trend": trend * day,
        "volatile_shock": impulse * loc,
        "extended": total * np.abs(total),
        "counter": m15 * np.abs(trend),
        "trending": total * np.abs(impulse),
        "gap_exhaustion": gap * np.abs(total),
        "pressure": body30 * a30,
        "active_stretch": stretch * a30,
        "efficiency": efficiency,
        "efficient_pressure": body30 * np.abs(efficiency),
        "pressure_imbalance": efficiency * np.abs(body5),
    }.items():
        put("price", key, value)

    def take(src, key):
        a = np.asarray(src[key])
        if a.shape != valid.shape:
            raise ValueError(f"Expected (D,390) for {key}")
        return a[:, times]

    if zones is not None:
        for key in (*ZONE_D, *ZONE_U):
            put("zones", f"z_{key}", take(zones, key))
        for key in ("breakout", "rejection", "acceptance", "pullback", "retest"):
            put("zones", f"z_active_{key}", x[f"z_{key}"] * a5)
        for key in ("contact", "strength", "repeat"):
            put("zones", f"z_trend_{key}", x[f"z_{key}"] * trend)
    if context is not None:
        for key in (*CTX_D, *CTX_U):
            put("context", f"c_{key}", take(context, key))
        for key in ("vix", "term", "expiry"):
            put("context", f"c_trend_{key}", x[f"c_{key}"] * trend)
        put("context", "c_activity_noise", x["c_noise"] * a30)
        put("context", "c_late_noise", x["c_noise"] * late)
        if zones is not None:
            for key in ("rejection", "breakout", "retest"):
                put("joint", f"j_term_{key}", x[f"z_{key}"] * x["c_term"])
                put("joint", f"j_noise_{key}", x[f"z_{key}"] * np.abs(x["c_noise"]))
    panel = Panel(dates, times.copy(), ready, spot, risk, x, groups)
    if labels:
        panel.y = make_labels(data, panel)
    return panel


def make_labels(data, panel):
    """Realized gross changes for hypothetical single-stop time exits in R."""
    from ..execution import paired_labels

    outcomes = []
    for horizon in HORIZONS:
        result = paired_labels(data, panel.times, panel.risk, hold=horizon)
        outcomes.append(np.stack([result[k] / panel.risk for k in ("long", "short")], axis=-1))
    return np.stack(outcomes, axis=-2)
