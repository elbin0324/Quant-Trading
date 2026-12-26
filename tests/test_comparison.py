import csv
import json
from dataclasses import replace
from decimal import Decimal as D

import pytest

from quant_trading.cli import main
from quant_trading.comparison import align, compare, controls
from quant_trading.data import History, synthetic_bars, write_csv
from quant_trading.engine import Settings


def test_alignment_only_trims_unshared_endpoints():
    bars = synthetic_bars(32)
    series = align({"early": History(bars[:28]), "late": History(bars[8:])})
    assert series["early"] == series["late"] == bars[8:28]
    with pytest.raises(ValueError, match="session mismatch"):
        align({"early": History(bars), "missing": History(bars[:18] + bars[19:])})
    with pytest.raises(ValueError, match="overlapping"):
        align({"early": History(bars[:15]), "late": History(bars[16:])})
    with pytest.raises(ValueError, match="history"):
        align({})


def test_shared_test_window_includes_short_final_fold():
    bars = synthetic_bars(850)
    settings = Settings(D(3210), D(2), D(5), D(".35"), True)
    trials, hold = controls(bars, settings)
    assert [t.key for t in trials] == ["sma", "breakout", "walk-forward"]
    assert hold.days[0].date == bars[704].date
    for trial in trials:
        assert trial.run.settings == hold.settings == settings
        assert [d.date for d in trial.run.days] == [d.date for d in hold.days]
        assert trial.run.days[-1].date == bars[-1].date
    assert len(trials[-1].folds) == 2


def test_compare_exports_exact_matches_and_escapes_names(tmp_path):
    early = tmp_path / "=early.csv"
    late = tmp_path / "later & shorter.csv"
    out = tmp_path / "study"
    left = synthetic_bars(810)
    left[0] = replace(left[0], close=D(250))  # outside the shared range
    right = synthetic_bars(820, seed=123)
    write_csv(early, left)
    write_csv(late, right[10:])
    assert main(["compare", str(early), str(late), "--out", str(out)]) == 0
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "later &amp; shorter.csv" in index
    assert 'class="warning"' not in index
    with (out / "comparison.csv").open(newline="") as stream:
        records = list(csv.DictReader(stream))
    assert len(records) == 8 and records[0]["source"] == "'=early.csv"
    assert {r["start"] for r in records} == {str(left[714].date)}
    assert {r["end"] for r in records} == {str(left[-1].date)}
    assert {r["sessions"] for r in records} == {"96"}
    for record in records:
        if not record["report"]:
            assert record["portfolio"] == "Buy and hold"
            continue
        page = out / record["report"]
        assert page.exists() and record["report"] in index
        detail = json.loads(page.with_name("summary.json").read_text())
        assert detail["bars"] == 800
        assert detail["performance"]["total_return"] == float(record["total_return"])
        assert detail["performance"]["max_drawdown"] == float(record["max_drawdown"])
        assert detail["benchmark"]["total_return"] == pytest.approx(
            float(record["total_return"]) - float(record["excess_return"])
        )


def test_invalid_inputs_leave_no_partial_comparison(tmp_path):
    source = tmp_path / "short.csv"
    out = tmp_path / "study"
    write_csv(source, synthetic_bars(704))
    with pytest.raises(ValueError, match="unique"):
        compare([source, source], Settings(), out)
    with pytest.raises(ValueError, match="705"):
        compare([source], Settings(), out)
    assert not out.exists()
    assert list(tmp_path.iterdir()) == [source]
