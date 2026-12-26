from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from quant_trading.data import Bar, synthetic_bars
from quant_trading.engine import Settings, backtest
from quant_trading.metrics import summarize
from quant_trading.research import benchmark, walk_forward
from quant_trading.strategies import BuyAndHold, SmaCross

FREE = Settings(D(1000), D(0), D(0))


def sample(values):
    return [Bar(date(2020, 1, 1) + timedelta(days=i), D(100), D(v)) for i, v in enumerate(values)]


def test_drawdown_duration_includes_first_loss_and_new_high_resets():
    run = backtest(sample([100, 80, 90, 120, 90, 100, 110]), BuyAndHold(), FREE)
    stats = summarize(run)
    assert stats.total_return == pytest.approx(0.1)
    assert stats.max_drawdown == pytest.approx(-0.25)
    assert stats.longest_drawdown_sessions == 3
    assert stats.exposure == 1
    assert stats.win_rate is None and stats.annualized_return is None
    assert stats.unrealized_pnl == 100 and stats.realized_pnl == 0


def test_undefined_sharpe_is_none():
    stats = summarize(backtest(sample([100] * 254), BuyAndHold(), FREE))
    assert stats.annualized_return == 0
    assert stats.sharpe is None
    assert stats.annualized_volatility == 0
    assert stats.max_drawdown == 0


def test_matched_benchmark_dates_and_costs():
    bars = synthetic_bars(300)
    run = backtest(bars, SmaCross(), start=bars[125].date, end=bars[275].date)
    hold = benchmark(bars, run)
    assert [d.date for d in hold.days] == [d.date for d in run.days]
    assert hold.settings == run.settings
    assert hold.fills[0].open == bars[125].open
    assert hold.fills[0].commission > 0


def test_folds_roll_on_equal_history_and_cover_final_partial_period():
    bars = synthetic_bars(440)
    run, folds = walk_forward(bars, train=100, test=60)
    assert len(folds) == 3
    assert len(run.days) == 140
    assert folds[0].train_start == bars[200].date
    assert folds[1].train_start == bars[260].date
    assert folds[-1].test_end == bars[-1].date
    for f in folds:
        assert f.train_end < f.test_start <= f.test_end
    assert [day.date for day in run.days] == [b.date for b in bars[300:]]


def test_oos_changes_cannot_change_selection_at_cut():
    bars = synthetic_bars(600)
    cut = 300
    altered = bars[:cut] + [Bar(b.date, b.open * 3, b.close * 5) for b in bars[cut:]]
    original, folds = walk_forward(bars, train=100, test=100)
    changed, shocked = walk_forward(altered, train=100, test=100)
    assert folds[0] == shocked[0]
    assert original.days[0].target_long == changed.days[0].target_long
    assert folds[1].training_sharpes != shocked[1].training_sharpes


def test_single_candidate_does_not_restart_account_at_each_refit():
    bars = synthetic_bars(400)
    run, folds = walk_forward(bars, train=100, test=13, candidates=[(5, 20)])
    direct = backtest(bars, SmaCross(5, 20), start=bars[120].date)
    assert len(folds) > 10
    assert run.days == direct.days
    assert run.fills == direct.fills


def test_degenerate_training_falls_back_to_cash():
    bars = sample([100] * 30)
    run, folds = walk_forward(bars, train=10, test=5, candidates=[(2, 4)])
    assert not run.fills
    assert all(f.selected == "Cash" for f in folds)


@pytest.mark.parametrize(
    "opts", [{"train": 1}, {"test": 0}, {"candidates": []}, {"candidates": [(1, 2)] * 2}, {}]
)
def test_rejects_invalid_research_windows(opts):
    with pytest.raises(ValueError):
        walk_forward(synthetic_bars(50), **opts)
