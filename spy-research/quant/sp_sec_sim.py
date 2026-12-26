"""Fixed-horizon SPY simulation on the 90-second New York decision grid."""

from itertools import pairwise
from math import isfinite

import numpy as np

from .sp_evaluate import edge_required
from .sp_setup import clock
from .sp_study import SIZE, money, spy_cash


def _clock(seconds):
    minute, second = divmod(seconds, 60)
    return f"{clock(minute)}:{second:02d}"


def simulate(calendar, dates, marks, scores, *, delayed=False, friction=0.01):
    """Return realized daily net, completed trades and unresolved selected attempts.

    Rows contain seconds from 09:30, spot, sigma in bp, then the primary and
    delayed pairs of reference prices. Forecasts are already back in bp.
    Times in both logs are scheduled targets, not observed print times.
    """
    if dates.ndim != 1 or scores.shape != dates.shape or marks.shape != (len(dates), 7):
        raise ValueError("Expected a date, seven marks and a forecast per decision")
    if any(a >= b for a, b in pairwise(calendar)):
        raise ValueError("Calendar dates must be strictly increasing")
    if not isfinite(friction) or friction < 0:
        raise ValueError("Expected nonnegative, finite per-fill friction")
    if not np.isfinite(scores).all() or not (np.isfinite(marks[:, 1]) & (marks[:, 1] > 0)).all():
        raise ValueError("Expected finite forecasts and positive finite decision prices")
    # Even the delayed exit plus six seconds of tolerance precedes the next decision.
    times = marks[:, 0]
    if not ((times >= 2100) & (times <= 22800) & ((times - 2100) % 90 == 0)).all():
        raise ValueError("Expected decisions every 90 seconds from 10:05 through 15:50 ET")

    daily = dict.fromkeys(calendar, 0.0)
    ledger, unresolved = [], []
    offset, column = (9, 5) if delayed else (6, 3)
    previous = None
    for day, row, score in zip(dates, marks, scores, strict=True):
        day = str(day)
        t = int(row[0])
        if day != previous:
            if day not in daily or (previous is not None and day < previous):
                raise ValueError("Decision dates must follow the supplied calendar")
            previous = day
            last_time = -1
            attempts = 0
            halted = False
        if t <= last_time:
            raise ValueError("Decision times must be strictly increasing within each day")
        last_time = t
        if halted or attempts >= 5 or daily[day] <= -100:
            continue
        spot = float(row[1])
        side = 1 if score > 0 else -1
        # Stress changes realized costs, never the ex ante hurdle.
        # At 100 shares even commission plus the reserve and two adverse
        # cents already make the hurdle at least $5. Avoid pricing tiny signals.
        expected = abs(score) * spot * SIZE / 10000
        if expected < 5 or expected < edge_required(spot, side):
            continue
        attempts += 1
        decision = dict(
            date=day,
            time=_clock(t),
            entry_time=_clock(t + offset),
            exit_time=_clock(t + offset + 60),
            side=side,
            forecast_bp=float(score),
            spot=spot,
        )
        entry, exit_at = row[column : column + 2]
        if not isfinite(entry) or not isfinite(exit_at):
            reason = "missing_entry" if not isfinite(entry) else "missing_exit"
            unresolved.append(dict(**decision, reason=reason))
            halted = True
            continue
        cash = spy_cash(entry, exit_at, side, friction)
        daily[day] = money(daily[day] + cash["net"])
        ledger.append({**decision, **cash})
    return daily, ledger, unresolved
