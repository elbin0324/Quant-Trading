"""Signal-time ES data checks, shared by training examples and entry decisions."""

from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP, sessions
from .m5_exits import STALE, end


@lru_cache(maxsize=16)
def _full_days(year):
    return frozenset(sessions(f"{year}-01-01", f"{year}-12-31"))


def roll_window(day):
    """Thursday through Wednesday preceding the nominal quarterly third Friday."""
    d = date.fromisoformat(day)
    friday = 15 + (4 - d.replace(day=15).weekday()) % 7
    return d.month % 3 == 0 and 2 <= friday - d.day <= 8


def _local(day, t, p, idx):
    delta = np.diff(p)
    moved = np.maximum.accumulate(np.where(np.r_[True, delta != 0], t, 0))
    # A new price after a frozen run starts its own warmup. A repeat still
    # belongs to the frozen run, even if another 180 seconds have elapsed.
    reset = np.r_[
        True,
        (np.diff(t) > MAX_GAP) | (abs(delta) > 0.005 * p[:-1]) | (t[1:] - moved[:-1] >= STALE),
    ]
    closed = t >= 82800
    if not end(day, 80100):
        closed |= (t >= 80100) & (t < 81000)
        reset[1:] |= (t[1:] >= 81000) & (t[:-1] < 81000)
    start = np.maximum.accumulate(np.where(reset, t, 0))
    return np.select(
        [closed[idx], t[idx] - moved[idx] >= 30, t[idx] - start[idx] < 1200],
        ["closed", "stale", "warmup"],
        default="pending",
    ).astype(object)


def _compare(bars, t, p, s, seconds):
    """Compare distinct 15-minute windows after each bar's two-second publication lag."""
    stop, back = np.unique((s - 2) // 60, return_inverse=True)
    if bars.ndim != 2 or bars.shape[1] != 6:
        raise ValueError("Expected minute, OHLC and volume")
    # Only completed minute labels m < stop may enter the comparison.
    prefix = bars[: bars[:, 0].searchsorted(stop[-1])]
    minutes = prefix[:, 0].astype(int)
    if (minutes != prefix[:, 0]).any() or (minutes < 0).any() or (np.diff(minutes) <= 0).any():
        raise ValueError("Expected unique and increasing whole session minutes")
    boundary = 60 * (minutes + 1)
    j = t.searchsorted(boundary, side="right" if seconds else "left") - 1
    close = prefix[:, 4]
    valid = (j >= 0) & (boundary - t[j] <= 6) & np.isfinite(close) & (close > 0)
    errors = np.full(stop[-1], np.nan)
    errors[minutes[valid]] = abs(close[valid] - p[j[valid]])
    windows = errors[stop[:, None] + np.arange(-15, 0)]
    enough = np.isfinite(windows).sum(axis=1) >= 10
    status = np.full(len(stop), "overlap", dtype=object)
    status[enough] = np.where(np.nanmedian(windows[enough], axis=1) <= 1.5, "aligned", "divergent")
    return status[back]


def assess(day, a, indices, *, seconds=False, data=Path("data")):
    """Return ok and quality in the requested order, with one row per ES index.

    a is the six-column session tape from m3_replay.tape. Only ES and the
    session clock are required here. 'unverified' means all local checks pass
    and no separate ES minute file is available. See docs/m5-quality.md.
    """
    idx = np.asarray(indices)
    if idx.ndim != 1:
        raise ValueError("Expected a vector of ES row indices")
    if not len(idx):
        return pd.DataFrame({"ok": np.empty(0, bool), "quality": np.empty(0, object)})
    if idx.dtype.kind not in "iu" or idx.min() < 0 or idx.max() >= len(a):
        raise ValueError("Invalid ES row index")
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Expected an ISO session date")
    if day not in _full_days(day[:4]):
        quality = np.full(len(idx), "closed", dtype=object)
    elif roll_window(day):
        quality = np.full(len(idx), "roll", dtype=object)
    else:
        t, p = a[: int(idx.max()) + 1, :2].T
        if (
            not np.isfinite(t).all()
            or (t != np.floor(t)).any()
            or (np.diff(t) <= 0).any()
            or t[0] < 0
            or not np.isfinite(p).all()
            or (p <= 0).any()
            or (p % 0.25 != 0).any()
        ):
            raise ValueError("Expected increasing whole seconds and valid ES tick prices")
        t = t.astype(int)
        quality = _local(day, t, p, idx)
        check = quality == "pending"
        if check.any():
            path = Path(data) / "m3bars" / f"{day}.npy"
            if path.is_file():
                bars = np.load(path, allow_pickle=False)
                quality[check] = _compare(bars, t, p, t[idx[check]], seconds)
            else:
                quality[check] = "unverified"
    ok = (quality == "aligned") | (quality == "unverified")
    return pd.DataFrame({"ok": ok, "quality": quality})
