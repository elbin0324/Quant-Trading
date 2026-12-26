"""Daily, single-asset strategy research with no broker integration."""

from .data import Bar, History, load_history, read_csv, synthetic_bars
from .engine import Run, Settings, backtest
from .metrics import Summary, summarize
from .research import benchmark, walk_forward
from .strategies import Breakout, BuyAndHold, SmaCross, Strategy

__all__ = [
    "Bar",
    "Breakout",
    "BuyAndHold",
    "History",
    "Run",
    "Settings",
    "SmaCross",
    "Strategy",
    "Summary",
    "backtest",
    "benchmark",
    "load_history",
    "read_csv",
    "summarize",
    "synthetic_bars",
    "walk_forward",
]
