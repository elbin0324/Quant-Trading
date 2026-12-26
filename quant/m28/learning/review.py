"""One optional decision during a stopped 90- or 180-minute SPY position.

The value of holding is the gross price change between two fully specified
orders. Both have one exit ticket, the same entry and the same live protection.
A review never uses future outcomes to choose the actual exit.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..execution import expected_cost, paired_labels
from .features import HORIZONS


@dataclass
class Review:
    day: np.ndarray
    index: np.ndarray
    side: np.ndarray
    names: list[str]
    x: np.ndarray
    y: np.ndarray | None
    after: int
    delay: int


ENTRY_FIELDS = (
    "session_move",
    "gap",
    "recent",
    "active_trend",
    "candle30",
    "z_defense",
    "z_room",
    "c_noise",
    "c_prebreak",
)
CURRENT_FIELDS = ENTRY_FIELDS + (
    "m5",
    "vwap_dist",
    "open30",
    "active_move",
    "closing",
    "z_rejection",
    "z_breakout",
    "z_retest",
    "c_term",
)


def states(data, panel, *, after=45, delay=2, labels=True):
    """Use only the path through t+after inclusive when building inputs.

    Review only where the original decision and the current decision lie on
    the same five-minute grid and protection has not yet triggered.
    """
    if after not in (45, 90) or not 1 <= delay < after:
        raise ValueError("Delay must be shorter than the review interval")
    if labels and (delay != 2 or panel.y is None):
        raise ValueError("Only the ordinary delayed replay has fitted labels")
    grid = panel.times
    i = np.flatnonzero(np.isin(grid + after, grid))
    j = np.searchsorted(grid, grid[i] + after)
    t = grid[i]
    bars = data["bars"]
    entry = bars[:, t + delay, 0]
    length = after - delay + 1
    lower, upper, highest, lowest = [
        op(
            np.lib.stride_tricks.sliding_window_view(bars[:, :, column], length, axis=1)[
                :, t + delay
            ],
            axis=2,
        )
        for column, op in ((2, np.min), (1, np.max), (3, np.max), (3, np.min))
    ]
    r = panel.risk[:, i]
    ready = panel.valid[:, i] & panel.valid[:, j]
    long_stop = np.floor((entry - r) * 100.0 + 1e-8) * 0.01
    short_stop = np.ceil((entry + r) * 100.0 - 1e-8) * 0.01
    has_position = np.stack([lower > long_stop + 1e-8, upper < short_stop - 1e-8], axis=-1)
    day, col, side_id = np.where(ready[:, :, None] & has_position)
    here, now = (day, i[col]), (day, j[col])
    side = 1 - 2 * side_id
    p = entry[day, col]
    scale = r[day, col]
    high = highest[day, col]
    low = lowest[day, col]
    mark = side * (panel.spot[now] - p) / scale
    peak = np.maximum(0.0, np.where(side > 0, high - p, p - low) / scale)
    adverse = np.maximum(0.0, np.where(side > 0, p - low, high - p) / scale)
    basis = {
        "side": side,
        "gain": mark,
        "peak": peak,
        "adverse": adverse,
        "entry_drift": side * (p - panel.spot[here]) / scale,
        "risk_ratio": np.log(panel.risk[now] / scale),
        "giveback": peak - mark,
        "remaining": np.minimum(1.0, (389 - grid[now[1]] - delay) / after),
        "gain_x_vol": mark * panel.features["day_vol"][now],
        "gain_x_activity": mark * panel.features["activity30"][now],
    }
    for stem, at, keys in (("entry", here, ENTRY_FIELDS), ("now", now, CURRENT_FIELDS)):
        for k in keys:
            basis[f"{stem}_{k}"] = side * panel.features[k][at]
    x = np.column_stack(list(basis.values())).astype(np.float32)
    if not np.isfinite(x).all():
        raise ValueError("Malformed review state")
    y = None
    if labels:
        if after == 45:
            future = panel.y[day, i[col], HORIZONS.index(90), side_id]
        else:
            extra = paired_labels(data, panel.times, panel.risk, hold=180)
            future = np.where(side_id == 0, extra["long"][here], extra["short"][here]) / scale
        y = future - panel.y[day, i[col], HORIZONS.index(after), side_id]
    return Review(day, i[col], side, list(basis), x, y, after, delay)


def fit_reviews(panel, review, *, first=2015, last=2021):
    """Shrink a paired holding advantage toward zero at each annual refit."""
    if review.y is None:
        raise ValueError("Provide matched stop outcomes for fitting")
    years = panel.dates[review.day] // 10000
    models = {}
    for year in range(first, last + 1):
        mask = (years < year) & np.isfinite(review.y)
        days, inverse, counts = np.unique(review.day[mask], return_inverse=True, return_counts=True)
        if len(days) < 200:
            raise ValueError("Need at least 200 previous sessions with eligible reviews")
        x = review.x[mask].astype(float)
        y = review.y[mask].clip(-4.0, 4.0)
        w = np.exp2((years[mask] - year + 1.0) / 4.0) / counts[inverse]
        w /= w.sum()
        mu = w @ x
        x -= mu
        sd = np.sqrt(w @ (x**2)).clip(0.025, None)
        x /= sd
        np.clip(x, -4.0, 4.0, out=x)
        x0, y0 = w @ x, w @ y
        x -= x0
        root = np.sqrt(w)
        x *= root[:, None]
        coef = np.linalg.solve(x.T @ x + 0.45 * np.eye(x.shape[1]), x.T @ ((y - y0) * root))
        models[str(year)] = dict(
            names=review.names,
            mean=mu.tolist(),
            scale=sd.tolist(),
            coef=coef.tolist(),
            intercept=float(y0 - x0 @ coef),
            last=int(panel.dates[days[-1]]),
            n=len(y),
            dates=len(days),
            after=review.after,
        )
    return models


def decisions(panel, review, models):
    """A nonfinite estimate means no available review at the indicated clock."""
    values = np.full((*panel.valid.shape, 2), np.nan)
    years = panel.dates[review.day] // 10000
    for key, fit in models.items():
        if (
            fit["names"] != review.names
            or fit["after"] != review.after
            or fit["last"] // 10000 >= int(key)
        ):
            raise ValueError("Review data or chronological boundary mismatch")
        rows = years == int(key)
        z = np.clip((review.x[rows] - fit["mean"]) / fit["scale"], -4.0, 4.0)
        d = review.day[rows]
        k = review.index[rows]
        s = (1 - review.side[rows]) // 2
        values[d, k, s] = (z @ fit["coef"] + fit["intercept"]) * panel.risk[d, k]
    return values


def amend(panel, orders, values, *, after=45, buffered=False):
    """Issue a separate conditional flag, consulted only at review time."""
    d, t, s = [orders[k].to_numpy(int) for k in ("day", "t", "side")]
    k = np.searchsorted(panel.times, t)
    if after not in (45, 90) or not (panel.times[k] == t).all() or not (orders.hold == 90).all():
        raise ValueError("Expected 90-minute grid proposals")
    value = values[d, k, (1 - s) // 2]
    hurdle = expected_cost(panel.spot[d, k], panel.risk[d, k]) if buffered else 0.0
    close = np.isfinite(value) & (value < -hurdle)
    # The maximum holding period depends only on calendar time. All positions
    # keep protection and the EOD cap, including those closed before review.
    hold = np.where(np.isin(t + after, panel.times), after * 2, 90)
    return orders.assign(hold=hold, review_after=after, review_exit=close)
