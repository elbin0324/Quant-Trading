"""Persistent, path-dependent SPY levels. See API.md for conventions."""

import ctypes as ct
import datetime as dt
import functools
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

LEVELS = ("sma20", "sma50", "sma200", "premarket_high", "premarket_low")
DIRECTIONAL = (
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
UNSIGNED = ("contact", "strength", "freshness", "repeat", "cluster")
AUX = (
    "support",
    "resistance",
    "pivot",
    "direction",
    "tests",
    "status",
    "anchor_id",
    "atr",
    "width",
    "source",
    "families",
    "age",
    "approach",
    "duration",
    "prior_quality",
    "prior_move",
    "prior_duration",
    "prior_shape",
    "prior_activity",
    "prior_body",
    "adverse",
    "push",
    "activity",
    "event_age",
    "prior_status",
    "prior_trend",
    "support_width",
    "resistance_width",
)
_FIELDS = DIRECTIONAL + UNSIGNED + AUX
_TRACE = (
    "day",
    "t",
    "action",
    "anchor_id",
    "source",
    "member",
    "families",
    "pivot",
    "width",
    "separation",
    "resolved",
    "status",
    "approach",
    "direction",
    "start",
    "end",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "activity",
    "adverse",
    "quality",
    "prior_quality",
    "prior_move",
    "prior_trend",
    "member_price",
    "member_width",
)
SOURCE = (
    "none",
    "prior high",
    "prior low",
    "prior close",
    "opening high",
    "opening low",
    "swing high",
    "swing low",
    "daily SMA20",
    "daily SMA50",
    "daily SMA200",
    "premarket high",
    "premarket low",
)
STATUS = ("idle", "pending", "rejection", "break", "hold", "failed retest")
ACTION = ("none", "publication", "merge", "arrival", "departure", "gap")


@functools.lru_cache(maxsize=1)
def _engine():
    """Build one ephemeral local library per process. No disk cache or network."""
    source = Path(__file__).resolve().with_name("zones.cpp")
    with tempfile.TemporaryDirectory(dir=source.parent) as folder:
        libpath = str(Path(folder) / "zones.so")
        compiler = os.environ.get("CXX", "c++")
        subprocess.run(
            [compiler, "-std=c++17", "-O3", "-shared", "-fPIC", str(source), "-o", libpath],
            check=True,
            env={**os.environ, "TMPDIR": folder},
        )
        lib = ct.CDLL(libpath)
    integer, pointer = ct.c_int, ct.c_void_p
    lib.zones.argtypes = [
        integer,
        pointer,
        pointer,
        pointer,
        pointer,
        ct.c_double,
        pointer,
        integer,
        pointer,
        integer,
        integer,
        integer,
    ]
    lib.zones.restype = integer
    return lib.zones


def _prepare(dates, bars, valid, levels, shift):
    dates = np.asarray(dates)
    if (
        dates.ndim != 1
        or dates.dtype.kind not in "iu"
        or not dates.size
        or np.any(dates[1:] <= dates[:-1])
    ):
        raise ValueError("Provide ascending unique YYYYMMDD session dates")
    days = len(dates)
    data = np.ascontiguousarray(bars, dtype=np.float64)
    good = np.ascontiguousarray(valid, dtype=np.bool_)
    if data.shape != (days, 390, 5) or good.shape != (days, 390):
        raise ValueError("Expected (days,390,5) bars and (days,390) valid-minute flags")
    if not np.isfinite(shift):
        raise ValueError("Displacement must be finite")
    o, h, low, c, v = data.transpose(2, 0, 1)
    bad = (
        ~np.isfinite(data).all(axis=2)
        | (low <= 0)
        | (v <= 0)
        | (h < np.maximum(o, c))
        | (low > np.minimum(o, c))
    )
    if np.any(bad & good):
        raise ValueError("Invalid active OHLCV")
    ordinals = np.fromiter(
        (dt.date.fromisoformat(str(d)).toordinal() for d in dates), dtype=int, count=days
    )
    carry = np.r_[False, np.diff(ordinals) <= 5]
    anchors = np.full((days, len(LEVELS)), np.nan)
    if levels is not None:
        for j, key in enumerate(LEVELS):
            if key in levels:
                x = np.asarray(levels[key], dtype=float)
                if x.shape != (days,) or np.any((x <= 0) | np.isinf(x)):
                    raise ValueError(f"Invalid {key} price vector")
                anchors[:, j] = x
    return data, good, anchors, carry


def _call(arrays, shift, out=None, log=None, equal_quality=False):
    n = len(arrays[0])

    def ptr(x):
        return None if x is None else x.ctypes.data

    count = _engine()(
        n,
        *(ptr(x) for x in arrays),
        float(shift),
        ptr(out),
        len(_FIELDS),
        ptr(log),
        0 if log is None else len(log),
        len(_TRACE),
        int(bool(equal_quality)),
    )
    if count < 0 or (log is not None and count != len(log)):
        raise RuntimeError("Native zone schema mismatch")
    return count


def build(dates, bars, valid, *, levels=None, shift=0.0, equal_quality=False):
    """Compute as-of-close arrays by day and minute. Each level in levels is pre-open."""
    arrays = _prepare(dates, bars, valid, levels, shift)
    result = np.zeros((len(_FIELDS), len(dates), 390), dtype=np.float32)
    _call(arrays, shift, out=result, equal_quality=equal_quality)
    return dict(zip(_FIELDS, result, strict=True))


def trace(dates, bars, valid, *, levels=None, shift=0.0):
    """Event trace as NumPy structured records. Use a short window including its prior day."""
    arrays = _prepare(dates, bars, valid, levels, shift)
    rows = _call(arrays, shift)
    events = np.empty((rows, len(_TRACE)), dtype=np.float64)
    _call(arrays, shift, log=events)
    return events.view(np.dtype([(key, np.float64) for key in _TRACE])).ravel()


from .episodes import FAMILIES, episodes  # noqa: E402,F401
from .explain import GROUPS, ZONE_GROUPS, explain  # noqa: E402,F401
