"""Apply prespecified controls to identical dates for one or more instruments."""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from importlib.resources import files
from itertools import zip_longest
from pathlib import Path

from .data import Bar, History, load_history
from .diagnostics import execution_warnings
from .engine import Run, Settings, backtest
from .metrics import summarize
from .report import new_directory, write_report
from .research import DEFAULT_GRID, DEFAULT_TEST, DEFAULT_TRAIN, Fold, benchmark, walk_forward
from .strategies import Breakout, SmaCross


@dataclass(frozen=True, slots=True)
class Trial:
    key: str
    run: Run
    parameters: dict[str, object]
    folds: Sequence[Fold] = ()


def align(histories: Mapping[str, History]) -> dict[str, list[Bar]]:
    """Trim only the ends. An inner join would silently remove missing sessions."""
    if not histories or any(not h.bars for h in histories.values()):
        raise ValueError("each input must contain a price history")
    first = max(h.bars[0].date for h in histories.values())
    last = min(h.bars[-1].date for h in histories.values())
    if first > last:
        raise ValueError("inputs have no overlapping dates")
    aligned = {
        name: [b for b in h.bars if first <= b.date <= last] for name, h in histories.items()
    }
    reference = next(iter(aligned))
    for name, bars in aligned.items():
        for a, b in zip_longest(aligned[reference], bars):
            if a is None or b is None or a.date != b.date:
                left = a.date.isoformat() if a else "end"
                right = b.date.isoformat() if b else "end"
                raise ValueError(
                    f"session mismatch between {reference} ({left}) and {name} ({right})"
                )
    return aligned


def controls(bars: Sequence[Bar], settings: Settings) -> tuple[list[Trial], Run]:
    """Fix the evaluation window to the first out-of-sample open for all rules."""
    rolling, folds = walk_forward(bars, settings)
    first = rolling.days[0].date
    sma, breakout = SmaCross(), Breakout()
    trials = [
        Trial(
            "sma",
            backtest(bars, sma, settings, start=first),
            {"fast": sma.fast, "slow": sma.warmup},
        ),
        Trial(
            "breakout",
            backtest(bars, breakout, settings, start=first),
            {"entry": breakout.entry, "exit": breakout.exit},
        ),
        Trial(
            "walk-forward",
            rolling,
            {"train": DEFAULT_TRAIN, "test": DEFAULT_TEST, "grid": DEFAULT_GRID},
            folds,
        ),
    ]
    return trials, benchmark(bars, rolling)


def _csv_label(name: str) -> str:
    return "'" + name if name.lstrip().startswith(("=", "+", "-", "@")) else name


def compare(
    paths: Sequence[Path], settings: Settings, out: Path, *, adjust: bool = False
) -> list[str]:
    """Publish a comparison index and one detailed report per strategy and input."""
    histories = {}
    for path in paths:
        if path.name in histories:
            raise ValueError("comparison input filenames must be unique")
        histories[path.name] = load_history(path, adjust=adjust)
    aligned = align(histories)
    template = files("quant_trading").joinpath("comparison.html").read_text(encoding="utf-8")
    sections = []
    notices: list[str] = []
    mode = "Adjusted" if adjust else "As supplied"
    with (
        new_directory(out) as stage,
        (stage / "comparison.csv").open("w", encoding="utf-8", newline="") as stream,
    ):
        writer = csv.writer(stream)
        writer.writerow(
            [
                "source",
                "portfolio",
                "start",
                "end",
                "sessions",
                "total_return",
                "excess_return",
                "max_drawdown",
                "sharpe",
                "exposure",
                "costs",
                "fills",
                "report",
            ]
        )
        for i, (name, bars) in enumerate(aligned.items(), 1):
            trials, hold = controls(bars, settings)
            baseline = summarize(hold)
            input_notes = History(bars, histories[name].unused_adjustment).warnings
            notes = list(input_notes)
            rows = []
            for trial in trials + [Trial("hold", hold, {})]:
                run = trial.run
                stats = summarize(run)
                link = ""
                label = escape(run.name)
                if run is not hold:
                    folder = Path(f"asset-{i:02d}") / trial.key
                    extra = execution_warnings(run, hold)
                    notes.extend(f"{run.name} · {warning}" for warning in extra)
                    write_report(
                        stage / folder,
                        bars,
                        run,
                        hold,
                        source=name,
                        mode=mode,
                        parameters=trial.parameters,
                        folds=trial.folds,
                        warnings=(*input_notes, *extra),
                    )
                    link = (folder / "report.html").as_posix()
                    label = f'<a href="{link}">{label}</a>'
                excess = stats.total_return - baseline.total_return
                costs = stats.commissions + stats.slippage
                writer.writerow(
                    [
                        _csv_label(name),
                        run.name,
                        stats.start,
                        stats.end,
                        stats.sessions,
                        stats.total_return,
                        excess,
                        stats.max_drawdown,
                        stats.sharpe,
                        stats.exposure,
                        costs,
                        len(run.fills),
                        link,
                    ]
                )
                sharpe = "—" if stats.sharpe is None else f"{stats.sharpe:.2f}"
                color = "pos" if excess > 0 else "neg" if excess < 0 else ""
                spread = f"{100 * excess:+.2f} pp" if run is not hold else "—"
                rows.append(
                    f'<tr><th scope="row">{label}</th><td>{stats.total_return:+.2%}</td>'
                    f'<td class="{color}">{spread}</td><td>{stats.max_drawdown:.2%}</td>'
                    f"<td>{sharpe}</td><td>{stats.exposure:.2%}</td><td>{costs:,.2f}</td></tr>"
                )
            notices.extend(f"{name} · {note}" for note in notes)
            alerts = "".join(f'<p class="warning">{escape(note)}</p>' for note in notes)
            sections.append(
                f'<section><h2>{escape(name)}</h2>{alerts}<div class="scroll"><table>'
                "<thead><tr><th>Portfolio</th><th>Net return</th><th>Vs. hold</th>"
                "<th>Drawdown</th><th>Sharpe</th><th>Invested</th><th>Costs</th></tr></thead>"
                f"<tbody>{''.join(rows)}</tbody></table></div></section>"
            )
        caption = (
            f"{baseline.start} to {baseline.end} · {baseline.sessions:,} matched sessions · "
            f"{mode} prices · {settings.initial_cash:,.2f} initial cash per portfolio"
        )
        template = template.replace("<!--WARMUP-->", str(len(bars) - baseline.sessions))
        html = template.replace("<!--CAPTION-->", caption).replace(
            "<!--SECTIONS-->", "".join(sections)
        )
        (stage / "index.html").write_text(html, encoding="utf-8")
    return notices
