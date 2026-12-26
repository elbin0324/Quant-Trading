"""Matched benchmarks and rolling, out-of-sample parameter selection."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from .data import Bar
from .engine import DEFAULT_SETTINGS, Run, Settings, backtest, signals, simulate
from .metrics import summarize
from .strategies import BuyAndHold, SmaCross

DEFAULT_TRAIN = 504
DEFAULT_TEST = 126
DEFAULT_GRID = ((5, 20), (10, 50), (20, 100), (50, 200))


@dataclass(frozen=True, slots=True)
class Fold:
    train_start: date
    train_end: date
    test_start: date
    test_end: date
    selected: str
    training_sharpes: dict[str, float | None]


def benchmark(bars: Sequence[Bar], run: Run) -> Run:
    """Use the identical execution window, capital, allocation and trading costs."""
    return backtest(bars, BuyAndHold(), run.settings, start=run.days[0].date, end=run.days[-1].date)


def walk_forward(
    bars: Sequence[Bar],
    settings: Settings = DEFAULT_SETTINGS,
    *,
    candidates: Sequence[tuple[int, int]] = DEFAULT_GRID,
    train: int = DEFAULT_TRAIN,
    test: int = DEFAULT_TEST,
) -> tuple[Run, list[Fold]]:
    """Select on trailing closes, then trade the selected rule until the next refit."""
    if not candidates or len(set(candidates)) != len(candidates):
        raise ValueError("supply at least one candidate and no duplicates")
    if train < 2 or test < 1:
        raise ValueError("use at least two training sessions and one test session")
    rules = [SmaCross(fast, slow) for fast, slow in candidates]
    first = max(rule.warmup for rule in rules) + train
    if first >= len(bars):
        raise ValueError(f"walk-forward needs at least {first + 1} bars with these settings")
    paths = {rule.name: signals(bars, rule) for rule in rules}
    live_targets: list[bool | None] = [None] * len(bars)
    folds = []
    for cut in range(first, len(bars), test):
        stop = min(cut + test, len(bars))
        scores: dict[str, float | None] = {}
        for name, path in paths.items():
            training_run = simulate(bars, path, settings, name=name, start=cut - train, stop=cut)
            scores[name] = summarize(training_run).sharpe
        valid = {name: value for name, value in scores.items() if value is not None}
        selected = max(valid, key=valid.__getitem__) if valid else "Cash"
        # The first test open uses the final training close. Never use that open for scoring.
        live_targets[cut - 1 : stop - 1] = (
            paths[selected][cut - 1 : stop - 1] if valid else [False] * (stop - cut)
        )
        folds.append(
            Fold(
                bars[cut - train].date,
                bars[cut - 1].date,
                bars[cut].date,
                bars[stop - 1].date,
                selected,
                scores,
            )
        )
    # A single replay carries cash and positions across folds. Switching to an
    # already-held target incurs no fictional liquidation or second entry.
    run = simulate(
        bars, live_targets, settings, name="Walk-forward SMA", start=first, stop=len(bars)
    )
    return run, folds
