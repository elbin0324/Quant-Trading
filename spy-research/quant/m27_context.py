"""Shared market state at a range sweep, a later response or an open-position review."""

from math import ceil
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from .m12_context import _minutes, _volume
from .m12_execution import _tape
from .m12_swing import _history
from .m16_context import _peers
from .m23_events import RANGES, _range

INPUT = ("s", "d", "level_tick", "band", "r", "kind", "freeze_s")
FEATURES = (
    "x_open",
    "x_age",
    "x_depth",
    "x_atr_shift",
    "x_rejections",
    "x_dwell",
    "x_both_ranges",
    "x_confluence",
    "x_room_ahead",
    "x_room_behind",
    "x_ma_spread",
    "x_body",
    "x_wick",
    "x_efficiency",
    "x_volume_ok",
    "x_surge",
    "x_pressure",
    "x_peers_ok",
    "x_peer_gap",
    "x_vix_ok",
    "x_vix_easing",
    "x_wick_activity",
    "x_pressure_progress",
    "x_pressure_peer",
)


class _Range(NamedTuple):
    index: int
    low: int
    high: int
    band: int


def _ranges(t, ticks, start, atr):
    """A range cannot enter a row until its first mark *after* formation."""
    found = {}
    for name, bounds in RANGES.items():
        failure, a, b = _range(t, start, atr, *bounds)
        if failure is None:
            marks = ticks[a:b]
            found[name] = _Range(b, int(marks.min()), int(marks.max()), max(2, ceil(2 * atr[b])))
    return found


def _rejections(x, band):
    """Count separated inside approaches ending back inside before an outward breach."""
    # Keep away (-1), tested (0), broken (+1). The inner buffer does not rearm a visit.
    state = np.select((x <= -2 * band, x >= band, x >= -band), (-1, 1, 0), default=-2)
    state = state[state != -2]
    state = state[np.flatnonzero(np.diff(state, prepend=-2))]
    return np.count_nonzero((state[:-2] == -1) & (state[1:-1] == 0) & (state[2:] == -1))


def _chart(t, ticks, start, atr, ranges, row, i, b, means):
    d, level, band = row.d, row.level_tick, row.band
    known = {k: v for k, v in ranges.items() if start[i] <= v.index <= i}
    origin = known.get(row.kind)
    if (
        origin is None
        or origin.index != b
        or level != (origin.high if d == 1 else origin.low)
        or band != origin.band
    ):
        raise ValueError("State does not match a published range in the same ES segment")

    # Distinct references can occupy the same band. Count each other family at most once.
    refs = [origin.low if d == 1 else origin.high]
    confluence = int(np.min(abs(means - level)) <= band)
    for name, other in known.items():
        if name != row.kind:
            refs.extend([other.low, other.high])
            confluence += int(min(abs(other.low - level), abs(other.high - level)) <= band)
    refs = np.array([*refs, *means])
    outside = refs[abs(refs - level) > band]
    room = d * (outside - ticks[i]) / row.r
    ahead = np.min(room[room >= 0], initial=4.0)
    behind = np.min(-room[room <= 0], initial=4.0)

    x = d * (ticks[b : i + 1] - level)
    depth = x[-1] / band
    # Duration in the band over the observed portion of the last five minutes.
    seconds = np.maximum(t[b : i + 1], t[i] - 300)
    dwell = np.diff(seconds) @ (abs(x[:-1]) <= band) / max(1, seconds[-1] - seconds[0])
    a = t.searchsorted(t[i] - 60, side="right") - 1
    path = d * ticks[a : i + 1]
    body = path[-1] - path[0]
    upper = path.max() - max(path[0], path[-1])
    lower = min(path[0], path[-1]) - path.min()
    scale = 4 * atr[i]
    return (
        row.kind == "open",
        np.log2(1 + (t[i] - t[b]) / 1800),
        depth,
        np.log2(atr[i] / atr[b]),
        np.log2(1 + _rejections(x, band)),
        dwell,
        len(known) == 2,
        confluence,
        ahead,
        behind,
        d * (means[0] - means[1]) / scale,
        body / scale,
        (lower - upper) / max(1, np.ptp(path)),
        body / max(1, np.abs(np.diff(path)).sum()),
    )


def _external(day, raw, data, t, p, start, atr, i, b, d):
    """Apply the existing six-second peer and two-second completed-bar embargoes."""
    peer, audit = {}, {}
    _peers(t, p, start, raw, b, i, atr[i], d, peer, audit)
    paired = audit["c_nq_1m_ok"] & audit["c_rty_1m_ok"]
    gap = np.where(paired, (peer["c_nq_1m"] + peer["c_rty_1m"]) / 2, 0)

    file = Path(data) / "m3bars" / (day + ".npy")
    bars = np.load(file, allow_pickle=False) if file.is_file() else None
    _, matched = _minutes(t, p, bars, False)
    volume = {}
    u, v = (t[i] - 2) // 60, (t[b] - 2) // 60
    first = np.maximum(1, (t[start[i]] + 59) // 60)
    _volume(volume, matched, u, v, first, d, atr[i])
    return (
        volume["x_volume_ok"],
        volume["x_volume_surge"],
        volume["x_volume_pressure"],
        paired,
        gap,
        audit["c_vix_easing_ok"],
        peer["c_vix_easing"],
    )


def context(day, raw, requests, data=Path("data")):
    """Return only FEATURES, in request order. d always denotes the original range side."""
    if not len(requests):
        return pd.DataFrame(index=requests.index, columns=FEATURES, dtype=float)
    if not requests.columns.is_unique or not set(INPUT).issubset(requests):
        raise ValueError("Missing or duplicate state columns")
    rows = requests.loc[:, list(INPUT)]
    numbers = rows.drop(columns="kind").to_numpy(dtype=float)
    if (
        not np.isfinite(numbers).all()
        or (numbers % 1).any()
        or not rows.kind.isin(RANGES).all()
        or not rows.d.isin((-1, 1)).all()
        or not rows.s.between(0, 82799).all()
        or (rows.s < rows.freeze_s).any()
        or (rows[["level_tick", "band", "r"]] <= 0).any().any()
    ):
        raise ValueError("Invalid state clock, range, sign or tick quantity")
    raw = np.asarray(raw, dtype=float)
    if raw.ndim != 2 or not 2 <= raw.shape[1] <= 5:
        raise ValueError("Expected session seconds, ES and optional NQ, RTY and VIX")
    raw = raw[: raw[:, 0].searchsorted(rows.s.max(), side="right")]
    if raw.shape[1] < 5:
        raw = np.pad(raw, ((0, 0), (0, 5 - raw.shape[1])), constant_values=np.nan)
    t, p = _tape(raw)
    i, b = t.searchsorted(rows.s), t.searchsorted(rows.freeze_s)
    if (
        (i >= len(t)).any()
        or (b >= len(t)).any()
        or not np.array_equal(t[i], rows.s)
        or not np.array_equal(t[b], rows.freeze_s)
    ):
        raise ValueError("State or publication clock absent from the ES tape")
    start, _, atr = _history(day, t, p)
    if (start[i] > b).any() or (atr[i] <= 0).any():
        raise ValueError("Interrupted or insufficient ES history at state clock")

    ticks = (4 * p).astype(np.int64)
    ranges = _ranges(t, ticks, start, atr)
    # Internal minute closes are available on the first observed mark after each boundary.
    end = 60 * (t[i, None] // 60 - np.arange(20))
    close = t.searchsorted(end) - 1
    if (close[:, -1] < start[i]).any():
        raise ValueError("Moving average crosses an ES interruption")
    prices = ticks[close]
    means = np.column_stack((prices[:, :5].mean(axis=1), prices.mean(axis=1)))
    chart = [
        _chart(t, ticks, start, atr, ranges, row, j, k, m)
        for row, j, k, m in zip(rows.itertuples(index=False), i, b, means, strict=True)
    ]
    external = _external(day, raw, data, t, p, start, atr, i, b, rows.d.to_numpy())
    x = pd.DataFrame(
        np.column_stack((chart, *external)), index=rows.index, columns=FEATURES[:-3]
    ).clip(-4, 4)
    x["x_wick_activity"] = x.x_wick * x.x_surge / (1 + abs(x.x_depth))
    x["x_pressure_progress"] = x.x_pressure * x.x_efficiency
    x["x_pressure_peer"] = x.x_pressure * x.x_peer_gap
    if not np.isfinite(x.to_numpy()).all():
        raise ValueError("Non-finite market state")
    return x
