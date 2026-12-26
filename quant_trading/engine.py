"""One long or flat position. Signals at the close, fills at the next open."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Literal

from .data import Bar, Number, decimal_value, validate_order
from .strategies import Strategy

BPS = Decimal(10_000)
ZERO = Decimal(0)


@dataclass(frozen=True, slots=True, init=False)
class Settings:
    initial_cash: Decimal
    commission_bps: Decimal
    slippage_bps: Decimal
    allocation: Decimal
    whole_shares: bool

    def __init__(
        self,
        initial_cash: Number = 100_000,
        commission_bps: Number = 1,
        slippage_bps: Number = 2,
        allocation: Number = 1,
        whole_shares: bool = False,
    ) -> None:
        object.__setattr__(self, "initial_cash", decimal_value(initial_cash, "initial cash"))
        object.__setattr__(self, "commission_bps", decimal_value(commission_bps, "commission"))
        object.__setattr__(self, "slippage_bps", decimal_value(slippage_bps, "slippage"))
        object.__setattr__(self, "allocation", decimal_value(allocation, "allocation"))
        if not isinstance(whole_shares, bool):
            raise ValueError("whole_shares must be boolean")
        object.__setattr__(self, "whole_shares", whole_shares)
        if self.initial_cash <= 0:
            raise ValueError("initial cash must be positive")
        if not 0 < self.allocation <= 1:
            raise ValueError("allocation must be in (0, 1]")
        if any(not 0 <= cost < BPS for cost in (self.commission_bps, self.slippage_bps)):
            raise ValueError("each trading cost must be in [0, 10000) basis points")


DEFAULT_SETTINGS = Settings()


@dataclass(frozen=True, slots=True)
class Fill:
    signal_date: date
    date: date
    side: Literal["BUY", "SELL"]
    quantity: Decimal
    open: Decimal
    price: Decimal
    commission: Decimal
    slippage: Decimal
    cash_after: Decimal
    realized_pnl: Decimal | None


@dataclass(frozen=True, slots=True)
class Day:
    date: date
    open: Decimal
    close: Decimal
    target_long: bool
    quantity: Decimal
    cash: Decimal
    equity: Decimal
    daily_return: float
    drawdown: float


@dataclass(frozen=True, slots=True)
class Run:
    name: str
    settings: Settings
    days: tuple[Day, ...]
    fills: tuple[Fill, ...]


def signals(bars: Sequence[Bar], strategy: Strategy) -> list[bool | None]:
    """Expose only the current completed bar to the strategy."""
    validate_order(bars)
    return [strategy.on_close(bar) for bar in bars]


def simulate(
    bars: Sequence[Bar],
    targets: Sequence[bool | None],
    settings: Settings,
    *,
    name: str,
    start: int,
    stop: int,
) -> Run:
    """Replay close targets on [start, stop). Each target is delayed exactly one bar."""
    if len(targets) != len(bars) or not 1 <= start < stop <= len(bars):
        raise ValueError("invalid execution window or unaligned targets")
    fee_rate = settings.commission_bps / BPS
    slip_rate = settings.slippage_bps / BPS
    lot = Decimal(1) if settings.whole_shares else Decimal("0.00000001")
    cash = previous = peak = settings.initial_cash
    quantity = entry_cost = ZERO
    fills: list[Fill] = []
    days: list[Day] = []

    for i in range(start, stop):
        bar = bars[i]
        target = targets[i - 1]
        if bar.date <= bars[i - 1].date:
            raise ValueError("execution dates must increase strictly")
        if target is None:
            raise ValueError(f"insufficient signal history for {bar.date}")
        if target and not quantity:
            price = bar.open * (1 + slip_rate)
            budget = cash * settings.allocation
            quantity = (budget / (price * (1 + fee_rate))).quantize(lot, rounding=ROUND_DOWN)
            if quantity:
                notional = quantity * price
                fee = notional * fee_rate
                entry_cost = notional + fee
                if entry_cost > budget:
                    raise ValueError("order exceeds the available budget at decimal precision")
                cash -= entry_cost
                fills.append(
                    Fill(
                        bars[i - 1].date,
                        bar.date,
                        "BUY",
                        quantity,
                        bar.open,
                        price,
                        fee,
                        quantity * (price - bar.open),
                        cash,
                        None,
                    )
                )
        elif not target and quantity:
            price = bar.open * (1 - slip_rate)
            notional = quantity * price
            fee = notional * fee_rate
            proceeds = notional - fee
            cash += proceeds
            fills.append(
                Fill(
                    bars[i - 1].date,
                    bar.date,
                    "SELL",
                    quantity,
                    bar.open,
                    price,
                    fee,
                    quantity * (bar.open - price),
                    cash,
                    proceeds - entry_cost,
                )
            )
            quantity = entry_cost = ZERO

        equity = cash + quantity * bar.close
        peak = max(peak, equity)
        days.append(
            Day(
                bar.date,
                bar.open,
                bar.close,
                target,
                quantity,
                cash,
                equity,
                float(equity / previous - 1),
                float(equity / peak - 1),
            )
        )
        previous = equity
    return Run(name, settings, tuple(days), tuple(fills))


def backtest(
    bars: Sequence[Bar],
    strategy: Strategy,
    settings: Settings = DEFAULT_SETTINGS,
    *,
    start: date | None = None,
    end: date | None = None,
) -> Run:
    """Trade from the first open with a signal, or from a later requested date."""
    targets = signals(bars, strategy)
    first = next((i for i, bar in enumerate(bars) if start is None or bar.date >= start), len(bars))
    last = next((i for i, bar in enumerate(bars) if end is not None and bar.date > end), len(bars))
    if start is None:
        first = strategy.warmup
    if first < strategy.warmup or first >= last:
        raise ValueError(
            f"{strategy.name} needs {strategy.warmup} earlier bars and a session to trade"
        )
    return simulate(bars, targets, settings, name=strategy.name, start=first, stop=last)
