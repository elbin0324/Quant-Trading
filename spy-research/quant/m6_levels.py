"""Preassigned cash and put levels and controls. See docs/m6-levels.md."""

from datetime import date
from functools import lru_cache
from math import isfinite, log
from pathlib import Path

import numpy as np

from .m2_sim import MAX_GAP, sessions
from .m5_quality import roll_window

OPEN, CLOSE = 55800, 79200
SLOT = 3  # 09:45 Eastern
RELEASE = OPEN + SLOT * 300
BIN = 20  # ES points


def load_walls(day, folder=Path("data")):
    """Read the private Model 3 extension from tools.m6_walls, when available."""
    path = folder / "m6walls" / f"{day}.npz"
    if not path.is_file():
        return None
    with np.load(path, allow_pickle=False) as archive:
        w = dict(archive)
    if str(w["day"]) != day or not str(w["older"]) < str(w["recent"]) < day:
        raise ValueError("Expected a same-session map based on strictly earlier option chains")
    strikes = w["strikes"]
    if (
        strikes.ndim != 1
        or not len(strikes)
        or not np.isfinite(strikes).all()
        or strikes[0] <= 0
        or (np.diff(strikes) <= 0).any()
        or w["puts"].shape != (78, len(strikes))
        or any(w[key].shape != (78,) for key in ("spot", "es", "stamp", "basis", "call_wall"))
    ):
        raise ValueError("Invalid five-minute options grid")
    return w


@lru_cache(maxsize=8)
def _previous(year):
    days = sessions(f"{int(year) - 1}-12-01", f"{year}-12-31")
    return dict(zip(days[1:], days))


def _cash_range(previous, folder):
    """Require the immediate prior full session. Never look back through an archive hole."""
    path = folder / "m3bars" / f"{previous}.npy"
    if path.is_file():
        bars = np.load(path, allow_pickle=False)
        left, right = bars[:, 0].searchsorted((OPEN // 60, CLOSE // 60))
        cash = bars[left:right]
        if not np.array_equal(cash[:, 0], np.arange(OPEN // 60, CLOSE // 60)):
            return None
        prices = cash[:, 2:4]
        if not np.isfinite(prices).all() or (prices <= 0).any() or (prices % 0.25).any():
            return None
        if (prices[:, 0] < prices[:, 1]).any():
            return None
        return float(prices[:, 0].max()), float(prices[:, 1].min()), "bars"

    # The separate minute archive ends before the ES snapshots do.
    path = folder / "m2" / f"{previous}.npy"
    if not path.is_file():
        return None
    a = np.load(path, allow_pickle=False)
    left, right = a[:, 0].searchsorted((OPEN, CLOSE))
    t, p = a[left:right, :2].T
    if (
        not len(t)
        or not np.isfinite([t, p]).all()
        or (p <= 0).any()
        or (p % 0.25).any()
        or (np.diff(t) <= 0).any()
        or (np.diff(np.r_[OPEN, t, CLOSE]) > MAX_GAP).any()
        or (abs(np.diff(p)) > 0.005 * p[:-1]).any()
    ):
        return None
    moves = t[np.r_[True, np.diff(p) != 0]]
    if (np.diff(np.r_[moves, CLOSE]) >= 180).any():
        return None
    return float(p.max()), float(p.min()), "sampled"


def _pre_mark(a, release):
    i = a[:, 0].searchsorted(release) - 1
    if i < 0 or release - a[i, 0] > MAX_GAP:
        return None
    return int(a[i, 0]), float(a[i, 1])


def _match(day, price, candidates, anchor, d):
    """Nearest same-side level in the same bin. Prefer farther on odd calendar ordinals."""
    distance = d * (price - anchor)
    if distance <= 0:
        return None
    choices = [
        p
        for p in candidates
        if p != price and d * (p - anchor) > 0 and d * (p - anchor) // BIN == distance // BIN
    ]
    preference = -1 if date.fromisoformat(day).toordinal() % 2 else 1
    return min(choices, key=lambda p: (abs(p - price), preference * d * (p - anchor)), default=None)


def _cash_menu(day, a, previous, folder):
    mark = _pre_mark(a, OPEN)
    if mark is None or roll_window(previous):
        return []
    prior = _cash_range(previous, folder)
    if prior is None:
        return []
    stamp, anchor = mark
    high, low, source = prior
    items = []
    for level, price, d in (("prior_cash_high", high, 1), ("prior_cash_low", low, -1)):
        candidates = [p for p in (price - 5, price + 5) if min(abs(high - p), abs(low - p)) >= 5]
        control = _match(day, price, candidates, anchor, d)
        for book, p in (("cash", price), ("shadow", control)):
            if p is not None:
                items.append(
                    dict(
                        book=book,
                        level=level,
                        price=p,
                        d=d,
                        start=OPEN,
                        end=CLOSE,
                        matched=control is not None,
                        source=source,
                        asof=previous,
                        anchor=anchor,
                        anchor_s=stamp,
                        distance=abs(p - anchor),
                        strike=0.0,
                        basis=0.0,
                        spot=0.0,
                    )
                )
    return items


def _downside(w, k):
    """Find the strongest eligible strike strictly below both pre-publication marks."""
    strikes, values = w["strikes"], w["puts"][k]
    prices = np.rint(4 * (10 * strikes + w["basis"][k])) / 4
    eligible = (strikes < w["spot"][k]) & (prices < w["es"][k]) & (values > 0)
    peak = int(np.argmax(np.where(eligible, values, 0))) if eligible.any() else None
    return peak, eligible, prices


def _put_menu(day, a, w):
    if w is None or not isfinite(w["stamp"][SLOT]):
        return []
    mark = _pre_mark(a, RELEASE)
    if mark is None:
        return []
    stamp, anchor = mark
    if stamp != w["stamp"][SLOT] or anchor != w["es"][SLOT]:
        raise ValueError("Options release and ES tape disagree")
    peak, eligible, prices = _downside(w, SLOT)
    if peak is None:
        return []
    strikes = w["strikes"]
    same_grid = np.rint(1000 * (strikes - strikes[peak])).astype(int) % 1000 == 0
    controls = eligible & same_grid & (strikes != w["call_wall"][SLOT])
    control = _match(day, prices[peak], prices[controls], anchor, -1)
    items = []
    for book, p in (("put", prices[peak]), ("strike", control)):
        if p is not None:
            idx = int(prices.searchsorted(p))
            items.append(
                dict(
                    book=book,
                    level="put_wall",
                    price=float(p),
                    d=-1,
                    start=RELEASE,
                    end=CLOSE,
                    matched=control is not None,
                    source="spy",
                    asof=str(w["recent"]),
                    anchor=anchor,
                    anchor_s=stamp,
                    distance=float(anchor - p),
                    strike=float(strikes[idx]),
                    basis=float(w["basis"][SLOT]),
                    spot=float(w["spot"][SLOT]),
                    _walls=w,
                )
            )
    return items


def menu(day, a, refs, folder=Path("data")):
    """Daily menu. Each item becomes available at start and expires before end.

    The shared caller also supplies Model 4 references. Those can span missing
    days, so use the calendar predecessor directly for this experiment.
    """
    previous = _previous(day[:4]).get(day)
    if previous is None or roll_window(day):
        return []
    items = _cash_menu(day, a, previous, folder)
    items.extend(_put_menu(day, a, load_walls(day, folder)))
    return items


def features(item, s):
    """Value a frozen strike with the latest scheduled map, without carrying over gaps."""
    x = dict(
        gamma_ok=0,
        gamma=0.0,
        share=0.0,
        open_growth=0.0,
        growth_ok=0,
        growth=0.0,
        rotation_ok=0,
        rotated=0,
        shift=0.0,
        still_wall=0,
    )
    if "_walls" not in item or not item["start"] <= s < item["end"]:
        return x
    w = item["_walls"]
    k = int((s - OPEN) // 300)
    strikes = w["strikes"]
    idx = int(strikes.searchsorted(item["strike"]))
    gamma = float(w["puts"][k, idx])
    if not isfinite(gamma) or gamma <= 0:
        return x
    current, _, _ = _downside(w, k)
    x.update(
        gamma_ok=1,
        gamma=gamma,
        share=gamma / float(w["puts"][k].sum()),
        open_growth=log(gamma) - log(w["puts"][SLOT, idx]),
        still_wall=int(current == idx),
    )
    old = float(w["puts"][k - 1, idx])
    if isfinite(old) and old > 0:
        x.update(growth_ok=1, growth=log(gamma) - log(old))
    previous, _, _ = _downside(w, k - 1)
    if current is not None and previous is not None:
        x.update(
            rotation_ok=1,
            rotated=int(current != previous),
            shift=float(strikes[current] - strikes[previous]),
        )
    return x
