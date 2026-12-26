"""Write a reviewable research bundle with no runtime service or CDN."""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, fields
from datetime import date
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from .data import Bar, write_csv
from .diagnostics import calendar_returns, cost_sensitivity, rolling_comparison
from .engine import Day, Fill, Run
from .metrics import summarize
from .resampling import paired_spread
from .research import Fold


def _json_value(value: object) -> str | float:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"cannot serialize {type(value).__name__}")


def _fingerprint(bars: Sequence[Bar]) -> str:
    digest = hashlib.sha256()
    for b in bars:
        digest.update(f"{b.date},{b.open},{b.close}\n".encode("ascii"))
    return digest.hexdigest()


def _write_equity(path: Path, run: Run, hold: Run) -> None:
    header = [field.name for field in fields(Day)]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([*header, "benchmark_equity", "benchmark_return", "benchmark_drawdown"])
        for day, ref in zip(run.days, hold.days, strict=True):
            writer.writerow(
                [*(getattr(day, key) for key in header), ref.equity, ref.daily_return, ref.drawdown]
            )


def _write_fills(path: Path, run: Run, hold: Run) -> None:
    header = [field.name for field in fields(Fill)]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["portfolio", *header])
        for label, result in (("strategy", run), ("benchmark", hold)):
            for fill in result.fills:
                writer.writerow([label, *(getattr(fill, key) for key in header)])


def _write_folds(path: Path, folds: Sequence[Fold]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            [
                "train_start",
                "train_end",
                "test_start",
                "test_end",
                "selected",
                *(f"Sharpe {name}" for name in folds[0].training_sharpes),
            ]
        )
        for fold in folds:
            writer.writerow(
                [
                    fold.train_start,
                    fold.train_end,
                    fold.test_start,
                    fold.test_end,
                    fold.selected,
                    *fold.training_sharpes.values(),
                ]
            )


@contextmanager
def new_directory(out: Path) -> Iterator[Path]:
    """Keep partial outputs hidden and never replace a previous run."""
    if out.exists():
        raise FileExistsError(f"{out} already exists, choose a new --out directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".quant-", dir=out.parent) as folder:
        stage = Path(folder)
        yield stage
        stage.rename(out)


def write_report(
    out: Path,
    bars: Sequence[Bar],
    run: Run,
    hold: Run,
    *,
    source: str,
    mode: str,
    parameters: dict[str, object],
    folds: Sequence[Fold] = (),
    demo: bool = False,
    warnings: Sequence[str] = (),
) -> None:
    """Stage together, then publish into a new directory. Never overwrite prior results."""
    rolling = rolling_comparison(run, hold)
    returns = [day.daily_return for day in run.days]
    reference = [day.daily_return for day in hold.days]
    intervals = []
    for block in (5, 20, 60):
        interval = paired_spread(returns, reference, block=block)
        if interval is not None:
            intervals.append(asdict(interval))
    summary = {
        "schema_version": 1,
        "source": source,
        "synthetic": demo,
        "price_basis": mode,
        "bars": len(bars),
        "warnings": list(warnings),
        "input_sha256": _fingerprint(bars),
        "strategy": run.name,
        "parameters": parameters,
        "settings": asdict(run.settings),
        "performance": asdict(summarize(run)),
        "benchmark": asdict(summarize(hold)),
        "folds": [asdict(f) for f in folds],
        "cost_sensitivity": [asdict(case) for case in cost_sensitivity(bars, run, hold)],
        "calendar_returns": [asdict(period) for period in calendar_returns(run, hold)],
        "rolling_comparison": asdict(rolling) if rolling else None,
        "paired_bootstrap": intervals,
    }
    payload = {
        **summary,
        "series": [
            [d.date, d.equity, ref.equity, d.drawdown, ref.drawdown, d.quantity, d.close]
            for d, ref in zip(run.days, hold.days, strict=True)
        ],
        "fills": [asdict(fill) for fill in run.fills],
    }
    encoded = json.dumps(payload, default=_json_value, allow_nan=False, separators=(",", ":"))
    # Delimiters from a path or custom strategy name must not close the JSON script tag.
    encoded = encoded.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = files("quant_trading").joinpath("report.html").read_text(encoding="utf-8")
    html = template.replace("<!--PAYLOAD-->", encoded)
    with new_directory(out) as stage:
        (stage / "summary.json").write_text(
            json.dumps(summary, default=_json_value, allow_nan=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (stage / "report.html").write_text(html, encoding="utf-8")
        _write_equity(stage / "equity.csv", run, hold)
        _write_fills(stage / "fills.csv", run, hold)
        if folds:
            _write_folds(stage / "folds.csv", folds)
        if demo:
            write_csv(stage / "prices.csv", bars)
