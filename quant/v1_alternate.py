"""Independent SPY minute source for replaying the frozen V1 decisions."""

from pathlib import Path

import numpy as np
import pandas as pd

from .output import digest
from .sp_setup import COLS, NY, full_sessions
from .v1_bars import SNAPSHOTS

START, END = "2023-01-03", "2026-09-30"


def _prefixes(frame: pd.DataFrame, start: str, end: str) -> dict[str, np.ndarray]:
    """Keep every full XNYS date. Stop at the first missing, duplicate or invalid bar."""
    stamps = pd.DatetimeIndex(frame["timestamp"])
    if stamps.tz is None or stamps.hasnans or not stamps.is_monotonic_increasing:
        raise ValueError("Expected chronological, timezone-aware SPY timestamps")
    local = stamps.tz_convert(NY).tz_localize(None).as_unit("ns")
    if not local.equals(local.floor("min")):
        raise ValueError("Expected whole minute starts")

    bars = frame[COLS].set_axis(local)
    bars = bars.loc[~local.duplicated(keep=False)]
    dates = full_sessions(start, end)
    opens = pd.to_datetime(dates) + pd.Timedelta(hours=9, minutes=30)
    expected = opens.to_numpy()[:, None] + np.arange(390) * np.timedelta64(1, "m")
    values = bars.reindex(expected.ravel()).to_numpy(dtype=float)
    o, h, low, c, v = values.T
    good = (
        np.isfinite(values).all(axis=1)
        & (low > 0)
        & (low <= np.minimum(o, c))
        & (h >= np.maximum(o, c))
        & (v > 0)
        & (v == np.floor(v))
    )
    lengths = np.logical_and.accumulate(good.reshape(-1, 390), axis=1).sum(axis=1)
    cube = values.reshape(-1, 390, 5)
    return {d: rows[:n] for d, rows, n in zip(dates, cube, lengths, strict=True)}


def alternate_days(path: Path) -> dict[str, np.ndarray]:
    """Read the pinned raw SPY Parquet file in dollars per share and whole shares."""
    # This single-symbol export has no ticker or adjustment column. Identify it by content.
    if digest(path) != SNAPSHOTS["alpaca.parquet"]:
        raise ValueError("Expected the raw SPY Alpaca snapshot from docs/v1-bars.md")
    import duckdb  # Optional archive dependency.

    frame = duckdb.read_parquet(str(path)).df()
    return _prefixes(frame, START, END)
