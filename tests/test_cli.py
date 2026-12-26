import csv
import json
import math
import re
import subprocess
import sys
from decimal import Decimal as D

import pytest

from quant_trading.cli import main
from quant_trading.data import synthetic_bars, write_csv
from quant_trading.engine import backtest
from quant_trading.report import write_report
from quant_trading.research import benchmark
from quant_trading.strategies import SmaCross


def records(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def summary(folder):
    return json.loads((folder / "summary.json").read_text())


def test_module_demo_exports_reproducible_auditable_bundle(tmp_path):
    out = tmp_path / "demo"
    result = subprocess.run(
        [sys.executable, "-m", "quant_trading", "demo", "--out", str(out)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Synthetic" in result.stdout and "Buy and hold" in result.stdout
    assert {p.name for p in out.iterdir()} == {
        "summary.json",
        "equity.csv",
        "fills.csv",
        "folds.csv",
        "report.html",
        "prices.csv",
    }
    data = summary(out)
    assert data["synthetic"]
    equity = records(out / "equity.csv")
    fills = records(out / "fills.csv")
    assert len(equity) == data["performance"]["sessions"] == 796
    assert len(records(out / "folds.csv")) == len(data["folds"]) == 7
    assert all(f["signal_date"] < f["date"] for f in fills)
    for key, summary_key, prefix in (
        ("strategy", "performance", ""),
        ("benchmark", "benchmark", "benchmark_"),
    ):
        stats = data[summary_key]
        assert float(equity[-1][prefix + "equity"]) == stats["ending_equity"]
        r = "daily_return" if key == "strategy" else "benchmark_return"
        assert math.prod(1 + float(day[r]) for day in equity) == pytest.approx(
            1 + stats["total_return"]
        )
        assert min(float(day[prefix + "drawdown"]) for day in equity) == stats["max_drawdown"]
        these = [f for f in fills if f["portfolio"] == key]
        assert sum(float(f["commission"]) for f in these) == pytest.approx(stats["commissions"])
        assert sum(float(f["slippage"]) for f in these) == pytest.approx(stats["slippage"])
    for day in equity:
        assert D(day["cash"]) + D(day["close"]) * D(day["quantity"]) == D(day["equity"])
    replay = tmp_path / "replay"
    assert main(["walk-forward", str(out / "prices.csv"), "--out", str(replay)]) == 0
    assert summary(replay)["input_sha256"] == data["input_sha256"]
    for name in ("equity.csv", "fills.csv", "folds.csv"):
        assert (out / name).read_bytes() == (replay / name).read_bytes()


@pytest.mark.parametrize(
    ("opts", "name"),
    [
        (["--fast", "3", "--slow", "12"], "SMA 3 / 12"),
        (["--strategy", "breakout", "--entry", "10", "--exit", "3"], "Breakout 10 / 3"),
    ],
)
def test_backtest_keeps_prior_results(tmp_path, monkeypatch, opts, name):
    monkeypatch.chdir(tmp_path)
    write_csv(tmp_path / "prices.csv", synthetic_bars(130))
    args = [
        "backtest",
        "prices.csv",
        "--whole-shares",
        "--cash",
        "1200",
        "--allocation",
        ".5",
        *opts,
    ]
    assert main(args) == 0
    assert main(args) == 0
    out = tmp_path / "runs" / "backtest"
    s = summary(out)
    assert s == summary(out.with_name("backtest-2"))
    assert s["strategy"] == name and s["settings"]["allocation"] == 0.5
    assert not (out / "folds.csv").exists()
    assert main([*args, "--out", str(out)]) == 2
    assert summary(out) == s


def test_report_serializes_untrusted_names_as_text(tmp_path):
    bars = synthetic_bars(140)
    run = backtest(bars, SmaCross())
    source = "</script><script>UNTRUSTED</script>"
    out = tmp_path / "out"
    write_report(out, bars, run, benchmark(bars, run), source=source, mode="test", parameters={})
    html = (out / "report.html").read_text(encoding="utf-8")
    assert source not in html
    embedded = re.search(r'<script type="application/json" id="data">(.*?)</script>', html).group(1)
    assert json.loads(embedded)["source"] == source


@pytest.mark.parametrize(
    "args",
    [
        ["--fast", "0"],
        ["--commission-bps", "NaN"],
        ["--slippage-bps", "-1"],
        ["--strategy", "breakout", "--slow", "2"],
        ["--entry", "2"],
        ["--adjust"],
    ],
)
def test_invalid_cli_exits_before_creating_output(tmp_path, capsys, args):
    path = tmp_path / "prices.csv"
    write_csv(path, synthetic_bars(200))
    out = tmp_path / "bad"
    assert main(["backtest", str(path), "--out", str(out), *args]) == 2
    assert not out.exists()
    assert "quant-trading" in capsys.readouterr().err


@pytest.mark.parametrize("args", [["--grid", "abc"], ["--cash", "abc"]])
def test_bad_cli_syntax(args):
    with pytest.raises(SystemExit) as error:
        main(["demo", *args])
    assert error.value.code == 2


def test_check_is_read_only_and_backtest_warnings_are_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "prices.csv"
    source.write_text(
        "Date,Open,Close,Adj Close\n2024-02-01,50,50,25\n2024-02-02,25,26,26\n2024-02-05,26,29,29\n"
    )
    assert main(["check", "prices.csv"]) == 0
    report = capsys.readouterr()
    assert "3 bars" in report.out and "2 warnings" in report.out
    assert "--adjust" in report.err
    assert main(["check", "prices.csv", "--adjust"]) == 0
    assert "0 warnings" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == [source]
    assert (
        main(
            [
                "backtest",
                "prices.csv",
                "--fast",
                "1",
                "--slow",
                "2",
                "--cash",
                "1",
                "--whole-shares",
            ]
        )
        == 0
    )
    out = tmp_path / "runs" / "backtest"
    notes = summary(out)["warnings"]
    assert len(notes) == 3
    assert "insufficient" in notes[-1]
    assert all(warning in (out / "report.html").read_text(encoding="utf-8") for warning in notes)


def test_check_returns_error_on_empty_file(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("Date,Open,Close\n")
    assert main(["check", str(path)]) == 2
