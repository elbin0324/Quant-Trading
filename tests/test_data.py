from datetime import date
from decimal import Decimal as D

import pytest

from quant_trading.data import Bar, read_csv, synthetic_bars, write_csv


def test_unadjusted_and_adjusted_prices_use_one_scale(tmp_path):
    path = tmp_path / "split.csv"
    path.write_text(
        "\ufeffDate,Open,High,Low,Close,Adj Close,Volume\n"
        "2021-01-08,96,104,92,100,50,345\n"
        "2021-01-11,49,51,49,51,51,400\n",
        encoding="utf-8",
    )
    original = read_csv(path)
    adjusted = read_csv(path, adjust=True)
    assert original[0].open == 96
    assert adjusted[0] == Bar(date(2021, 1, 8), D(48), D(50), D(52), D(46), D(345))
    assert adjusted[1] == original[1]


@pytest.mark.parametrize(
    ("csv", "error"),
    [
        ("", "missing CSV"),
        ("date,close\n2020-02-01,20", "missing CSV"),
        ("date,open,close", "empty price history"),
        ("Date,Open,Close,close", "duplicate"),
        ("date,open,close\n2023-01-02,50", "columns"),
        ("date,open,close\n2023-02-29,50,50", "line 2"),
        ("date,open,close\n2023-01-02,5,", "invalid number"),
        ("date,open,close\n2023-01-02,0,5", "positive"),
        ("date,open,close\n2023-01-02,-1,5", "positive"),
        ("date,open,close\n2023-01-02,20,NaN", "finite"),
        ("date,open,close\n2023-01-02,Infinity,2", "finite"),
        ("date,open,close,volume\n2023-01-02,20,2,-1", "volume"),
        ("date,open,close,high\n2023-01-02,20,2,10", "high"),
        ("date,open,close,low\n2023-01-02,20,2,10", "low"),
        ("date,open,close\n2023-01-02,10,10\n2023-01-02,11,11", "strictly"),
        ("date,open,close\n2023-02-02,10,10\n2023-01-02,11,11", "strictly"),
        ("ticker,date,open,close\nA,2023-01-02,10,10\nB,2023-01-03,11,11", "one instrument"),
    ],
)
def test_invalid_data_fails_loudly(tmp_path, csv, error):
    path = tmp_path / "bad.csv"
    path.write_text(csv)
    with pytest.raises(ValueError, match=error):
        read_csv(path)


def test_adjustment_requires_valid_column(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("date,open,close\n2023-01-02,1,1")
    with pytest.raises(ValueError, match="adjclose"):
        read_csv(path, adjust=True)
    path.write_text("date,open,close,adj_close\n2023-01-02,1,1,0")
    with pytest.raises(ValueError, match="adjusted close"):
        read_csv(path, adjust=True)


def test_synthetic_data_round_trip(tmp_path):
    path = tmp_path / "example.csv"
    bars = synthetic_bars(100)
    write_csv(path, bars)
    assert bars == read_csv(path) == synthetic_bars(100)


def test_price_audit_flags_splits_gaps_and_zero_volume_without_editing_rows(tmp_path):
    from quant_trading.data import load_history

    path = tmp_path / "events.csv"
    path.write_text(
        "date,open,close,adj_close,volume\n"
        "2024-01-05,99,100,50,10\n"
        "2024-01-08,50,49,49,11\n"
        "2024-01-17,49,49,49,0\n"
    )
    raw = load_history(path)
    adjusted = load_history(path, adjust=True)
    assert len(raw.bars) == len(adjusted.bars) == 3
    assert raw.bars[0].close == 100 and adjusted.bars[0].close == 50
    assert len(raw.warnings) == 4
    assert "--adjust" in raw.warnings[0]
    assert "-50.00%" in raw.warnings[1] and "2024-01-08" in raw.warnings[1]
    assert len(adjusted.warnings) == 2
    assert "9 days" in adjusted.warnings[0]
    assert "Zero volume" in adjusted.warnings[1]


@pytest.mark.parametrize(
    "data,reason",
    [
        ("symbol,ticker,date,open,close\nA,A,2024-01-01,1,2\nA,B,2024-01-02,2,3", "one instrument"),
        ("symbol,date,open,close\n ,2024-01-01,1,2", "identifier"),
        ("date,open,close\n20240101,1,2", "YYYY-MM-DD"),
    ],
)
def test_strict_identifiers_and_dates(tmp_path, data, reason):
    path = tmp_path / "bad.csv"
    path.write_text(data)
    with pytest.raises(ValueError, match=reason):
        read_csv(path)
