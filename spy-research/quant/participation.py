"""Frozen three-minute MNQ continuation study. See docs/participation.md."""

import csv
from collections import deque
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import accumulate
from pathlib import Path
from random import Random

from .bars import _CLOSE, _COUNT, _EASTERN, _HEADER, _MINUTE, _OPEN, Bar, _parse
from .model import TICK_CENTS, Risk, Settings, Trade
from .research import metrics

# Cash equity holidays and early closes for this specific historical window.
_EXCLUDED = {
    date.fromisoformat(day)
    for day in """
    2022-11-24 2022-11-25 2022-12-26
    2023-01-02 2023-01-16 2023-02-20 2023-04-07 2023-05-29 2023-06-19
    2023-07-03 2023-07-04 2023-09-04 2023-11-23 2023-11-24 2023-12-25
    2024-01-01 2024-01-15 2024-02-19 2024-03-29 2024-05-27 2024-06-19
    2024-07-03 2024-07-04 2024-09-02 2024-11-28 2024-11-29 2024-12-24 2024-12-25
    2025-01-01 2025-01-09 2025-01-20 2025-02-17 2025-04-18 2025-05-26
    2025-06-19 2025-07-03 2025-07-04 2025-09-01 2025-11-27 2025-11-28
    """.split()
}
_SLOTS = range(10, 381, 5)  # Minutes after the 09:30 Eastern open
_LOOKBACK = 20
_Frame = dict[int, tuple[Bar, int]]


def _sessions(path: Path) -> Iterator[tuple[date, _Frame]]:
    """Yield every scheduled full date within the file, including empty ones."""
    previous = day = None
    bars: _Frame = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, strict=True)
        try:
            if next(rows, None) != _HEADER:
                raise ValueError(f"expected header {','.join(_HEADER)}")
            for row in rows:
                bar = _parse(row)
                if previous is not None and bar.ts <= previous:
                    raise ValueError("timestamps must be strictly increasing")
                previous = bar.ts
                local = bar.ts.astimezone(_EASTERN)
                if not date(2022, 11, 1) <= local.date() <= date(2025, 11, 30):
                    raise ValueError("study calendar covers November 2022 through November 2025")
                if not _OPEN <= local.time() < _CLOSE:
                    raise ValueError("expected selected regular-hours bars")
                day = day or local.date()
                while day < local.date():
                    if day.weekday() < 5 and day not in _EXCLUDED:
                        yield day, bars
                    bars = {}
                    day += timedelta(days=1)
                minute = (local.hour - _OPEN.hour) * 60 + local.minute - _OPEN.minute
                bars[minute] = bar, int(row[-1])
        except (csv.Error, ValueError, OverflowError) as exc:
            raise ValueError(f"{path}:{rows.line_num}: {exc}") from exc
    if day is not None and day.weekday() < 5 and day not in _EXCLUDED:
        yield day, bars


class Participation:
    """Each clock slot gets exactly one observation per scheduled session."""

    def __init__(self):
        self.history = {slot: deque(maxlen=_LOOKBACK) for slot in _SLOTS}

    def update(self, slot: int, window: list[tuple[Bar, int]]) -> int:
        history = self.history[slot]
        # Valid input volumes are strictly positive. Zero marks a missing window.
        volume = sum(v for _, v in window) if len(window) == 3 else 0
        eligible = volume > 0 and len(history) == _LOOKBACK and 0 not in history
        if eligible:
            # Twice the median permits an exact comparison using integer counts.
            prior = sorted(history)
            eligible = 4 * volume >= 3 * (prior[9] + prior[10])
        history.append(volume)
        if not eligible:
            return 0
        move = window[-1][0].close - window[0][0].open
        extent = max(bar.high for bar, _ in window) - min(bar.low for bar, _ in window)
        if not extent or abs(move) * 10 < extent * 7:
            return 0
        return 1 if move > 0 else -1


def _execute(
    day: date,
    bars: _Frame,
    signals: dict[int, int],
    settings: Settings,
) -> tuple[list[Trade], int]:
    opening = datetime.combine(day, _OPEN, _EASTERN).astimezone(UTC)
    cost = settings.bar_cost_ticks
    risk = Risk(settings)
    trades: list[Trade] = []
    missed = 0
    for slot, side in signals.items():
        at = opening + slot * _MINUTE
        if trades and trades[-1].exit_ts > at:
            continue  # A delayed exit still occupies the position.
        if risk.block(at, cost):
            continue
        if slot + 1 not in bars:
            missed += 1
            continue
        entry, _ = bars[slot + 1]
        if risk.block(entry.ts, cost):
            continue
        due = slot + 4
        minute = due
        while minute < _COUNT and minute not in bars:
            minute += 1
        if minute == _COUNT:
            raise ValueError(f"unresolved position entered at {entry.ts.isoformat()}")
        exit_bar, _ = bars[minute]
        trade = Trade(
            at,
            entry.ts,
            exit_bar.ts,
            side,
            entry.open + side * cost,
            exit_bar.open - side * cost,
            "timeout" if minute == due else "delayed_exit",
            2 * settings.fee_cents,
        )
        trades.append(trade)
        risk.record(trade)
    return trades, missed


def _interval(daily: list[int]) -> list[float]:
    """Seeded circular moving-block bootstrap of daily P&L in cents."""
    block, draws = 10, 5000
    n = len(daily)
    if n < block:
        raise ValueError("need 20 warmup dates and at least 10 test sessions")
    rng = Random(37517)
    full, tail = divmod(n, block)
    prefix = list(accumulate(daily + daily[:block], initial=0))
    totals = [prefix[i + block] - prefix[i] for i in range(n)]
    means = []
    for _ in range(draws):
        total = sum(totals[rng.randrange(n)] for _ in range(full))
        if tail:
            start = rng.randrange(n)
            total += prefix[start + tail] - prefix[start]
        means.append(total / n)
    means.sort()
    return [round(means[int(p * (draws - 1))], 2) for p in (0.025, 0.975)]


def study(path: Path) -> tuple[dict, list[Trade]]:
    """Run the one prespecified rule on a quant.outrights selected CSV."""
    settings = Settings()
    stressed = replace(settings, bar_cost_ticks=settings.bar_cost_ticks + 1)
    signal = Participation()
    warmup = []
    daily = {}
    trades, extra = [], []
    missing_minutes = partial = absent = missed_entries = 0
    for day, bars in _sessions(path):
        missing_minutes += _COUNT - len(bars)
        partial += 0 < len(bars) < _COUNT
        absent += not bars
        signals = {}
        for slot in _SLOTS:
            window = [bars[i] for i in range(slot - 3, slot) if i in bars]
            side = signal.update(slot, window)
            if side:
                signals[slot] = side
        if len(warmup) < _LOOKBACK:
            warmup.append(str(day))
            continue
        base, missed = _execute(day, bars, signals, settings)
        stress, _ = _execute(day, bars, signals, stressed)
        trades.extend(base)
        extra.extend(stress)
        missed_entries += missed
        daily[str(day)] = sum(t.net_cents for t in base)

    interval = _interval(list(daily.values()))
    scenarios = {
        "Base case": metrics(trades),
        "Extra tick": metrics(extra),
        "Stay flat": metrics([]),
    }
    checks = {
        "Positive lower confidence bound": interval[0] > 0,
        "Profitable with one extra tick per side": scenarios["Extra tick"]["net"] > 0,
    }
    annual = {
        year: metrics([t for t in trades if str(t.exit_ts.year) == year])
        for year in sorted({day[:4] for day in daily})
    }
    audit = dict(
        missing_minutes=missing_minutes,
        partial_sessions=partial,
        absent_sessions=absent,
        missed_entries=missed_entries,
        delayed_exits=sum(t.reason == "delayed_exit" for t in trades),
        stressed_delayed_exits=sum(t.reason == "delayed_exit" for t in extra),
    )
    friction = len(trades) * 2 * settings.bar_cost_ticks * TICK_CENTS
    return dict(
        strategy="participation",
        warmup=[warmup[0], warmup[-1]],
        test=[min(daily), max(daily)],
        sessions=len(daily),
        daily=daily,
        interval=interval,
        checks=checks,
        stress=scenarios,
        annual=annual,
        audit=audit,
        active_sessions=len({t.entry_ts.date() for t in trades}),
        trades_per_session=round(len(trades) / len(daily), 4),
        mean_daily_cents=round(sum(daily.values()) / len(daily), 2),
        reference_gross=scenarios["Base case"]["gross"] + friction,
        verdict="Further paper testing" if all(checks.values()) else "Reject",
    ), trades
