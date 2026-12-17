"""Prior ES session and week references from the private minute archive."""

from bisect import bisect_left
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from .m3_levels import PERIODS

Reference = tuple[str, float, int]


@lru_cache(maxsize=8)
def _history(folder: Path):
    """Save immutable daily snapshots as the chronological close sequence grows."""
    days, snapshots = [], []
    weeks, ema = {}, {}
    total = [0.0]
    for path in sorted(folder.glob("????-??-??.npy")):
        session = date.fromisoformat(path.stem)
        bars = np.load(path, allow_pickle=False)
        if not len(bars):
            continue
        high, low, close = float(bars[:, 2].max()), float(bars[:, 3].min()), float(bars[-1, 4])
        monday = session - timedelta(days=session.weekday())
        hi, lo = weeks.get(monday, (high, low))
        weeks[monday] = (max(high, hi), min(low, lo))
        levels = [
            ("prior_day_high", high, 5),
            ("prior_day_low", low, 5),
            ("prior_day_close", close, 5),
        ]
        days.append(session)
        total.append(total[-1] + close)
        for n in PERIODS:
            if len(days) < n:
                continue
            mean = (total[-1] - total[-1 - n]) / n
            if len(days) == n:
                ema[n] = mean
            else:
                ema[n] += 2 / (n + 1) * (close - ema[n])
            levels.extend(((f"ema_{n}_day", ema[n], 2), (f"sma_{n}_day", mean, 2)))
        snapshots.append(tuple(levels))
    return days, snapshots, weeks


def past(data: Path, day: str) -> tuple[Reference, ...]:
    """Return only levels known before this Eastern session, even on missing dates."""
    target = date.fromisoformat(day)
    days, snapshots, weeks = _history((data / "m3bars").resolve())
    i = bisect_left(days, target) - 1
    if i < 0 or (target - days[i]).days > 5:
        return ()
    prior = snapshots[i]
    week = weeks.get(target - timedelta(days=target.weekday() + 7))
    if week is None:
        return prior
    return prior + (("prior_week_high", week[0], 5), ("prior_week_low", week[1], 5))
