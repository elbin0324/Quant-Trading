from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from hypothesis import given
from hypothesis import strategies as st

from quant_trading.data import Bar
from quant_trading.engine import Settings, signals, simulate
from quant_trading.metrics import summarize
from quant_trading.strategies import Breakout, SmaCross

PRICE = st.decimals(min_value="0.01", max_value="10000.00", places=2)


@given(
    rows=st.lists(st.tuples(PRICE, PRICE, st.booleans()), min_size=2, max_size=65),
    commission=st.integers(0, 50),
    slippage=st.integers(0, 100),
    whole=st.booleans(),
    allocation=st.integers(1, 100),
)
def test_cash_position_and_cost_conservation(rows, commission, slippage, whole, allocation):
    bars = [Bar(date(2022, 1, 1) + timedelta(days=i), o, c) for i, (o, c, _) in enumerate(rows)]
    targets = [s for _, _, s in rows]
    settings = Settings(D(10000), D(commission), D(slippage), D(allocation) / 100, whole)
    run = simulate(bars, targets, settings, name="arbitrary", start=1, stop=len(bars))
    cash = settings.initial_cash
    position = D(0)
    fills = {f.date: f for f in run.fills}
    assert len(fills) == len(run.fills)
    for i, day in enumerate(run.days, 1):
        if f := fills.get(day.date):
            assert f.signal_date == bars[i - 1].date
            direction = 1 if f.side == "BUY" else -1
            assert direction * (f.price - f.open) >= 0
            assert f.slippage >= 0 and f.commission >= 0
            cash -= direction * f.quantity * f.open + f.slippage + f.commission
            position += direction * f.quantity
        assert day.quantity == position >= 0
        assert day.cash >= 0
        assert abs(day.cash - cash) <= max(D("1e-9"), abs(day.equity) * D("1e-22"))
        assert day.equity == day.cash + day.close * day.quantity
        assert -1 < day.drawdown <= 0
        assert day.target_long == targets[i - 1]
    summary = summarize(run)
    assert summary.realized_pnl + summary.unrealized_pnl == pytest.approx(
        summary.ending_equity - settings.initial_cash, abs=D("1e-9"), rel=D("1e-22")
    )


@given(st.lists(PRICE, min_size=12, max_size=150))
def test_rolling_sma_matches_direct_computation(values):
    bars = [Bar(date(2020, 1, 1) + timedelta(days=i), p, p) for i, p in enumerate(values)]
    expected = [None] * 10 + [
        sum(values[i - 3 : i]) * 11 > sum(values[i - 11 : i]) * 3
        for i in range(11, len(values) + 1)
    ]
    assert signals(bars, SmaCross(3, 11)) == expected


@pytest.mark.parametrize(
    "bad",
    [
        {"initial_cash": D(0)},
        {"initial_cash": D("Infinity")},
        {"allocation": D("1.01")},
        {"commission_bps": D(10000)},
        {"slippage_bps": D(-1)},
        {"commission_bps": D("NaN")},
    ],
)
def test_invalid_settings(bad):
    with pytest.raises(ValueError):
        Settings(**bad)


@pytest.mark.parametrize("factory", [lambda: SmaCross(10, 10), lambda: Breakout(0, 2)])
def test_invalid_strategy(factory):
    with pytest.raises(ValueError):
        factory()
