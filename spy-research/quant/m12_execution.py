"""Price immediate and rechecked MES decisions against a common parent deadline."""

from math import ceil, isfinite
from typing import NamedTuple

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP, USD
from .m5_exits import TICK, _continuous, _last_move, eligible, end

HOLD = 600
FEES = {6: 3.72, 12: 6.22}
DELAYS = {"n": 6, "z": 12}


def distance(atr):
    """Freeze the protective distance in ES points before observing the fill."""
    if not isfinite(atr) or atr <= 0:
        raise ValueError("Expected a positive finite volatility estimate")
    return TICK * ceil(min(20, max(3, 2 * atr)) / TICK)


def _tape(raw):
    if raw.ndim != 2 or raw.shape[1] < 2:
        raise ValueError("Expected observed session seconds and ES marks")
    t, p = raw[:, :2].T
    if (
        not np.isfinite(t).all()
        or (t < 0).any()
        or (t != np.floor(t)).any()
        or (np.diff(t) <= 0).any()
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (p % TICK).any()
    ):
        raise ValueError("Expected increasing whole seconds and positive ES tick prices")
    return t.astype(np.int64), np.ascontiguousarray(p, dtype=float)


class _Window(NamedTuple):
    due: int
    deadline: int
    limit: int
    cut: int
    gap: int | None


def _window(day, t, p, s, trigger, mark=None):
    """Share interruption detection across both sides, both delays and fixed exits."""
    if not eligible(day, s, 10) or not s <= trigger < s + 120 + MAX_GAP:
        raise ValueError("Expected an eligible parent and a timely decision")
    a, i = int(t.searchsorted(s)), int(t.searchsorted(trigger))
    if i >= len(t) or t[a] != s or t[i] != trigger or (mark is not None and p[i] != mark):
        raise ValueError("Decision or parent does not match an observed mark")
    due, limit = int(s) + HOLD, end(day, s)
    deadline = int(t.searchsorted(due))
    upper = min(deadline + 1, int(t.searchsorted(limit)))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    return _Window(due, deadline, limit, cut, gap)


class _Exit(NamedTuple):
    exit_s: int
    exit: float | None
    reason: str
    gross: float | None
    net: float | None
    stop_s: int | None
    high: float | None
    low: float | None
    intra_drawdown: float | None
    target_s: int | None


def _settle(t, p, w, e, delay, side, pts, target_pts=None, locks=()):
    """Price one leg. A missing distance means an unprotected fixed-clock exit."""
    if e >= w.cut:
        release = w.limit if w.gap is None else int(t[w.gap])
        return _Exit(release, None, "cancel", 0.0, 0.0, None, 0.0, 0.0, 0.0, None)

    entry = float(p[e])
    k, reason, stop_s, target_s = w.deadline, "time", None, None
    if pts is not None:
        # Only a continuous, strictly pre-deadline observation can send a new
        # order. A reversal during the execution delay never cancels it.
        move = (p[e : min(w.cut, k)] - entry) * side
        hit = move <= -pts
        # Raised stops become active on the actual earlier target fills.
        # Applying them only to the suffix preserves every pending order.
        for when, floor in locks:
            start = int(t.searchsorted(when)) - e
            hit[start:] |= move[start:] <= floor
        if target_pts is not None:
            hit |= move >= target_pts
        j = int(hit.argmax())
        if hit[j]:
            at = int(t[e + j])
            if target_pts is not None and move[j] >= target_pts:
                target_s = at
            else:
                stop_s = at
            ready = at + delay // 2
            if ready <= w.due:
                k = int(t.searchsorted(ready))
                reason = "stop" if stop_s is not None else "target"

    if k >= w.cut:
        if w.gap is None:
            return _Exit(
                w.limit, None, "unresolved", None, None, stop_s, None, None, None, target_s
            )
        k, reason = w.gap, "gap"

    price = float(p[k])
    gross = side * (price - entry) * USD
    net = round(gross - FEES[delay], 2)
    high = low = draw = None
    if pts is not None:
        # Include the fill and any observations after an order was sent.
        values = (p[e : k + 1] - entry) * (side * USD)
        peak = np.maximum.accumulate(values)
        high, low = float(peak[-1]), float(values.min())
        draw = float((peak - values).max())
    return _Exit(int(t[k]), price, reason, gross, net, stop_s, high, low, draw, target_s)


def _check_order(pts, side, delay, target_pts=None):
    if (
        side not in (-1, 1)
        or delay not in FEES
        or not 3 <= pts <= 20
        or pts % TICK
        or (
            target_pts is not None
            and (not isfinite(target_pts) or target_pts <= 0 or target_pts % TICK)
        )
    ):
        raise ValueError("Expected a side, 6/12-second delay and valid tick distances")


def _contract(t, p, w, e, delay, side, pts, target_pts=None, locks=()):
    result = _settle(t, p, w, e, delay, side, pts, target_pts, locks)
    return dict(
        stop_pts=pts,
        target_pts=target_pts,
        entry_s=int(t[e]) if e < w.cut else None,
        entry=float(p[e]) if e < w.cut else None,
        **result._asdict(),
    )


def leg(day, raw, s, trigger, pts, side, delay=6, target_pts=None):
    """Price one whole MES with an optional profit target, in points from entry."""
    _check_order(pts, side, delay, target_pts)
    t, p = _tape(raw)
    w = _window(day, t, p, s, trigger)
    e = int(t.searchsorted(trigger + delay))
    return _contract(t, p, w, e, delay, side, pts, target_pts)


def three_legs(t, p, row, delay):
    """Alternative instructions for m9_three.combine on validated session arrays."""
    pts = row.pts
    _check_order(pts, row.side, delay)
    w = _window(row.date, t, p, row.s, row.trigger, row.mark)
    e = int(t.searchsorted(row.trigger + delay))
    half = TICK * ceil(pts / (2 * TICK))
    cover = TICK * ceil(FEES[delay] / (USD * TICK))

    def price(target=None, locks=()):
        return _contract(t, p, w, e, delay, row.side, pts, target, locks)

    base, first, second = price(), price(half), price(pts)
    ladder = first, second, base
    ratchet = ladder
    if first["reason"] == "target":
        locks = [(first["exit_s"], cover)]
        protected = price(pts, locks)
        if protected["reason"] == "target":
            locks.append((protected["exit_s"], half))
        ratchet = first, protected, price(locks=locks)
    return dict(base=(base,) * 3, ladder=ladder, ratchet=ratchet)


_FIELDS = [
    "entry_s",
    "entry",
    *(f"{side}_{field}" for side in ("long", "short") for field in _Exit._fields[:-1]),
    *(f"fixed_{field}" for field in _Exit._fields[:5]),
]
COLUMNS = ["pts", *(f"{key}_{field}" for key in DELAYS for field in _FIELDS)]


def paths(day, raw, events):
    """Return one aligned row per observed decision, including failed executions.

    Only pts is known at decision time. All n_ (ordinary) and z_ (stress)
    fields are outcomes. The fixed-clock gross is for a long MES.
    """
    records = []
    if len(events):
        if "date" in events and not events.date.eq(day).all():
            raise ValueError("Expected a single session")
        t, p = _tape(raw)
        fields = events[["s", "trigger", "mark", "atr"]]
        for s, trigger, mark, atr in fields.itertuples(index=False, name=None):
            pts = distance(atr)
            w = _window(day, t, p, s, trigger, mark)
            row = [pts]
            for delay in DELAYS.values():
                e = int(t.searchsorted(trigger + delay))
                row.extend((int(t[e]), float(p[e])) if e < w.cut else (None, None))
                for side in (1, -1):
                    row.extend(_settle(t, p, w, e, delay, side, pts)[:-1])
                row.extend(_settle(t, p, w, e, delay, 1, None)[:5])
            records.append(row)
    frame = pd.DataFrame(records, index=events.index, columns=COLUMNS)
    # A whole session can lack a stop, a fill or an exit. Keep numeric
    # columns numeric even when their only observed value is missing.
    for key in frame.select_dtypes(include="object"):
        if not key.endswith("_reason"):
            frame[key] = frame[key].astype(float)
    return frame
