"""Risk and performance on the net daily equity curve."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from math import sqrt
from statistics import mean, stdev

from .engine import ZERO, Run

SESSIONS = 252


@dataclass(frozen=True, slots=True)
class Summary:
    start: date
    end: date
    sessions: int
    ending_equity: Decimal
    total_return: float
    annualized_return: float | None
    annualized_volatility: float | None
    sharpe: float | None
    max_drawdown: float
    longest_drawdown_sessions: int
    exposure: float
    closed_trades: int
    win_rate: float | None
    open_quantity: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    commissions: Decimal
    slippage: Decimal


def summarize(run: Run) -> Summary:
    days = run.days
    returns = [d.daily_return for d in days]
    n = len(days)
    ratio = days[-1].equity / run.settings.initial_cash
    volatility = stdev(returns) * sqrt(SESSIONS) if n > 1 else None
    underwater = duration = 0
    for day in days:
        underwater = underwater + 1 if day.drawdown < 0 else 0
        duration = max(duration, underwater)
    trades = [fill.realized_pnl for fill in run.fills if fill.realized_pnl is not None]
    realized = sum(trades, ZERO)
    # Derive the open trade directly. Subtracting the sum of all closed trades
    # from equity can leave spurious residuals after decimal rounding.
    unrealized = ZERO
    if days[-1].quantity:
        entry = run.fills[-1]
        unrealized = entry.quantity * (days[-1].close - entry.price) - entry.commission
    return Summary(
        start=days[0].date,
        end=days[-1].date,
        sessions=n,
        ending_equity=days[-1].equity,
        total_return=float(ratio - 1),
        annualized_return=float(ratio) ** (SESSIONS / n) - 1 if n >= SESSIONS else None,
        annualized_volatility=volatility,
        sharpe=mean(returns) * SESSIONS / volatility if volatility else None,
        max_drawdown=min(d.drawdown for d in days),
        longest_drawdown_sessions=duration,
        exposure=sum(day.quantity > 0 for day in days) / n,
        closed_trades=len(trades),
        win_rate=sum(pnl > 0 for pnl in trades) / len(trades) if trades else None,
        open_quantity=days[-1].quantity,
        realized_pnl=realized,
        unrealized_pnl=unrealized,
        commissions=sum((fill.commission for fill in run.fills), ZERO),
        slippage=sum((fill.slippage for fill in run.fills), ZERO),
    )
