"""V25 closing pressure. One dated snapshot, two signed references and a frozen risk grid."""

from datetime import date
from functools import lru_cache
from math import ceil, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_quality
from .m12_context import CLOSE, OPEN
from .m12_execution import _tape
from .m12_swing import _history

WHEN = CLOSE - 1820
GRID = np.arange(OPEN, WHEN, 300)
TIMES = [f"grid_s_{n:02d}" for n in range(len(GRID))]
PRICES = [f"grid_tick_{n:02d}" for n in range(len(GRID))]
META = [
    "date",
    "s",
    "d",
    "mark",
    "r",
    "open_side",
    "prev_date",
    "prev_s",
    "prev_mark",
    "open_s",
    "open_mark",
    "quality",
    "prev_quality",
    "sum_sq",
    "sigma_ticks",
]
COLUMNS = [*META, *TIMES, *PRICES]
TERMINAL = (
    "calendar",
    "roll",
    "prior_calendar",
    "prior_roll",
    "prior_missing",
    "prior_clock",
    "prior_quality",
    "entry_clock",
    "entry_quality",
    "grid_clock",
    "grid_interrupted",
    "events",
)


@lru_cache(maxsize=16)
def _calendar(year):
    """Map each NYSE session to its actual predecessor, including early closes."""
    import exchange_calendars as xc

    market = xc.get_calendar("XNYS", start=f"{year - 1}-12-01", end=f"{year}-12-31")
    sessions = [d.date().isoformat() for d in market.sessions]
    return dict(zip(sessions[1:], sessions[:-1], strict=True))


def previous(day: str) -> str:
    """Immediate prior XNYS session. Eligibility and source availability are checked separately."""
    when = date.fromisoformat(day)
    if when.isoformat() != day or day not in _calendar(when.year):
        raise ValueError("Expected a scheduled NYSE session")
    return _calendar(when.year)[day]


def _admit(day):
    if day not in m5_quality._full_days(day[:4]):
        return "calendar", None
    if m5_quality.roll_window(day):
        return "roll", None
    prior = previous(day)
    if prior not in m5_quality._full_days(prior[:4]):
        return "prior_calendar", None
    if m5_quality.roll_window(prior):
        return "prior_roll", None
    return None, prior


def _close(day, data):
    source = data / "m2" / (day + ".npy")
    if not source.is_file():
        return "prior_missing", None
    raw = np.load(source, allow_pickle=False)
    t, p = _tape(raw)
    i = t.searchsorted(CLOSE) - 1
    if i < 0 or CLOSE - t[i] > 6:
        return "prior_clock", None
    check = m5_quality.assess(day, raw, [i], data=data)
    if not check.ok.iat[0]:
        return "prior_quality", None
    return None, (int(t[i]), int(4 * p[i]), check.quality.iat[0])


def _current(day, raw, data):
    t, p = _tape(raw)
    i = t.searchsorted(WHEN)
    if i >= len(t) or t[i] > WHEN + 9:
        return "entry_clock", None
    check = m5_quality.assess(day, raw, [i], data=data)
    if not check.ok.iat[0]:
        return "entry_quality", None
    anchors = t.searchsorted(GRID, side="right") - 1
    if anchors[0] < 0 or (GRID - t[anchors] > 9).any():
        return "grid_clock", None
    start, _, _ = _history(day, t[: i + 1], p[: i + 1])
    if start[i] > anchors[0]:
        return "grid_interrupted", None
    return None, (
        int(t[i]),
        int(4 * p[i]),
        check.quality.iat[0],
        t[anchors],
        (4 * p[anchors]).astype(np.int64),
    )


def events(day: str, raw: np.ndarray, data: Path = Path("data")):
    """Keep all recognized closing opportunities, including zero signs for either benchmark."""
    counts = dict.fromkeys((*TERMINAL, "zero_side", "zero_open"), 0)

    def finish(status, rows=()):
        counts[status] = 1
        result = pd.DataFrame(rows, columns=COLUMNS)
        result.attrs["counts"] = counts
        return result

    failure, prior = _admit(day)
    if failure:
        return finish(failure)
    failure, close = _close(prior, Path(data))
    if failure:
        return finish(failure)
    failure, snapshot = _current(day, np.asarray(raw), data)
    if failure:
        return finish(failure)
    prev_s, prev_mark, prev_quality = close
    s, mark, quality, grid_s, grid_tick = snapshot
    total = int((np.diff(grid_tick) ** 2).sum())
    sigma = sqrt(30 * total / 355)
    r = max(12, ceil(1.5 * sigma))
    d = int(np.sign(mark - prev_mark))
    open_side = int(np.sign(mark - grid_tick[0]))
    counts["zero_side"], counts["zero_open"] = int(d == 0), int(open_side == 0)
    row = (
        day,
        s,
        d,
        mark,
        r,
        open_side,
        prior,
        prev_s,
        prev_mark,
        grid_s[0],
        grid_tick[0],
        quality,
        prev_quality,
        total,
        sigma,
        *grid_s,
        *grid_tick,
    )
    return finish("events", [row])


def verify(frame):
    """Recompute both directions, elapsed grid times and risk using only public inputs."""
    if not frame.columns.is_unique or frame.date.duplicated().any():
        raise ValueError("Duplicate closing session or field")
    for day, prior in zip(frame.date, frame.prev_date, strict=True):
        if _admit(day) != (None, prior):
            raise ValueError("Missing, ineligible or non-adjacent session")
    numeric = [
        name
        for name in COLUMNS
        if name not in ("date", "prev_date", "quality", "prev_quality", "sigma_ticks")
    ]
    values = frame[numeric].to_numpy(float)
    if not np.isfinite(values).all() or (values % 1).any():
        raise ValueError("Expected integral clocks, tick marks and sums")
    times = frame[TIMES].to_numpy(np.int64)
    ticks = frame[PRICES].to_numpy(np.int64)
    total = np.square(np.diff(ticks, axis=1)).sum(axis=1)
    sigma = np.sqrt(30 * total / 355)
    if (
        not frame[["quality", "prev_quality"]].isin(("aligned", "unverified")).all().all()
        or not frame.s.between(WHEN, WHEN + 9).all()
        or not frame.prev_s.between(CLOSE - 6, CLOSE - 1).all()
        or (times > GRID).any()
        or (GRID - times > 9).any()
        or not frame.open_s.eq(times[:, 0]).all()
        or not frame.open_mark.eq(ticks[:, 0]).all()
        or (ticks <= 0).any()
        or not frame[["mark", "prev_mark"]].gt(0).all().all()
        or not frame.d.eq(np.sign(frame.mark - frame.prev_mark)).all()
        or not frame.open_side.eq(np.sign(frame.mark - frame.open_mark)).all()
        or not frame.sum_sq.eq(total).all()
        or not np.allclose(frame.sigma_ticks, sigma, atol=1e-10, rtol=0)
        or not frame.r.eq(np.maximum(12, np.ceil(1.5 * sigma))).all()
    ):
        raise ValueError("Closing anchors, directions or risk disagree")
    return True
