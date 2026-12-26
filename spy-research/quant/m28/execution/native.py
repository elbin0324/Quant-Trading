"""Small local C++17 kernels called from Python. No network or broker access."""

from __future__ import annotations

import ctypes as ct
import functools
import hashlib
import os
import platform
import subprocess
import tempfile
from pathlib import Path

import numpy as np


@functools.lru_cache
def kernel(name, signature, symbol=None):
    root = Path(__file__).resolve().parent
    sources = [root / (name + ".cpp"), *sorted(root.glob("*.hpp"))]
    identity = hashlib.sha256(b"".join(f.read_bytes() for f in sources)).hexdigest()[:16]
    cache = root / "__pycache__"
    cache.mkdir(exist_ok=True)
    target = cache / f"{name}-{platform.machine()}-{identity}.so"
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            build = Path(tmp) / target.name
            subprocess.run(
                [
                    os.environ.get("CXX", "c++"),
                    "-std=c++17",
                    "-O3",
                    "-fPIC",
                    "-shared",
                    str(sources[0]),
                    "-o",
                    str(build),
                ],
                check=True,
                env=dict(os.environ, TMPDIR=tmp),
            )
            os.replace(build, target)
    fn = getattr(ct.CDLL(str(target)), symbol or name)
    kinds = {
        "i": ct.c_int,
        "L": np.ctypeslib.ndpointer(np.int64, flags="C_CONTIGUOUS"),
        "I": np.ctypeslib.ndpointer(np.int32, flags="C_CONTIGUOUS"),
        "D": np.ctypeslib.ndpointer(np.float64, flags="C_CONTIGUOUS"),
        "B": np.ctypeslib.ndpointer(np.uint8, flags="C_CONTIGUOUS"),
    }
    fn.argtypes = [kinds[c] for c in signature]
    fn.restype = None
    return fn


def market_arrays(data):
    bars = np.ascontiguousarray(data["bars"], dtype=np.float64)
    valid = np.ascontiguousarray(data["valid"], dtype=np.uint8)
    if bars.shape != (len(bars), 390, 5) or valid.shape != bars.shape[:2]:
        raise ValueError("expected bars (D,390,5) and valid (D,390)")
    return bars, valid


def integer(value, lower, upper, name):
    x = int(value)
    if x != value or x < lower or x > upper:
        raise ValueError(f"{name} must be an integer from {lower} through {upper}")
    return x


def paired_labels(data, times, risk, hold, delay=2, cutoff=389):
    """Gross price changes and excursions, in USD per share, both directions."""
    bars, valid = market_arrays(data)
    times = np.asarray(times)
    if (
        times.ndim != 1
        or not np.isin(times, np.arange(390)).all()
        or len(times) != len(np.unique(times))
    ):
        raise ValueError("times must be unique regular-session minute indices")
    times = np.ascontiguousarray(times, dtype=np.int32)
    hold = integer(hold, 1, 390, "hold")
    delay = integer(delay, 1, 389, "delay")
    cutoff = integer(cutoff, 1, 389, "cutoff")
    shape = (len(bars), len(times))
    risk = np.asarray(risk, dtype=np.float64)
    if risk.shape == valid.shape:
        risk = risk[:, times]
    elif risk.shape != () and risk.shape != shape:
        raise ValueError("risk must be scalar, (D,390) or (D,len(times))")
    risk = np.ascontiguousarray(np.broadcast_to(risk, shape))
    columns = (
        "entry",
        "long",
        "long_peak",
        "long_trough",
        "long_end",
        "short",
        "short_peak",
        "short_trough",
        "short_end",
    )
    out = np.full((*shape, len(columns)), np.nan)
    kernel("labels", "DBiIiDiiiD")(
        bars, valid, len(bars), times, len(times), risk, hold, delay, cutoff, out
    )
    return {key: out[..., i] for i, key in enumerate(columns)}
