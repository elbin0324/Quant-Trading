"""V21 first and repeat ES visits. No payoff, order or future trigger enters the panel."""

from math import ceil, log2
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import m5_quality, m12_context, m12_swing, m13_signal, m16_context, m16_structure
from .m5_exits import eligible
from .m12_execution import _tape

KEY = ["date", "s"]
META = [
    *KEY,
    "level_d",
    "d",
    "ordinal",
    "r",
    "mark",
    "first_s",
    "origin_s",
    "pivot_s",
    "confirm_s",
    "level",
    "visit",
    "excursion",
    "band",
    "atr",
    "current_atr",
    "quality",
    "collision",
    "lost_first_s",
    "lost_level_d",
    "lost_ordinal",
    "prior_s",
    "departure_s",
    "prior_d",
    "prior_volume_minutes",
    "volume_m",
    "peer_s",
]
BASE = [
    "e_position",
    "e_risk",
    "e_vol_change",
    "e_pivot_age",
    "e_sin",
    "e_cos",
    "e_pressure",
    "e_sma5",
    "e_sma15",
    "e_room_ahead",
    "e_room_behind",
    "e_confluence",
    "e_other_level_ok",
    "e_other_level",
    *m16_structure.FEATURES[:9],
    *m16_context.FEATURES,
    "e_nq_ok",
    "e_rty_ok",
    "e_vix_ok",
    "e_volume_ok",
    "e_volume_change_ok",
]
MEMORY = [
    "e_repeat",
    "e_count",
    "e_reverse",
    "e_last_outcome",
    "e_break_share",
    "e_duration",
    "e_since_exit",
    "e_last_penetration",
    "e_last_reaction",
    "e_last_body",
    "e_last_wick",
    "e_last_in_band",
    "e_jump",
    "e_last_volume_ok",
    "e_last_volume",
    "e_last_pressure",
]
COLUMNS = META + BASE + MEMORY


class _Level(NamedTuple):
    first: int
    direction: int
    origin: int
    pivot: int
    confirm: int
    height: float
    band: float


class _Visit(NamedTuple):
    level: _Level
    i: int
    d: int
    ordinal: int
    prior: int = -1
    departure: int = -1
    prior_d: int = 0
    breaks: int = 0
    jumps: int = 0


def _seeds(day, raw, t, p, start, atr, data, seconds):
    """Apply only the original V15 *first* contact criteria. Keep unresolved starts."""
    candidates = []
    for i, d, origin, pivot, h, band in m13_signal._contacts(p, start, atr):
        if not eligible(day, t[i], 30) or abs(p[i] - p[pivot]) >= h / 2:
            continue
        hits = np.flatnonzero(d * (p[pivot:i] - p[pivot]) <= -h)
        if not len(hits):
            raise ValueError("Swing was never confirmed before contact")
        candidates.append(_Level(i, d, origin, pivot, pivot + int(hits[0]), h, band))
    indices = np.array([c.first for c in candidates], dtype=int)
    mask = m5_quality.assess(day, raw, indices, data=data, seconds=seconds)
    return [c for c, ok in zip(candidates, mask.ok, strict=True) if ok]


def _visits(level, p, stop):
    """Track one active level. Every earlier visit survives prospective replacement."""
    i = level.first
    previous = _Visit(level, i, level.direction, 1)
    yield previous
    x = p[i:stop] - p[level.pivot]
    distance = np.abs(x)
    hits = np.flatnonzero(distance >= level.height / 2)
    if not len(hits):
        return
    inside = distance <= level.band
    arrivals = np.flatnonzero(inside[1:] & ~inside[:-1]) + 1
    jumps = np.flatnonzero(~inside[1:] & ~inside[:-1] & (np.sign(x[1:]) != np.sign(x[:-1]))) + 1
    # A leap across the entire zone cannot supply a visit. Require a fresh
    # separation on the new side before allowing another observed approach.
    for k in arrivals:
        a, b = hits.searchsorted([previous.i - i + 1, k])
        if a == b:
            continue
        leave = int(hits[a])
        n, m = jumps.searchsorted([leave, k])
        if m > n and jumps[m - 1] > hits[b - 1]:
            continue
        previous = _Visit(
            level,
            i + int(k),
            1 if x[k - 1] < 0 else -1,
            previous.ordinal + 1,
            previous.i,
            i + leave,
            previous.d,
            previous.breaks + int(previous.d * x[leave] > 0),
            int(m - n),
        )
        yield previous


def _select(day, raw, t, p, start, levels, data, seconds):
    """Qualify both clocks of each repeat. Resolve simultaneous visits before any label."""
    end, generated = {}, []
    for level in reversed(levels):
        i = level.first
        stop = min(end.get(level.direction, len(t)), start.searchsorted(start[i], side="right"))
        end[level.direction] = i
        for v in _visits(level, p, stop):
            if not eligible(day, t[v.i], 30):
                break
            generated.append(v)
    idx = np.array([(v.i, max(v.departure, v.level.first)) for v in generated], dtype=int)
    checks = m5_quality.assess(day, raw, idx.ravel(), data=data, seconds=seconds)
    blocked, by_time = {}, {}
    for v, ok, status in zip(
        generated,
        checks.ok.to_numpy().reshape(-1, 2),
        checks.quality.to_numpy().reshape(-1, 2),
        strict=True,
    ):
        key = v.level.first
        if not ok.all():
            # Both checks are made at the return. A failed departure check
            # cannot remove a competing reference before that return existed.
            blocked.setdefault(key, v.i)
        if key not in blocked:
            by_time.setdefault(v.i, []).append((v, status[0]))
    # The latest first visit per *original* sign is retained, even if routing
    # preferred a different level at an earlier simultaneous visit.
    active, cursor = {}, 0
    for i, group in sorted(by_time.items()):
        while cursor < len(levels) and levels[cursor].first <= i:
            w = levels[cursor]
            active[w.direction] = w
            cursor += 1

        def rank(pair):
            v = pair[0]
            return v.ordinal != 1, abs(p[i] - p[v.level.pivot]), v.level.direction

        group.sort(key=rank)
        v, quality = group[0]
        other = active.get(-v.level.direction)
        if other and (start[other.first] != start[i] or blocked.get(other.first, len(t)) <= i):
            other = None
        yield v, quality, group[1][0] if len(group) > 1 else None, other


def _previous_volume(t, matched, v):
    """Whole matched minutes inside the completed episode, released by the current clock."""
    before = (t[v.prior] - 2) // 60
    first = (t[v.prior] + 59) // 60
    last = min(t[v.departure], t[v.i] - 2) // 60
    if last <= first or before < 16:
        return 0, 0.0, 0.0
    prior = matched[before - 14 : before + 1, 4]
    history = prior[prior > 0]
    o, h, low, c, q = matched[first + 1 : last + 1].T
    if len(history) < 10 or not (q > 0).all():
        return 0, 0.0, 0.0
    pressure = v.prior_d * np.dot(q, (c - o) / np.maximum(h - low, 0.25)) / q.sum()
    return int(last - first), log2(q.mean() / history.mean()), pressure


def _memory(t, p, matched, v):
    if v.ordinal == 1:
        return 0, (0.0,) * len(MEMORY)
    a, j = v.prior, v.departure
    n, volume, pressure = _previous_volume(t, matched, v)
    price = p[v.level.pivot]
    x = v.prior_d * (p[a : j + 1] - price)
    b = ceil(2 * v.level.height) / 4
    hi, lo = x.max(), x.min()
    upper, lower = hi - max(x[0], x[-1]), min(x[0], x[-1]) - lo
    return n, (
        1,
        log2(v.ordinal),
        int(v.d != v.level.direction),
        np.sign(x[-1]),
        2 * v.breaks / (v.ordinal - 1) - 1,
        log2((t[j] - t[a]) / 60),
        log2((t[v.i] - t[j]) / 60),
        max(0.0, hi) / b,
        max(0.0, -lo) / b,
        (x[-1] - x[0]) / b,
        (lower - upper) / max(0.25, hi - lo),
        int(abs(x[0]) <= v.level.band),
        int(v.jumps > 0),
        int(n > 0),
        volume,
        pressure,
    )


def _current(t, p, atr, v, other, edge):
    """Approach-normalized current candles, lagged closes and competing price references."""
    i, d, w = v.i, v.d, v.level
    a, price, level = atr[i], p[i], p[w.pivot]
    b = ceil(2 * w.height)
    phase = 2 * np.pi * t[i] / 86400
    change = np.diff(p[edge[1] : i + 1])
    pressure = d * np.sign(change).sum() / max(1, np.count_nonzero(change))
    sma5 = p[edge[:5]].mean()
    sma15 = p[edge[:15]].mean()
    history = p[edge[-1] : i]
    references = [sma5, sma15, history.min(), history.max()]
    other_distance = 0
    if other is not None:
        references.append(p[other.pivot])
        other_distance = d * (p[other.pivot] - price) / a
    distances = [d * (q - price) / w.height for q in references if abs(q - level) > w.band]
    ahead = min((x for x in distances if x > 0), default=4)
    behind = min((-x for x in distances if x < 0), default=4)
    return (
        d * (price - level) * 4 / b,
        log2(max(12, b) / 12),
        log2(a / atr[w.pivot]),
        log2((t[i] - t[w.pivot]) / 600),
        np.sin(phase),
        np.cos(phase),
        pressure,
        d * (sma5 - price) / a,
        d * (sma15 - price) / a,
        ahead,
        behind,
        len(references) - len(distances),
        int(other is not None),
        other_distance,
        *m16_structure._candles(p, edge, d, a),
    )


def _context(raw, t, p, start, atr, idx, pivots, d, matched):
    """Retain the V16 six-second peer embargo and two-second minute publication lag."""
    out, audit = {}, {}
    m16_context._peers(t, p, start, raw, pivots, idx, atr[idx], d, out, audit)
    u, v = (t[idx] - 2) // 60, (t[pivots] - 2) // 60
    left = np.maximum(1, (t[start[idx]] + 59) // 60)
    vol = {}
    m12_context._volume(vol, matched, u, v, left, d, atr[idx])
    values = [out[k] for k in m16_context.FEATURES[:-3]]
    values.extend(vol["x_volume_" + suffix] for suffix in ("surge", "pressure", "change"))
    values.extend(
        (
            audit["c_nq_1m_ok"],
            audit["c_rty_1m_ok"],
            audit["c_vix_easing_ok"],
            vol["x_volume_ok"],
            vol["x_volume_change_ok"],
        )
    )
    return np.column_stack(values), u - 1, audit["peer_s"]


def events(day: str, raw: np.ndarray, data: Path = Path("data"), *, seconds=False):
    """One ES snapshot per decision clock. No expected return, transaction or terminal label."""
    raw = np.asarray(raw)
    if raw.ndim != 2 or raw.shape[1] not in (5, 6):
        raise ValueError("Expected ES, NQ, RTY, VIX after the clock, plus optional activity")
    raw = raw[:, :5]
    t, p = _tape(raw)
    if not len(t):
        return pd.DataFrame(columns=COLUMNS)
    if t[-1] >= 82800:
        raise ValueError("Snapshot outside the session")
    start, _, atr = m12_swing._history(day, t, p)
    levels = _seeds(day, raw, t, p, start, atr, data, seconds)
    if not levels:
        return pd.DataFrame(columns=COLUMNS)
    selected = list(_select(day, raw, t, p, start, levels, data, seconds))
    indices = np.array([v.i for v, *_ in selected])
    pivots = np.array([v.level.pivot for v, *_ in selected])
    sides = np.array([v.d for v, *_ in selected])
    edges = t.searchsorted(t[indices, None] - 60 * np.arange(16), side="right") - 1
    if (edges[:, -1] < start[indices]).any():
        raise ValueError("Insufficient trailing history")
    file = Path(data) / "m3bars" / (day + ".npy")
    bars = np.load(file, allow_pickle=False) if file.exists() else None
    _, matched = m12_context._minutes(t, p, bars, seconds)
    context, volume_m, peer_s = _context(raw, t, p, start, atr, indices, pivots, sides, matched)
    rows = []
    for k, (v, quality, lost, other) in enumerate(selected):
        w, i = v.level, v.i
        n, memory = _memory(t, p, matched, v)
        rows.append(
            (
                day,
                t[i],
                w.direction,
                v.d,
                v.ordinal,
                max(12, ceil(2 * w.height)),
                int(4 * p[i]),
                t[w.first],
                t[w.origin],
                t[w.pivot],
                t[w.confirm],
                p[w.pivot],
                p[i],
                w.height,
                w.band,
                atr[w.pivot],
                atr[i],
                quality,
                int(lost is not None),
                t[lost.level.first] if lost else -1,
                lost.level.direction if lost else 0,
                lost.ordinal if lost else 0,
                t[v.prior] if v.ordinal > 1 else -1,
                t[v.departure] if v.ordinal > 1 else -1,
                v.prior_d,
                n,
                volume_m[k],
                peer_s[k],
                *_current(t, p, atr, v, other, edges[k]),
                *context[k],
                *memory,
            )
        )
    frame = pd.DataFrame(rows, columns=COLUMNS)
    values = frame[BASE + MEMORY].to_numpy(dtype=float)
    if not np.isfinite(values).all() or frame.duplicated(KEY).any():
        raise ValueError("Invalid feature or duplicate decision clock")
    frame[BASE + MEMORY] = np.clip(values, -4, 4)
    return frame


def verify_ancestry(frame):
    """Reconstruct both chains at collisions from a complete published visit table."""
    if frame.duplicated(KEY).any() or not frame[["d", "level_d"]].isin((-1, 1)).all().all():
        raise ValueError("Duplicate clock or invalid approach")
    a = frame.sort_values(KEY, ignore_index=True)
    first = a[a.ordinal == 1]
    ret = a[a.ordinal > 1]
    keys = ["date", "level_d", "first_s"]
    frozen = ["level", "band", "excursion", "atr", "origin_s", "pivot_s", "confirm_s"]
    if (
        not first.s.eq(first.first_s).all()
        or not first.d.eq(first.level_d).all()
        or not first[MEMORY].eq(0).all().all()
        or not first.visit.sub(first.level).abs().lt(first.excursion / 2).all()
        or not a.groupby(keys)[frozen].nunique(dropna=False).eq(1).all().all()
        or not ret.visit.sub(ret.level).abs().le(ret.band).all()
        or not ret.prior_d.isin((-1, 1)).all()
        or not ret.e_last_outcome.isin((-1, 1)).all()
        or not ret.e_repeat.eq(1).all()
        or not ret.e_reverse.eq(ret.d.ne(ret.level_d)).all()
        or not ret.e_jump.isin((0, 1)).all()
        or not (ret.prior_s.lt(ret.departure_s) & ret.departure_s.lt(ret.s)).all()
        or not (ret.e_jump.eq(1) | ret.d.eq(-ret.e_last_outcome * ret.prior_d)).all()
        or not a.mark.eq(a.visit * 4).all()
        or not a.r.eq(np.maximum(12, np.ceil(2 * a.excursion))).all()
    ):
        raise ValueError("Invalid level or visit geometry")
    # A simultaneous loser can only be an opposite-origin repeat. Reattach
    # its frozen level to check both the proximity and direction tie-breaker.
    definitions = first[[*keys, "level", "band"]].rename(
        columns=lambda c: "lost_" + c if c != "date" else c
    )
    tied = a[a.collision == 1].merge(
        definitions, on=["date", "lost_level_d", "lost_first_s"], how="left", validate="many_to_one"
    )
    near = abs(tied.visit - tied.level)
    away = abs(tied.visit - tied.lost_level)
    single = a[a.collision == 0]
    if (
        not a.collision.isin((0, 1)).all()
        or not single.lost_first_s.eq(-1).all()
        or not single.lost_level_d.eq(0).all()
        or not single.lost_ordinal.eq(0).all()
        or not tied.lost_level_d.eq(-tied.level_d).all()
        or not tied.lost_ordinal.gt(1).all()
        or not away.le(tied.lost_band).all()
        or not (tied.ordinal.eq(1) | near.lt(away) | (near.eq(away) & tied.level_d.lt(0))).all()
    ):
        raise ValueError("Invalid simultaneous decision")
    cols = [*keys, "s", "ordinal"]
    loser = tied[["date", "lost_level_d", "lost_first_s", "s", "lost_ordinal"]].set_axis(
        cols, axis=1
    )
    chain = pd.concat(
        [a[[*cols, "prior_s", "d", "prior_d"]], loser], ignore_index=True
    ).sort_values(["date", "level_d", "s"])
    group = chain.groupby(keys)
    prior = group.s.shift()
    direction = group.d.shift()
    repeat = chain.ordinal.gt(1) & chain.d.notna()
    if (
        not chain.first_s.eq(chain.groupby(["date", "level_d"]).first_s.cummax()).all()
        or not chain.ordinal.eq(group.cumcount() + 1).all()
        or (repeat & chain.prior_s.ne(prior)).any()
        or (repeat & direction.notna() & chain.prior_d.ne(direction)).any()
    ):
        raise ValueError("Broken or superseded visit chain")
