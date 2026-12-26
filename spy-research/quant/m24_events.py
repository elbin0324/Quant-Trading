"""V24 outward decisions. Admit every qualifying first sweep before a response exists."""

from collections import Counter
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_quality
from .m12_execution import _tape
from .m12_swing import _history
from .m23_events import META, RANGES, _breach, _range, _route

COLUMNS = META.copy()
TERMINAL = (
    "range_missing",
    "range_interrupted",
    "atr_missing",
    "watch_interrupted",
    "watch_tail",
    "no_sweep",
    "sweep_quality",
    "collision",
    "follow",
)


def events(day: str, raw: np.ndarray, data: Path = Path("data")):
    """Return a unique visit at the raw breach clock, with no response or financing screen."""
    raw = np.asarray(raw)
    t, p = _tape(raw)
    if len(t) and t[-1] >= 82800:
        raise ValueError("Snapshot outside the session")
    ticks = (4 * p).astype(np.int64)
    if len(t):
        start, _, atr = _history(day, t, p)
    else:
        start, atr = t, p
    counts = Counter(
        dict.fromkeys((*TERMINAL, "eligible", "swept", "pre_events", "open_events"), 0)
    )
    counts["watches"] = 2 * len(RANGES)
    rows = []
    for name, (left, end) in RANGES.items():
        failure, a, b = _range(t, start, atr, left, end)
        if failure:
            counts[failure] += 2
            continue
        counts["eligible"] += 2
        stop = start.searchsorted(start[b], side="right")
        scale = 4 * atr[b]
        band, risk = max(2, ceil(scale / 2)), max(12, ceil(2 * scale))
        low, high = int(ticks[a:b].min()), int(ticks[a:b].max())
        for d, level in ((1, high), (-1, low)):
            failure, i = _breach(t, ticks, b, stop, d, level, band)
            if failure:
                counts[failure] += 1
                continue
            counts["swept"] += 1
            check = m5_quality.assess(day, raw, [i], data=data)
            if not check.ok.iat[0]:
                counts["sweep_quality"] += 1
                continue
            rows.append(
                dict(
                    date=day,
                    s=int(t[i]),
                    d=d,
                    mark=int(ticks[i]),
                    r=risk,
                    rule=d,
                    level_tick=level,
                    band=band,
                    sweep_s=int(t[i]),
                    sweep_mark=int(ticks[i]),
                    kind=name,
                    freeze_s=int(t[b]),
                    high_tick=high,
                    low_tick=low,
                    atr_ticks=scale,
                    current_atr=atr[i],
                    sweep_quality=check.quality.iat[0],
                    quality=check.quality.iat[0],
                    collision=0,
                )
            )
    frame = pd.DataFrame(_route(rows, counts), columns=COLUMNS)
    counts["events"] = len(frame)
    if sum(counts[k] for k in TERMINAL) != counts["watches"]:
        raise ArithmeticError("Unaccounted outward sweep")
    frame.attrs["counts"] = dict(counts)
    return frame
