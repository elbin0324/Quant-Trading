"""Strict, chronological daily data, with optional explicit price adjustment."""

from __future__ import annotations

import csv
import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date as Date
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from pathlib import Path
from typing import TypeAlias

Number: TypeAlias = Decimal | int | float


def decimal_value(value: object, name: str) -> Decimal:
    """Preserve decimal inputs and convert floats via their shortest decimal string."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        raise ValueError(f"{name} must be numeric")
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


@dataclass(frozen=True, slots=True, init=False)
class Bar:
    date: Date
    open: Decimal
    close: Decimal
    high: Decimal | None
    low: Decimal | None
    volume: Decimal | None

    def __init__(
        self,
        date: Date,
        open: Number,
        close: Number,
        high: Number | None = None,
        low: Number | None = None,
        volume: Number | None = None,
    ) -> None:
        if type(date) is not Date:
            raise ValueError("a daily bar needs a calendar date")
        object.__setattr__(self, "date", date)
        for name, value in (("open", open), ("close", close), ("high", high), ("low", low)):
            price = (
                None if value is None and name in ("high", "low") else decimal_value(value, name)
            )
            if price is not None and price <= 0:
                raise ValueError(f"{name} must be positive")
            object.__setattr__(self, name, price)
        object.__setattr__(
            self, "volume", decimal_value(volume, "volume") if volume is not None else None
        )
        if self.high is not None and self.high < max(self.open, self.close):
            raise ValueError("high is below the open or close")
        if self.low is not None and self.low > min(self.open, self.close):
            raise ValueError("low is above the open or close")
        if self.volume is not None and self.volume < 0:
            raise ValueError("volume must be nonnegative")


def validate_order(bars: Sequence[Bar]) -> None:
    if not bars:
        raise ValueError("empty price history")
    for previous, current in pairwise(bars):
        if current.date <= previous.date:
            raise ValueError(
                f"dates must increase strictly, found {current.date} after {previous.date}"
            )


def _parse_row(row: dict[str, str], adjust: bool) -> Bar:
    day = Date.fromisoformat(row["date"].strip())
    if day.isoformat() != row["date"].strip():
        raise ValueError("dates must use YYYY-MM-DD")
    close = Decimal(row["close"])
    bar = Bar(
        day,
        Decimal(row["open"]),
        close,
        Decimal(row["high"]) if "high" in row else None,
        Decimal(row["low"]) if "low" in row else None,
        Decimal(row["volume"]) if "volume" in row else None,
    )
    if not adjust:
        return bar
    adj_close = Decimal(row["adjclose"])
    if not adj_close.is_finite() or adj_close <= 0:
        raise ValueError("adjusted close must be finite and positive")
    return Bar(
        day,
        bar.open * adj_close / close,
        adj_close,
        bar.high * adj_close / close if bar.high is not None else None,
        bar.low * adj_close / close if bar.low is not None else None,
        bar.volume,
    )


@dataclass(frozen=True, slots=True)
class History:
    bars: list[Bar]
    unused_adjustment: bool = False

    @property
    def warnings(self) -> tuple[str, ...]:
        return _warnings(self.bars, self.unused_adjustment)


def _warnings(bars: Sequence[Bar], unused_adjustment: bool) -> tuple[str, ...]:
    messages = []
    if unused_adjustment:
        messages.append(
            "An adjusted close column was ignored. Use --adjust if the OHLC values "
            "are raw. Splits and dividends can distort returns."
        )
    jumps = []
    gaps = []
    for prev, bar in pairwise(bars):
        change = bar.open / prev.close - 1
        if abs(change) >= Decimal("0.30"):
            jumps.append((change, bar.date))
        days = (bar.date - prev.date).days
        if days > 7:
            gaps.append((days, prev.date, bar.date))
    if jumps:
        jump, day = max(jumps, key=lambda item: abs(item[0]))
        messages.append(
            f"Found {len(jumps)} close-to-open {'move' if len(jumps) == 1 else 'moves'} of at least 30%. "
            f"The largest was {jump:+.2%} on {day}. Check corporate actions and data quality."
        )
    if gaps:
        length, first, last = max(gaps)
        messages.append(
            f"Found {len(gaps)} {'gap' if len(gaps) == 1 else 'gaps'} longer than 7 calendar days. The longest spans "
            f"{length} days from {first} to {last}. Check for missing sessions."
        )
    zero_volume = sum(bar.volume == 0 for bar in bars)
    if zero_volume:
        messages.append(
            f"Zero volume on {zero_volume} {'session' if zero_volume == 1 else 'sessions'}. The simulation assumes liquidity at each open."
        )
    return tuple(messages)


def load_history(path: str | Path, *, adjust: bool = False) -> History:
    """Load one instrument. Never fill gaps, sort dates, or silently drop invalid bars."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = ["".join(name.lower().replace("_", "").split()) for name in next(reader, ())]
        if len(set(headers)) != len(headers) or "" in headers:
            raise ValueError("duplicate or empty column names")
        needed = {"date", "open", "close"}
        if adjust:
            needed.add("adjclose")
        if missing := needed.difference(headers):
            raise ValueError(f"missing CSV columns {', '.join(sorted(missing))}")
        bars: list[Bar] = []
        instrument: tuple[str, ...] | None = None
        for values in reader:
            if not values:
                continue
            try:
                if len(values) != len(headers):
                    raise ValueError(f"expected {len(headers)} columns, received {len(values)}")
                row = dict(zip(headers, values, strict=True))
                ticker = tuple(row[field].strip() for field in ("symbol", "ticker") if field in row)
                if any(not value for value in ticker):
                    raise ValueError("empty instrument identifier")
                if instrument is not None and instrument != ticker:
                    raise ValueError("price history must contain one instrument")
                instrument = ticker
                bars.append(_parse_row(row, adjust))
            except InvalidOperation as exc:
                raise ValueError(f"CSV line {reader.line_num} contains an invalid number") from exc
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num} — {exc}") from exc
    validate_order(bars)
    return History(bars, "adjclose" in headers and not adjust)


def read_csv(path: str | Path, *, adjust: bool = False) -> list[Bar]:
    """Read daily bars. Use load_history to also access data quality warnings."""
    return load_history(path, adjust=adjust).bars


def write_csv(path: str | Path, bars: Iterable[Bar]) -> None:
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date", "open", "close"])
        writer.writerows((bar.date, bar.open, bar.close) for bar in bars)


def synthetic_bars(count: int = 1500, seed: int = 42) -> list[Bar]:
    """Generate a repeatable weekday series with overnight gaps and different regimes."""
    generator = random.Random(seed)
    day = Date(2020, 1, 1)
    close = 100.0
    bars: list[Bar] = []
    while len(bars) < count:
        if day.weekday() < 5:
            drift, vol = ((0.0007, 0.009), (-0.0005, 0.017), (0.0001, 0.012))[len(bars) // 180 % 3]
            opening = close * math.exp(generator.gauss(0, vol * 0.4))
            close = opening * math.exp(generator.gauss(drift, vol))
            bars.append(Bar(day, Decimal(f"{opening:.4f}"), Decimal(f"{close:.4f}")))
        day += timedelta(days=1)
    return bars
