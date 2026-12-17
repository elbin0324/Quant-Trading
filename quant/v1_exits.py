"""SPY exit labels on one uninterrupted session prefix. Prices exclude all costs."""

from dataclasses import dataclass

import numpy as np

from .sp_setup import EPS, H, L, O

MISSING, STOP, TARGET, TIME = range(4)
REASONS = ("missing", "stop", "target", "time")


@dataclass(frozen=True)
class ExitMarks:
    """Bar indices refer to minute starts. Intrabar fills are known by minute end."""

    entry_px: np.ndarray
    exit_px: np.ndarray
    entry_at: np.ndarray
    exit_at: np.ndarray
    reason: np.ndarray
    intrabar: np.ndarray
    both: np.ndarray
    favorable_px: np.ndarray

    @property
    def valid(self):
        return np.asarray(self.reason != MISSING)


def mark_exits(bars, t, side, stop_cents, target_cents, horizon, *, delay=1) -> ExitMarks:
    """Mark independent actions, with t the exclusive minute cutoff for the decision.

    Supply one OHLCV session prefix from sp_setup.read_bars. The five action inputs
    broadcast together, e.g. t[:, None] against a vector of sides and horizons.
    Widths are positive whole cents from the reference open or +inf to disable.
    Entry is the open at t + delay. The scheduled exit is horizon opens later.
    Unknown legs get a NaN price and index -1. Never filter decisions by validity.
    """
    bars = np.asarray(bars, dtype=float)
    if bars.ndim != 2 or bars.shape[1] != 5 or len(bars) > 390:
        raise ValueError("Expected one session prefix of at most 390 OHLCV bars")
    t, side, stop, target, horizon = np.broadcast_arrays(t, side, stop_cents, target_cents, horizon)
    if delay not in (1, 2) or not ((t >= 0) & (t < 390) & (t == np.floor(t))).all():
        raise ValueError("Expected minute cutoffs in [0, 389] and delay 1 or 2")
    if not ((side == 1) | (side == -1)).all():
        raise ValueError("Expected side +1 or -1")
    if not ((horizon >= 1) & (horizon < 390) & (horizon == np.floor(horizon))).all():
        raise ValueError("Expected a positive whole-minute intraday horizon")
    for width in (stop, target):
        if not ((width > 0) & (width == np.floor(width))).all():
            raise ValueError("Expected positive whole cents or +inf for each barrier")

    # Never resume after a hole. A sentinel also covers an empty or truncated day.
    holes = np.flatnonzero(~np.isfinite(bars).all(axis=1))
    end = int(holes[0]) if holes.size else len(bars)
    prices = np.full((end + 1, 3), np.nan)
    prices[:end] = bars[:end, :3]
    entry = t.astype(int) + int(delay)
    entry_px = np.asarray(prices[np.minimum(entry, end), O])
    stop_px = entry_px - side * np.divide(stop, 100, dtype=float)
    target_px = entry_px + side * np.divide(target, 100, dtype=float)

    # The range includes the open, so it identifies the first candidate bar.
    # Resolve opening priority and the time limit on that bar alone.
    offsets = np.arange(int(horizon.max(initial=0)) + 1)
    path = np.minimum(entry[..., None] + offsets, end)
    direction = side[..., None]
    low, high = prices[path, L], prices[path, H]
    adverse = np.where(direction == 1, low, high)
    favorable = np.where(direction == 1, high, low)
    hit_stop = direction * (adverse - stop_px[..., None]) <= EPS
    hit_target = direction * (favorable - target_px[..., None]) >= 0.01 - EPS
    first = (hit_stop | hit_target | (offsets == horizon[..., None])).argmax(axis=-1)
    exit_at = entry + first
    opening = prices[np.minimum(exit_at, end), O]
    valid = np.isfinite(opening)
    open_stop = side * (opening - stop_px) <= EPS
    through_target = side * (opening - target_px)
    open_target = through_target >= 0.01 - EPS
    intrabar = valid & ~open_stop & ~open_target & (first < horizon)
    stopped = np.take_along_axis(hit_stop, first[..., None], axis=-1)[..., 0]
    targeted = np.take_along_axis(hit_target, first[..., None], axis=-1)[..., 0]
    both = intrabar & stopped & targeted

    # A stop gap gets the adverse open. A favorable gap never improves the target.
    reason = np.select(
        [~valid, open_stop, open_target, first == horizon, stopped],
        [MISSING, STOP, TARGET, TIME, STOP],
        default=TARGET,
    ).astype(np.int8)
    # Even a sub-cent move through the target at expiry gets no improvement.
    capped = (reason == TARGET) | ((reason == TIME) & (through_target > 0))
    exit_px = np.where(capped, target_px, np.where(intrabar, stop_px, opening))
    return ExitMarks(
        entry_px=entry_px,
        exit_px=exit_px,
        entry_at=np.where(entry < end, entry, -1),
        exit_at=np.where(valid, exit_at, -1),
        reason=reason,
        intrabar=np.asarray(intrabar),
        both=np.asarray(both),
        favorable_px=np.where(both, target_px, exit_px),
    )
