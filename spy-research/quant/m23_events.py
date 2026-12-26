"""V23. One outward sweep per pre-open or opening-range extreme, then a fixed response clock."""

from collections import Counter
from math import ceil, log2
from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_quality, m22_context
from .m12_context import CLOSE, OPEN
from .m12_execution import _tape
from .m12_swing import _history

RANGES = {"pre": (OPEN - 3600, OPEN), "open": (OPEN, OPEN + 1800)}
CUTOFF = CLOSE - 1845
WAIT = 60
TOLERANCE = 9
KEY = ["date", "s"]
META = [
    *KEY,
    "d",
    "mark",
    "r",
    "rule",
    "level_tick",
    "band",
    "sweep_s",
    "sweep_mark",
    "kind",
    "freeze_s",
    "high_tick",
    "low_tick",
    "atr_ticks",
    "current_atr",
    "sweep_quality",
    "quality",
    "collision",
]
CONTEXT = [
    *(f"{m}m_{key}" for m in (30, 90) for key in ("ok", "drift", "efficiency", "location")),
    "value_ok",
    "value",
    "pressure",
]
FEATURES = [
    "f_open",
    "f_follow",
    "f_span",
    "f_sweep_depth",
    "f_depth",
    "f_reaction",
    "f_wick",
    "f_efficiency",
    "f_risk",
    "f_age",
    *("f_" + field for field in CONTEXT),
]
COLUMNS = META + FEATURES
TERMINAL = (
    "range_missing",
    "range_interrupted",
    "atr_missing",
    "watch_interrupted",
    "watch_tail",
    "no_sweep",
    "sweep_quality",
    "late",
    "response_interrupted",
    "response_tail",
    "response_missing",
    "response_quality",
    "neutral",
    "collision",
    "follow",
    "fade",
)


def _range(t, start, atr, left, end):
    """Both range endpoints and the first post-range snapshot must be observed."""
    a, b = t.searchsorted([left, end])
    if (
        a >= b
        or b == len(t)
        or t[a] - left > TOLERANCE
        or end - t[b - 1] > TOLERANCE
        or t[b] - end > TOLERANCE
    ):
        return "range_missing", a, b
    if start[b] > a:
        return "range_interrupted", a, b
    if atr[b] <= 0:
        return "atr_missing", a, b
    return None, a, b


def _breach(t, ticks, b, stop, d, level, band):
    """Consume the first observed breach independently of all later response marks."""
    last = min(stop, t.searchsorted(CUTOFF, side="right"))
    reached = np.flatnonzero(d * (ticks[b:last] - level) >= band)
    if not len(reached):
        if t[last - 1] < CUTOFF and last == stop:
            return ("watch_tail" if stop == len(t) else "watch_interrupted"), None
        return "no_sweep", None
    return None, int(b + reached[0])


def _watch(t, ticks, b, stop, d, level, band):
    """Return the first observed breach, then the first mark at least 60 seconds later."""
    failure, i = _breach(t, ticks, b, stop, d, level, band)
    if failure:
        return failure, None, None
    due = t[i] + WAIT
    if due > CUTOFF:
        return "late", i, None
    j = int(t.searchsorted(due))
    if j >= stop:
        return ("response_tail" if stop == len(t) else "response_interrupted"), i, None
    if t[j] > CUTOFF:
        return "late", i, None
    if t[j] - due > TOLERANCE:
        return "response_missing", i, None
    return None, i, j


def _response(t, ticks, kind, a, b, i, j, atr, d, band, sweep_quality, quality):
    """Measure the observed reaction in the prescribed trade's coordinates."""
    lo, hi = int(ticks[a:b].min()), int(ticks[a:b].max())
    level = hi if d == 1 else lo
    x = int(ticks[j]) - level
    if abs(x) < band:
        return None
    rule = 1 if x > 0 else -1
    scale = 4 * atr[b]
    risk = max(12, ceil(2 * scale))
    path = rule * ticks[i : j + 1]
    body = int(path[-1] - path[0])
    upper = path.max() - max(path[0], path[-1])
    lower = min(path[0], path[-1]) - path.min()
    end = RANGES[kind][1]
    return dict(
        s=int(t[j]),
        d=d,
        mark=int(ticks[j]),
        r=risk,
        rule=rule,
        level_tick=level,
        band=band,
        sweep_s=int(t[i]),
        sweep_mark=int(ticks[i]),
        kind=kind,
        freeze_s=int(t[b]),
        high_tick=hi,
        low_tick=lo,
        atr_ticks=scale,
        current_atr=atr[j],
        sweep_quality=sweep_quality,
        quality=quality,
        collision=0,
        f_open=int(kind == "open"),
        f_follow=rule * d,
        f_span=log2(max(1, hi - lo) / scale),
        f_sweep_depth=d * (ticks[i] - level) / band,
        f_depth=rule * x / band,
        f_reaction=body / scale,
        f_wick=(lower - upper) / max(1, np.ptp(path)),
        f_efficiency=body / max(1, np.abs(np.diff(path)).sum()),
        f_risk=log2(risk / 12),
        f_age=(t[i] - end) / (CUTOFF - end),
    )


def _route(candidates, counts):
    """Choose opening before pre-open, then high before low. Never rearm a losing level."""
    rows = []
    for row in sorted(candidates, key=lambda x: (x["s"], x["kind"] != "open", -x["d"])):
        if rows and rows[-1]["s"] == row["s"]:
            counts["collision"] += 1
            rows[-1]["collision"] += 1
            continue
        counts["follow" if row["rule"] == row["d"] else "fade"] += 1
        counts[row["kind"] + "_events"] += 1
        rows.append(row)
    return rows


def events(day: str, raw: np.ndarray, data: Path = Path("data")):
    """Return eligible non-neutral V23 decisions, with a complete count of the four watches."""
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
        dict.fromkeys(
            (*TERMINAL, "eligible", "swept", "classified", "pre_events", "open_events"), 0
        )
    )
    counts["watches"] = 2 * len(RANGES)
    candidates = []
    for name, (left, end) in RANGES.items():
        failure, a, b = _range(t, start, atr, left, end)
        if failure:
            counts[failure] += 2
            continue
        counts["eligible"] += 2
        stop = start.searchsorted(start[b], side="right")
        band = max(2, ceil(2 * atr[b]))
        for d, level in ((1, ticks[a:b].max()), (-1, ticks[a:b].min())):
            failure, i, j = _watch(t, ticks, b, stop, d, level, band)
            if i is None:
                counts[failure] += 1
                continue
            counts["swept"] += 1
            checks = m5_quality.assess(day, raw, [i] if j is None else [i, j], data=data)
            if not checks.ok.iat[0]:
                counts["sweep_quality"] += 1
                continue
            if failure:
                counts[failure] += 1
                continue
            if not checks.ok.iat[1]:
                counts["response_quality"] += 1
                continue
            counts["classified"] += 1
            row = _response(t, ticks, name, a, b, i, j, atr, d, band, *checks.quality)
            if row is None:
                counts["neutral"] += 1
            else:
                row["date"] = day
                candidates.append(row)

    rows = _route(candidates, counts)
    frame = pd.DataFrame(rows, columns=COLUMNS)
    if rows:
        context = m22_context.extend(day, raw, frame.assign(level_d=frame.d), data)
        for name in CONTEXT:
            x = context["a_" + name]
            frame["f_" + name] = x if name.endswith("_ok") else x * frame.rule
        values = frame[FEATURES].to_numpy(float)
        if not np.isfinite(values).all() or frame.duplicated(KEY).any():
            raise ValueError("Invalid response features or duplicate clock")
        frame[FEATURES] = np.clip(values, -4, 4)
    counts["events"] = len(frame)
    if sum(counts[k] for k in TERMINAL) != counts["watches"]:
        raise ArithmeticError("Unaccounted level")
    frame.attrs["counts"] = dict(counts)
    return frame
