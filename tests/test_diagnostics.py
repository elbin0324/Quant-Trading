import math
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from quant_trading.data import Bar, synthetic_bars
from quant_trading.diagnostics import calendar_returns, cost_sensitivity, rolling_comparison
from quant_trading.engine import Settings, backtest, simulate
from quant_trading.metrics import summarize
from quant_trading.research import benchmark, walk_forward
from quant_trading.strategies import BuyAndHold, SmaCross


def test_cost_replay_matches_independent_backtests_on_exact_dates():
    bars = synthetic_bars(700)
    settings = Settings(D(3000), D(4), D(3), D(".6"), True)
    start, end = bars[250].date, bars[666].date
    original = backtest(bars, SmaCross(), settings, start=start, end=end)
    hold = benchmark(bars, original)
    cases = cost_sensitivity(bars, original, hold)
    assert [c.label for c in cases] == ["No costs", "Configured", "Double costs"]
    for m, case in enumerate(cases):
        variant = replace(settings, commission_bps=D(4 * m), slippage_bps=D(3 * m))
        direct = backtest(bars, SmaCross(), variant, start=start, end=end)
        stats = summarize(direct)
        assert case.strategy_return == stats.total_return
        assert case.benchmark_return == summarize(benchmark(bars, direct)).total_return
        assert case.strategy_cost == stats.commissions + stats.slippage
        assert case.strategy_drawdown == stats.max_drawdown
        assert case.fills == len(direct.fills)


def test_costs_change_affordability_even_with_fixed_targets():
    bars = [Bar(date(2024, 1, i), D(100), D(100)) for i in [1, 2, 3]]
    run = backtest(bars, BuyAndHold(), Settings(D(100), D(0), D(0), whole_shares=True))
    base, extra = cost_sensitivity(bars, run, run)
    assert base.fills == 1 and extra.fills == 0
    assert extra.slippage_bps == 5


def test_costs_do_not_refit_the_grid():
    # This path selects a different SMA in the third fold if costs are removed.
    bars = synthetic_bars(500, seed=0)
    settings = Settings(commission_bps=D(40), slippage_bps=D(40))
    run, _ = walk_forward(bars, settings, train=70, test=20)
    free = replace(settings, commission_bps=D(0), slippage_bps=D(0))
    retuned, _ = walk_forward(bars, free, train=70, test=20)
    fixed = cost_sensitivity(bars, run, benchmark(bars, run))[0]
    assert [d.target_long for d in run.days] != [d.target_long for d in retuned.days]
    assert fixed.strategy_return != summarize(retuned).total_return
    expected = math.prod(
        float(sell.open / buy.open)
        for buy, sell in zip(run.fills[::2], run.fills[1::2], strict=False)
    )
    if run.days[-1].quantity:
        expected *= float(run.days[-1].close / run.fills[-1].open)
    assert fixed.strategy_return == pytest.approx(expected - 1, abs=1e-8)
    assert fixed.fills == len(run.fills)


def test_period_boundaries_keep_new_year_overnight_gap():
    bars = [
        Bar(day, D(price), D(price))
        for day, price in [
            (date(2021, 12, 30), 90),
            (date(2021, 12, 31), 100),
            (date(2022, 1, 3), 150),
            (date(2022, 1, 4), 120),
        ]
    ]
    run = backtest(bars, BuyAndHold(), Settings(D(1000), D(0), D(0)))
    y1, y2 = calendar_returns(run, run)
    assert y1.sessions == 1 and y1.strategy_return == 0
    assert y2.sessions == 2 and y2.strategy_return == pytest.approx(0.2)
    assert y2.benchmark_return == y2.strategy_return


def test_rolling_compares_cumulative_returns_and_tracks_first_day():
    bars = [
        Bar(date(2024, 1, i), D(100), D(p)) for i, p in enumerate((100, 80, 100, 120, 90), start=1)
    ]
    run = simulate(bars, [False] * 5, Settings(D(1000), D(0), D(0)), name="Cash", start=1, stop=5)
    hold = benchmark(bars, run)
    result = rolling_comparison(run, hold, sessions=2)
    assert result.windows == 3
    assert result.tied == 1 and result.outperforming == 1
    assert result.best_spread == pytest.approx(0.10) and result.best_end == bars[-1].date
    assert result.worst_spread == pytest.approx(-0.50) and result.worst_end == bars[3].date
    assert rolling_comparison(run, hold) is None
    assert rolling_comparison(run, hold, 4).windows == 1
    with pytest.raises(ValueError, match="positive"):
        rolling_comparison(run, hold, 0)


def test_rolling_tiny_fractional_rounding_is_tie():
    bars = [Bar(date(2023, 1, i), D(100), D(100)) for i in (1, 2)]
    run = backtest(bars, BuyAndHold(), Settings(D(1000), D(0), D("0.5")))
    cash = simulate(bars, [False] * 2, run.settings, name="Cash", start=1, stop=2)
    result = rolling_comparison(cash, run, 1)
    assert result.tied == 1 and result.outperforming == 0


def test_years_compound_to_portfolio_totals_and_invalid_dates_are_caught():
    bars = synthetic_bars(1200)
    run, _ = walk_forward(bars)
    hold = benchmark(bars, run)
    years = calendar_returns(run, hold)
    assert math.prod(1 + y.strategy_return for y in years) == pytest.approx(
        1 + summarize(run).total_return
    )
    assert math.prod(1 + y.benchmark_return for y in years) == pytest.approx(
        1 + summarize(hold).total_return
    )
    with pytest.raises(ValueError, match="matching"):
        calendar_returns(run, backtest(bars, BuyAndHold()))
    with pytest.raises(ValueError, match="original"):
        cost_sensitivity(synthetic_bars(1200, seed=15), run, hold)
