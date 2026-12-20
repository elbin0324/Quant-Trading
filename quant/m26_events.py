"""Overnight decisions from the immediately preceding session's classified NQ volume."""

from math import ceil, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_quality
from .m12_execution import _tape
from .m12_swing import _history
from .m25_events import _admit

START, END = 76500, 80100  # 15:15 through 16:15 Eastern on the prior session.
WHEN = 27000
GRID = np.arange(21600, WHEN, 300)
MINUTES = np.arange(START // 60, END // 60)
TIMES = [f"grid_s_{n:02d}" for n in range(len(GRID))]
PRICES = [f"grid_tick_{n:02d}" for n in range(len(GRID))]
QUALITY = ["quality", "prev_quality", "open_quality"]
FLOW = [
    "nq_minutes",
    "nq_estimated",
    "nq_volume",
    "nq_buy",
    "nq_sell",
    "nq_delta",
    "nq_mark",
    "nq_close",
]
COLUMNS = [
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
    *QUALITY,
    *FLOW,
    "sum_sq",
    "sigma_ticks",
    *TIMES,
    *PRICES,
]
TERMINAL = (
    "calendar",
    "roll",
    "prior_calendar",
    "prior_roll",
    "prior_missing",
    "prior_clock",
    "prior_quality",
    "prior_interrupted",
    "flow_missing",
    "flow_incomplete",
    "flow_estimated",
    "flow_invalid",
    "flow_disagreement",
    "entry_clock",
    "entry_quality",
    "grid_clock",
    "grid_interrupted",
    "events",
)


def _flow(day, data, reference):
    """All sixty minutes must be classified. A residual can remain unclassified."""
    file = data / "m4flow" / (day + ".npy")
    if not file.is_file():
        return "flow_missing", None
    a = np.load(file, allow_pickle=False)
    if a.ndim != 2 or a.shape[1] != 9:
        return "flow_invalid", None
    hour = a[(a[:, 0] >= MINUTES[0]) & (a[:, 0] <= MINUTES[-1])]
    if not np.array_equal(hour[:, 0], MINUTES):
        return "flow_incomplete", None
    if (hour[:, 8] == 1).any():
        return "flow_estimated", None
    vol, buy, sell, delta = hour[:, 3:7].T
    if (
        not np.isfinite(hour).all()
        or (hour[:, 8] != 0).any()
        or (hour[:, 1:3] <= 0).any()
        or (hour[:, 1:3] % 0.25).any()
        or (hour[:, 3:7] % 1).any()
        or (buy < 0).any()
        or (sell < 0).any()
        or (buy + sell <= 0).any()
        or (buy + sell > vol).any()
        or (buy - sell != delta).any()
    ):
        return "flow_invalid", None
    close = hour[-1, 2]
    if (
        not np.isfinite(reference)
        or reference <= 0
        or reference % 0.25
        or abs(close - reference) >= 0.003 * reference
    ):
        return "flow_disagreement", None
    return None, (
        len(hour),
        int(hour[:, 8].sum()),
        int(vol.sum()),
        int(buy.sum()),
        int(sell.sum()),
        int(delta.sum()),
        int(4 * reference),
        int(4 * close),
    )


def _prior(day, data):
    source = data / "m2" / (day + ".npy")
    if not source.is_file():
        return "prior_missing", None
    raw = np.load(source, allow_pickle=False)
    t, p = _tape(raw)
    first = t.searchsorted(START, side="right") - 1
    last = t.searchsorted(END) - 1
    if first < 0 or START - t[first] > 6 or END - t[last] > 6:
        return "prior_clock", None
    check = m5_quality.assess(day, raw, [first, last], data=data)
    if not check.ok.all():
        return "prior_quality", None
    start, _, _ = _history(day, t[: last + 1], p[: last + 1])
    if start[last] > first:
        return "prior_interrupted", None
    failure, flow = _flow(day, data, raw[last, 2] if raw.shape[1] > 2 else np.nan)
    if failure:
        return failure, None
    return None, (
        int(t[last]),
        int(4 * p[last]),
        int(t[first]),
        int(4 * p[first]),
        check.quality.iat[1],
        check.quality.iat[0],
        flow,
    )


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
    """One common sample for the two conditional long policies and always-long."""
    counts = dict.fromkeys((*TERMINAL, "zero_side", "zero_open"), 0)

    def finish(status, rows=()):
        counts[status] = 1
        result = pd.DataFrame(rows, columns=COLUMNS)
        result.attrs["counts"] = counts
        return result

    failure, prior = _admit(day)
    if failure:
        return finish(failure)
    failure, past = _prior(prior, Path(data))
    if failure:
        return finish(failure)
    failure, snapshot = _current(day, np.asarray(raw), data)
    if failure:
        return finish(failure)
    prev_s, prev_mark, open_s, open_mark, prev_quality, open_quality, flow = past
    s, mark, quality, grid_s, grid_tick = snapshot
    total = int((np.diff(grid_tick) ** 2).sum())
    sigma = sqrt(120 * total / 85)
    r = max(12, ceil(1.5 * sigma))
    d = int(flow[FLOW.index("nq_delta")] < 0)
    open_side = int(prev_mark < open_mark)
    counts["zero_side"], counts["zero_open"] = 1 - d, 1 - open_side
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
        open_s,
        open_mark,
        quality,
        prev_quality,
        open_quality,
        *flow,
        total,
        sigma,
        *grid_s,
        *grid_tick,
    )
    return finish("events", [row])


def verify(frame):
    """Recover both long flags and the risk distance from the reported observations."""
    if (
        not frame.columns.is_unique
        or not set(COLUMNS) <= set(frame)
        or frame.date.duplicated().any()
    ):
        raise ValueError("Missing or duplicate overnight evidence")
    for day, prior in zip(frame.date, frame.prev_date, strict=True):
        if _admit(day) != (None, prior):
            raise ValueError("Missing, ineligible or non-adjacent session")
    numeric = [
        name for name in COLUMNS if name not in ("date", "prev_date", *QUALITY, "sigma_ticks")
    ]
    values = frame[numeric].to_numpy(float)
    if not np.isfinite(values).all() or (values % 1).any():
        raise ValueError("Expected integral prices, volumes and timestamps")
    times = frame[TIMES].to_numpy(np.int64)
    ticks = frame[PRICES].to_numpy(np.int64)
    total = np.square(np.diff(ticks, axis=1)).sum(axis=1)
    sigma = np.sqrt(120 * total / 85)
    classified = frame.nq_buy + frame.nq_sell
    if (
        not frame[QUALITY].isin(("aligned", "unverified")).all().all()
        or not frame.s.between(WHEN, WHEN + 9).all()
        or not frame.prev_s.between(END - 6, END - 1).all()
        or not frame.open_s.between(START - 6, START).all()
        or (times > GRID).any()
        or (GRID - times > 9).any()
        or (ticks <= 0).any()
        or not frame[["mark", "open_mark", "prev_mark", "nq_close", "nq_mark"]].gt(0).all().all()
        or not frame.nq_minutes.eq(60).all()
        or not frame.nq_estimated.eq(0).all()
        or not frame[["nq_buy", "nq_sell"]].ge(0).all().all()
        or not classified.between(60, frame.nq_volume).all()
        or not frame.nq_delta.eq(frame.nq_buy - frame.nq_sell).all()
        or not (abs(frame.nq_close - frame.nq_mark) < 0.003 * frame.nq_mark).all()
        or not frame.d.eq((frame.nq_delta < 0).astype(int)).all()
        or not frame.open_side.eq((frame.prev_mark < frame.open_mark).astype(int)).all()
        or not frame.sum_sq.eq(total).all()
        or not np.allclose(frame.sigma_ticks, sigma, atol=1e-10, rtol=0)
        or not frame.r.eq(np.maximum(12, np.ceil(1.5 * sigma))).all()
    ):
        raise ValueError("Overnight clocks, pressure, control or risk disagree")
    return True
