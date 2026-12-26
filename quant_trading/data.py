"""Strict, chronological daily data, with optional explicit price adjustment."""

from __future__ import annotations

import csv
import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Bar:
    date: date
    open: Decimal
    close: Decimal
    high: Decimal | None = None
    low: Decimal | None = None
    volume: Decimal | None = None

    def __post_init__(self) -> None:
        for name, price in (
            ("open", self.open),
            ("close", self.close),
            ("high", self.high),
            ("low", self.low),
        ):
            if price is not None and (not price.is_finite() or price <= 0):
                raise ValueError(f"{name} must be finite and positive")
        if self.high is not None and self.high < max(self.open, self.close):
            raise ValueError("high is below the open or close")
        if self.low is not None and self.low > min(self.open, self.close):
            raise ValueError("low is above the open or close")
        if self.volume is not None and (not self.volume.is_finite() or self.volume < 0):
            raise ValueError("volume must be finite and nonnegative")


def validate_order(bars: Sequence[Bar]) -> None:
    if not bars:
        raise ValueError("empty price history")
    for previous, current in zip(bars, bars[1:], strict=False):
        if current.date <= previous.date:
            raise ValueError(
                f"dates must increase strictly, found {current.date} after {previous.date}"
            )


def _parse_row(row: dict[str, str], adjust: bool) -> Bar:
    day = date.fromisoformat(row["date"].strip())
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


def read_csv(path: Path, *, adjust: bool = False) -> list[Bar]:
    """Load one instrument. Never fill gaps, sort dates, or silently drop invalid bars."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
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
        instrument: str | None = None
        for values in reader:
            if not values:
                continue
            try:
                if len(values) != len(headers):
                    raise ValueError(f"expected {len(headers)} columns, received {len(values)}")
                row = dict(zip(headers, values, strict=True))
                ticker = row.get("symbol", row.get("ticker", "")).strip()
                if instrument is not None and instrument != ticker:
                    raise ValueError("price history must contain one instrument")
                instrument = ticker
                bars.append(_parse_row(row, adjust))
            except InvalidOperation as exc:
                raise ValueError(f"CSV line {reader.line_num} contains an invalid number") from exc
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num} — {exc}") from exc
    validate_order(bars)
    return bars


def write_csv(path: Path, bars: Iterable[Bar]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date", "open", "close"])
        writer.writerows((bar.date, bar.open, bar.close) for bar in bars)


def synthetic_bars(count: int = 1500, seed: int = 42) -> list[Bar]:
    """Generate a repeatable weekday series with overnight gaps and different regimes."""
    generator = random.Random(seed)
    day = date(2020, 1, 1)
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
