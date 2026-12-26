"""Command-line entry points for offline strategy research."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from decimal import Decimal, DecimalException, InvalidOperation
from pathlib import Path

from .comparison import compare
from .data import History, load_history, synthetic_bars
from .diagnostics import execution_warnings
from .engine import Settings, backtest
from .metrics import summarize
from .report import write_report
from .research import DEFAULT_GRID, DEFAULT_TEST, DEFAULT_TRAIN, Fold, benchmark, walk_forward
from .strategies import Breakout, SmaCross


def _number(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("expected a decimal number") from exc


def _pair(value: str) -> tuple[int, int]:
    try:
        fast, slow = value.split(":")
        return int(fast), int(slow)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use fast:slow, e.g. 10:50") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="quant-trading", description="Daily single-asset backtests. Research only."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate a daily price file without running a strategy")
    demo = sub.add_parser("demo", help="walk-forward test on reproducible synthetic data")
    single = sub.add_parser("backtest", help="evaluate a fixed strategy on CSV data")
    rolling = sub.add_parser("walk-forward", help="select SMA parameters on rolling past windows")
    compare_cmd = sub.add_parser(
        "compare", help="compare default rules and buy-and-hold on matched CSV sessions"
    )
    compare_cmd.add_argument(
        "inputs", nargs="+", type=Path, help="daily price CSVs with unique filenames"
    )
    compare_cmd.add_argument(
        "--adjust", action="store_true", help="rescale OHLC by Adj Close / Close in all inputs"
    )
    for command in (demo, single, rolling, compare_cmd):
        command.add_argument("--out", type=Path, help="new report directory (default under runs/)")
        command.add_argument(
            "--cash", type=_number, default=Decimal("100000"), help="starting cash (100000)"
        )
        command.add_argument(
            "--commission-bps",
            type=_number,
            default=Decimal("1"),
            help="commission per side (1 bp)",
        )
        command.add_argument(
            "--slippage-bps",
            type=_number,
            default=Decimal("2"),
            help="adverse fill slippage per side (2 bp)",
        )
        command.add_argument(
            "--allocation",
            type=_number,
            default=Decimal("1"),
            help="fraction of available cash on entry (1)",
        )
        command.add_argument(
            "--whole-shares", action="store_true", help="round quantity down to whole shares"
        )
    for command in (check, single, rolling):
        command.add_argument("prices", type=Path, help="one chronological daily price CSV")
        command.add_argument(
            "--adjust", action="store_true", help="rescale OHLC by Adj Close / Close"
        )
    for command in (demo, rolling):
        command.add_argument(
            "--train", type=int, default=DEFAULT_TRAIN, help="sessions per training period (504)"
        )
        command.add_argument(
            "--test", type=int, default=DEFAULT_TEST, help="sessions until each refit (126)"
        )
        command.add_argument(
            "--grid",
            type=_pair,
            nargs="+",
            default=DEFAULT_GRID,
            metavar="FAST:SLOW",
            help="SMA pairs (5:20 10:50 20:100 50:200)",
        )
    single.add_argument("--strategy", choices=("sma", "breakout"), default="sma")
    single.add_argument("--fast", type=int, help="fast SMA window (20)")
    single.add_argument("--slow", type=int, help="slow SMA window (100)")
    single.add_argument("--entry", type=int, help="prior closes for breakout entry (55)")
    single.add_argument("--exit", type=int, help="prior closes for breakout exit (20)")
    single.add_argument(
        "--start", type=date.fromisoformat, help="first eligible execution date, YYYY-MM-DD"
    )
    single.add_argument("--end", type=date.fromisoformat, help="last date, YYYY-MM-DD inclusive")
    return parser


def _destination(command: str) -> Path:
    base = Path("runs") / command
    out = base
    i = 1
    while out.exists():
        i += 1
        out = base.with_name(f"{command}-{i}")
    return out


def _settings(args: argparse.Namespace) -> Settings:
    return Settings(
        args.cash, args.commission_bps, args.slippage_bps, args.allocation, args.whole_shares
    )


def _execute(args: argparse.Namespace) -> None:
    if args.command == "compare":
        out = args.out or _destination(args.command)
        for warning in compare(args.inputs, _settings(args), out, adjust=args.adjust):
            print(f"Warning: {warning}", file=sys.stderr)
        print(f"Comparison  {out / 'index.html'}")
        return
    demo = args.command == "demo"
    history = History(synthetic_bars()) if demo else load_history(args.prices, adjust=args.adjust)
    bars = history.bars
    warnings = list(history.warnings)
    for message in warnings:
        print(f"Warning: {message}", file=sys.stderr)
    source = "Synthetic weekdays" if demo else args.prices.name
    mode = "Synthetic" if demo else ("Adjusted" if args.adjust else "As supplied")
    if args.command == "check":
        print(
            f"{source} | {mode} | {bars[0].date} to {bars[-1].date} | {len(bars)} bars | {len(warnings)} warnings"
        )
        return
    settings = _settings(args)
    folds: list[Fold] = []
    params: dict[str, object]
    if args.command == "backtest":
        strategy: SmaCross | Breakout
        if args.strategy == "sma":
            if args.entry is not None or args.exit is not None:
                raise ValueError("--entry and --exit require --strategy breakout")
            strategy = SmaCross(
                20 if args.fast is None else args.fast, 100 if args.slow is None else args.slow
            )
            params = {"fast": strategy.fast, "slow": strategy.warmup}
        else:
            if args.fast is not None or args.slow is not None:
                raise ValueError("--fast and --slow require --strategy sma")
            strategy = Breakout(
                55 if args.entry is None else args.entry, 20 if args.exit is None else args.exit
            )
            params = {"entry": strategy.entry, "exit": strategy.exit}
        run = backtest(bars, strategy, settings, start=args.start, end=args.end)
    else:
        params = {"train": args.train, "test": args.test, "grid": args.grid}
        run, folds = walk_forward(
            bars, settings, train=args.train, test=args.test, candidates=args.grid
        )
    hold = benchmark(bars, run)
    for message in execution_warnings(run, hold):
        warnings.append(message)
        print(f"Warning: {message}", file=sys.stderr)
    out = args.out or _destination(args.command)
    write_report(
        out,
        bars,
        run,
        hold,
        source=source,
        mode=mode,
        parameters=params,
        folds=folds,
        demo=demo,
        warnings=warnings,
    )
    result = summarize(run)
    print(f"{source} | {mode} | {result.start} to {result.end} | {result.sessions} sessions")
    print(
        f"{'Portfolio':<22} {'Return':>10} {'Drawdown':>11} {'Sharpe':>8} {'Equity':>16} {'Costs':>12}"
    )
    for portfolio in (run, hold):
        stats = summarize(portfolio)
        sharpe = "n/a" if stats.sharpe is None else f"{stats.sharpe:.2f}"
        print(
            f"{portfolio.name:<22} {stats.total_return:>+10.2%} {stats.max_drawdown:>11.2%} "
            f"{sharpe:>8} {stats.ending_equity:>16,.2f} {stats.commissions + stats.slippage:>12,.2f}"
        )
    print(f"Report  {out / 'report.html'}")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        _execute(args)
    except (ValueError, OSError, DecimalException, csv.Error) as exc:
        print(f"quant-trading: {exc}", file=sys.stderr)
        return 2
    return 0
