from datetime import date, datetime
from decimal import Decimal as D

import pytest

from quant_trading import (
    Bar,
    BuyAndHold,
    Settings,
    SmaCross,
    backtest,
    benchmark,
    load_history,
    read_csv,
    summarize,
    synthetic_bars,
)


def test_notebook_numbers_keep_decimal_accounting():
    prices = [Bar(date(2024, 1, day), 100, 100.1, 101, 99, 30000) for day in (2, 3, 4)]
    settings = Settings(initial_cash=10000, commission_bps=1.5, slippage_bps=2, allocation=0.8)
    assert settings == Settings(D("10000"), D("1.5"), D("2"), D("0.8"))
    assert prices[0].open == D(100) and prices[0].close == D("100.1")
    assert prices[0].volume == D(30000)
    run = backtest(prices, BuyAndHold(), settings)
    assert isinstance(run.days[-1].equity, D)
    assert run.fills[0].quantity == D("79.97200739")


def test_filename_strings_and_paths(tmp_path):
    path = tmp_path / "prices.csv"
    path.write_text("date,open,close\n2024-01-02,100,99\n2024-01-03,99,97\n")
    assert load_history(str(path)) == load_history(path)
    assert read_csv(str(path)) == read_csv(path)


def test_public_example_matches_benchmark_sessions():
    bars = synthetic_bars()
    settings = Settings(initial_cash=10_000, commission_bps=1.5, allocation=0.8)
    run = backtest(bars, SmaCross(20, 100), settings)
    hold = benchmark(bars, run)
    assert summarize(run).sessions == summarize(hold).sessions == 1400


@pytest.mark.parametrize("invalid", [None, True, float("inf"), float("nan"), D("-Infinity")])
def test_invalid_native_inputs_fail_at_the_boundary(invalid):
    with pytest.raises(ValueError):
        Bar(date(2024, 1, 1), invalid, 1)
    with pytest.raises(ValueError):
        Settings(initial_cash=invalid)


def test_reject_timestamp_for_daily_bar_and_nonboolean_share_mode():
    with pytest.raises(ValueError, match="calendar date"):
        Bar(datetime(2024, 1, 1, 12), 100, 102)
    with pytest.raises(ValueError, match="boolean"):
        Settings(whole_shares="False")
