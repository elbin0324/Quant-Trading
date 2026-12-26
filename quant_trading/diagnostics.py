"""Paired comparisons on the realized test window, with no parameter reselection."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from itertools import groupby
from operator import attrgetter

from .data import Bar
from .engine import BPS, ZERO, Run, Settings, simulate
from .metrics import SESSIONS


@dataclass(frozen=True, slots=True)
class CostCase:
    label: str
    commission_bps: Decimal
    slippage_bps: Decimal
    strategy_return: float
    benchmark_return: float
    strategy_cost: Decimal
    strategy_drawdown: float
    fills: int


@dataclass(frozen=True, slots=True)
class Period:
    start: date
    end: date
    sessions: int
    strategy_return: float
    benchmark_return: float


@dataclass(frozen=True, slots=True)
class Rolling:
    sessions: int
    windows: int
    outperforming: int
    tied: int
    worst_spread: float
    worst_end: date
    best_spread: float
    best_end: date


def _aligned(run: Run, hold: Run) -> None:
    if (
        run.settings != hold.settings
        or len(run.days) != len(hold.days)
        or any(
            (a.date, a.open, a.close) != (b.date, b.open, b.close)
            for a, b in zip(run.days, hold.days, strict=True)
        )
    ):
        raise ValueError("strategy and benchmark need matching dates, prices and settings")


def _replay(window: Sequence[Bar], run: Run, settings: Settings) -> Run:
    # Day.target_long is yesterday's close signal, recorded against today's open.
    targets: list[bool | None] = [day.target_long for day in run.days]
    targets.append(None)
    return simulate(window, targets, settings, name=run.name, start=1, stop=len(window))


def cost_sensitivity(bars: Sequence[Bar], run: Run, hold: Run) -> list[CostCase]:
    """Re-size and reprice a fixed signal history, including the matched benchmark."""
    _aligned(run, hold)
    start = bisect_left(bars, run.days[0].date, key=attrgetter("date"))
    window = bars[start - 1 : start + len(run.days)]
    if (
        start == 0
        or len(window) != len(run.days) + 1
        or any(
            b.date != day.date or b.close != day.close or b.open != day.open
            for b, day in zip(window[1:], run.days, strict=True)
        )
    ):
        raise ValueError("prices do not match the original test window")
    settings = run.settings
    fee, slip = settings.commission_bps, settings.slippage_bps
    scenarios = [("Configured", fee, slip)]
    if max(fee, slip) > 0:
        scenarios.insert(0, ("No costs", ZERO, ZERO))
        if 2 * max(fee, slip) < BPS:
            scenarios.append(("Double costs", 2 * fee, 2 * slip))
    else:
        scenarios.append(("5 bp slippage", ZERO, Decimal(5)))
    results = []
    for label, commission, slippage in scenarios:
        variant = replace(settings, commission_bps=commission, slippage_bps=slippage)
        actual, ref = (
            (run, hold)
            if variant == settings
            else (_replay(window, run, variant), _replay(window, hold, variant))
        )
        results.append(
            CostCase(
                label,
                commission,
                slippage,
                float(actual.days[-1].equity / settings.initial_cash - 1),
                float(ref.days[-1].equity / settings.initial_cash - 1),
                sum((fill.commission + fill.slippage for fill in actual.fills), ZERO),
                min(day.drawdown for day in actual.days),
                len(actual.fills),
            )
        )
    return results


def calendar_returns(run: Run, hold: Run) -> list[Period]:
    """Net calendar returns, including any partial years and overnight changes."""
    _aligned(run, hold)
    prev = ref_prev = run.settings.initial_cash
    periods = []
    pairs = zip(run.days, hold.days, strict=True)
    for _, group in groupby(pairs, key=lambda pair: pair[0].date.year):
        rows = list(group)
        end, ref_end = rows[-1]
        periods.append(
            Period(
                rows[0][0].date,
                end.date,
                len(rows),
                float(end.equity / prev - 1),
                float(ref_end.equity / ref_prev - 1),
            )
        )
        prev, ref_prev = end.equity, ref_end.equity
    return periods


def rolling_comparison(run: Run, hold: Run, sessions: int = SESSIONS) -> Rolling | None:
    """Compare rolling returns. Absolute differences below one basis point count as ties."""
    _aligned(run, hold)
    if sessions < 1:
        raise ValueError("rolling length must be positive")
    if len(run.days) < sessions:
        return None
    spreads = []
    cash = run.settings.initial_cash
    for last in range(sessions - 1, len(run.days)):
        prev = last - sessions
        base = run.days[prev].equity if prev >= 0 else cash
        ref = hold.days[prev].equity if prev >= 0 else cash
        spreads.append(
            (run.days[last].equity / base - hold.days[last].equity / ref, run.days[last].date)
        )
    worst, worst_end = min(spreads, key=lambda pair: pair[0])
    best, best_end = max(spreads, key=lambda pair: pair[0])
    return Rolling(
        sessions,
        len(spreads),
        sum(v >= 1 / BPS for v, _ in spreads),
        sum(abs(v) < 1 / BPS for v, _ in spreads),
        float(worst),
        worst_end,
        float(best),
        best_end,
    )


def execution_warnings(run: Run, hold: Run) -> list[str]:
    messages = []
    for label, portfolio in (("Strategy", run), ("Benchmark", hold)):
        missed = sum(day.target_long and day.quantity == 0 for day in portfolio.days)
        if missed:
            unit = "session" if missed == 1 else "sessions"
            messages.append(f"{label} had insufficient allocated cash to buy on {missed} {unit}.")
    return messages
