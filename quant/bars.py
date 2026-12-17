"""One-minute MNQ trade bars and a next-open, single-contract simulator."""

import csv
import re
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

from .model import Risk, Settings, Trade
from .quotes import _ticks
from .signals import MinuteSignal

_EASTERN = ZoneInfo("America/New_York")
_OPEN, _CLOSE = time(9, 30), time(16)
_MINUTE = timedelta(minutes=1)
_COUNT = 390
_ENTRY_CUTOFF = _COUNT - 5  # No entries starting at 15:55 Eastern.
_HEADER = ["timestamp", "open", "high", "low", "close", "volume"]
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:00")


@dataclass(frozen=True, slots=True)
class Bar:
    """Start of a one-minute interval in UTC, with prices in MNQ ticks."""

    ts: datetime
    open: int
    high: int
    low: int
    close: int

    def __post_init__(self):
        if not isinstance(self.ts, datetime) or self.ts.utcoffset() is None:
            raise ValueError("bar timestamp requires a UTC offset")
        object.__setattr__(self, "ts", self.ts.astimezone(UTC))
        if self.ts.second or self.ts.microsecond:
            raise ValueError("bar timestamp must fall on a whole minute")
        if any(type(p) is not int or p <= 0 for p in (self.open, self.high, self.low, self.close)):
            raise ValueError("bar prices must be positive integer ticks")
        if not (self.low <= self.open <= self.high and self.low <= self.close <= self.high):
            raise ValueError("open and close must both be between low and high")


def _parse(row: list[str]) -> Bar:
    if len(row) != len(_HEADER):
        raise ValueError("expected timestamp,open,high,low,close,volume")
    stamp, *prices, volume = row
    if not _STAMP.fullmatch(stamp):
        raise ValueError("expected Eastern timestamp YYYY-MM-DD HH:MM:00")
    local = datetime.fromisoformat(stamp).replace(tzinfo=_EASTERN)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise ValueError("ambiguous or nonexistent Eastern minute")
    if not (volume.isascii() and volume.isdigit() and int(volume) > 0):
        raise ValueError("volume must be a positive integer")
    return Bar(local, *(_ticks(p, field) for p, field in zip(prices, _HEADER[1:5])))


def read_days(path: Path, start: date, end: date) -> dict[date, list[Bar]]:
    """Validate a FirstRateData CSV and select complete Eastern weekdays, inclusive."""
    if start > end:
        raise ValueError("start must be on or before end")
    days: dict[date, list[Bar]] = {}
    previous = None
    with Path(path).open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, strict=True)
        try:
            for row in rows:
                if rows.line_num == 1 and row == _HEADER:
                    continue
                bar = _parse(row)
                if previous is not None and bar.ts <= previous:
                    raise ValueError("timestamps must be strictly increasing")
                previous = bar.ts
                local = bar.ts.astimezone(_EASTERN)
                day = local.date()
                if start <= day <= end and day.weekday() < 5 and _OPEN <= local.time() < _CLOSE:
                    days.setdefault(day, []).append(bar)
        except (csv.Error, ValueError, OverflowError) as exc:
            raise ValueError(f"{path}:{rows.line_num}: {exc}") from exc
    if previous is None:
        raise ValueError(f"{path} contains no bars")

    # With strictly increasing whole-minute labels in this window, 390 rows
    # prove completeness. Include entirely absent weekdays in the warning.
    omitted = 0
    examples = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day.weekday() < 5 and len(days.get(day, ())) != _COUNT:
            count = len(days.pop(day, []))
            omitted += 1
            if len(examples) < 12:
                examples.append(f"{day} ({count}/{_COUNT})")
    if omitted:
        summary = ", ".join(examples) + (", …" if omitted > len(examples) else "")
        noun = "weekday" if omitted == 1 else "weekdays"
        warnings.warn(
            f"Skipped {omitted} incomplete {noun} (ET) including {summary}",
            RuntimeWarning,
            stacklevel=2,
        )
    return days


class _Signal(Protocol):
    def update(self, close_ticks: float, /) -> int: ...


@dataclass(frozen=True, slots=True)
class _Position:
    signal_ts: datetime
    entry_ts: datetime
    side: int
    entry: int


def _exit(
    pos: _Position,
    bar: Bar,
    settings: Settings,
    last: bool,
    stop_first: bool,
) -> Trade | None:
    side = pos.side
    stop = pos.entry - side * settings.stop_ticks
    target = pos.entry + side * settings.target_ticks
    price, ts = bar.open, bar.ts
    # The open is observable before either extreme. Never allow a later high
    # or low to change the outcome of a gap, timeout or scheduled flatten.
    if side * (bar.open - stop) <= 0:
        reason = "stop"
    elif side * (bar.open - target) >= 0:
        reason, price = "target", target
    elif last:
        reason = "session_end"
    elif bar.ts - pos.entry_ts >= timedelta(seconds=settings.max_hold_seconds):
        reason = "timeout"
    else:
        hit_stop = bar.low <= stop if side > 0 else bar.high >= stop
        hit_target = bar.high >= target if side > 0 else bar.low <= target
        if hit_stop and (stop_first or not hit_target):
            reason, price = "stop", stop
        elif hit_target:
            reason, price = "target", target
        else:
            return None
        ts += _MINUTE  # Intraminute sequence and precise fill time are unknown.
    return Trade(
        pos.signal_ts,
        pos.entry_ts,
        ts,
        side,
        pos.entry,
        price - side * settings.bar_cost_ticks,
        reason,
        2 * settings.fee_cents,
    )


def simulate_day(
    bars: list[Bar],
    settings: Settings,
    *,
    delay_bars: int = 0,
    flip: bool = False,
    stop_first: bool = True,
    signal_factory: Callable[[], _Signal] = MinuteSignal,
) -> list[Trade]:
    """Run one complete 09:30–16:00 Eastern weekday, starting and ending flat."""
    if settings.max_hold_seconds % 60:
        raise ValueError("one-minute replay requires max_hold_seconds divisible by 60")
    if type(delay_bars) is not int or delay_bars < 0:
        raise ValueError("delay_bars must be a nonnegative integer")
    if len(bars) != _COUNT:
        raise ValueError(f"expected {_COUNT} bars for one full session")
    opening = bars[0].ts.astimezone(_EASTERN)
    if (
        opening.weekday() >= 5
        or opening.time() != _OPEN
        or any(bar.ts != bars[0].ts + i * _MINUTE for i, bar in enumerate(bars))
    ):
        raise ValueError("expected consecutive weekday bars starting at 09:30 Eastern")

    signal = signal_factory()
    risk = Risk(settings)
    cost = settings.bar_cost_ticks
    trades: list[Trade] = []
    pending: tuple[int, datetime, int] | None = None
    position = None
    for i, bar in enumerate(bars):
        if pending is not None and i == pending[0]:
            _, signal_ts, side = pending
            pending = None
            if not risk.block(bar.ts, cost):
                position = _Position(signal_ts, bar.ts, side, bar.open + side * cost)

        if position is not None:
            trade = _exit(position, bar, settings, i == _COUNT - 1, stop_first)
            if trade is not None:
                trades.append(trade)
                risk.record(trade)
                position = None

        # Update even while occupied. Only a completed, eligible close may
        # schedule one entry, at the next open plus any extra delay.
        side = signal.update(bar.close)
        if type(side) is not int or side not in (-1, 0, 1):
            raise ValueError("signal must return -1, 0 or 1")
        due = i + 1 + delay_bars
        if side and pending is None and position is None and due < _ENTRY_CUTOFF:
            signal_ts = bar.ts + _MINUTE
            if not risk.block(signal_ts, cost):
                pending = (due, signal_ts, -side if flip else side)
    return trades
