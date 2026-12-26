from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from quant_trading.data import Bar, synthetic_bars
from quant_trading.engine import Settings, backtest, signals, simulate
from quant_trading.strategies import Breakout, BuyAndHold, SmaCross


def prices(*pairs: tuple[int, int]) -> list[Bar]:
    return [Bar(date(2024, 1, 1) + timedelta(days=i), D(o), D(c)) for i, (o, c) in enumerate(pairs)]


FREE = Settings(D(1000), D(0), D(0), whole_shares=True)


def test_signal_cannot_capture_overnight_gap_or_trade_last_close():
    bars = prices((10, 10), (10, 20), (50, 40), (42, 30), (20, 60))
    run = backtest(bars, SmaCross(1, 2), FREE)
    assert [day.equity for day in run.days] == [800, 600, 400]
    assert [(f.signal_date, f.date, f.price) for f in run.fills] == [
        (bars[1].date, bars[2].date, 50),
        (bars[3].date, bars[4].date, 20),
    ]
    assert run.fills[-1].realized_pnl == -600
    assert run.days[0].drawdown == pytest.approx(-0.2)


def test_both_sides_adverse_costs_reconcile_to_cash():
    bars = prices((50, 50), (100, 110), (120, 80))
    settings = Settings(D(1000), D(100), D(200), whole_shares=True)
    run = simulate(bars, [True, False, True], settings, name="fixture", start=1, stop=3)
    buy, sell = run.fills
    assert (buy.quantity, buy.price, buy.commission, buy.slippage) == (9, 102, D("9.18"), 18)
    assert buy.cash_after == D("72.82")
    assert sell.price == D("117.6")
    assert sell.commission == D("10.584")
    assert sell.slippage == D("21.6")
    assert sell.realized_pnl == D("120.636")
    assert run.days[-1].equity == run.days[-1].cash == D("1120.636")
    assert run.days[-1].quantity == 0


def test_mark_open_position_without_synthetic_exit():
    run = backtest(prices((1, 1), (10, 20), (21, 30)), BuyAndHold(), FREE)
    assert len(run.fills) == 1
    assert run.days[-1].quantity == 100
    assert run.days[-1].equity == 3000
    assert run.fills[-1].realized_pnl is None


def test_integer_rounding_and_fractional_allocation():
    bars = prices((1, 1), (2000, 2200))
    assert not backtest(bars, BuyAndHold(), FREE).fills
    run = backtest(bars, BuyAndHold(), Settings(D(1000), D(0), D(0), D("0.4")))
    assert run.days[-1].quantity == D("0.2")
    assert run.days[-1].cash == 600
    assert run.days[-1].equity == 1040


def test_breakout_strict_prior_closes_and_state():
    bars = prices(*[(x, x) for x in [9, 10, 10, 12, 12, 11, 11, 10, 11, 13]])
    assert signals(bars, Breakout(3, 2)) == [
        None,
        None,
        None,
        True,
        True,
        False,
        False,
        False,
        False,
        True,
    ]


@pytest.mark.parametrize("strategy", [SmaCross, Breakout, BuyAndHold])
def test_suffix_does_not_change_history(strategy):
    bars = synthetic_bars(500)
    prefix = backtest(bars[:300], strategy())
    full = backtest(bars, strategy())
    assert prefix.days == full.days[: len(prefix.days)]
    assert prefix.fills == full.fills[: len(prefix.fills)]


def test_warmup_and_inclusive_date_limits():
    bars = synthetic_bars(12)
    with pytest.raises(ValueError, match="earlier"):
        backtest(bars, SmaCross(2, 4), start=bars[3].date)
    run = backtest(bars, SmaCross(2, 4), start=bars[6].date, end=bars[9].date)
    assert [day.date for day in run.days] == [b.date for b in bars[6:10]]
