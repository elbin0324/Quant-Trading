"""Signals are generated one completed bar at a time."""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from typing import Protocol

from .data import Bar


class Strategy(Protocol):
    """Create a fresh instance for each run. True means long, False means flat."""

    @property
    def name(self) -> str: ...

    @property
    def warmup(self) -> int: ...

    def on_close(self, bar: Bar) -> bool | None:
        """Return the next target. None means there is insufficient history."""
        ...


class BuyAndHold:
    name = "Buy and hold"
    warmup = 1

    def on_close(self, bar: Bar) -> bool:
        return True


class SmaCross:
    def __init__(self, fast: int = 20, slow: int = 100):
        if not 1 <= fast < slow:
            raise ValueError("SMA windows must satisfy 1 <= fast < slow")
        self.name = f"SMA {fast} / {slow}"
        self.fast = fast
        self.warmup = slow
        self._closes: deque[Decimal] = deque(maxlen=slow)
        self._fast_sum = self._slow_sum = Decimal(0)

    def on_close(self, bar: Bar) -> bool | None:
        if len(self._closes) >= self.fast:
            self._fast_sum -= self._closes[-self.fast]
        if len(self._closes) == self.warmup:
            self._slow_sum -= self._closes[0]
        self._closes.append(bar.close)
        self._fast_sum += bar.close
        self._slow_sum += bar.close
        if len(self._closes) < self.warmup:
            return None
        return self._fast_sum * self.warmup > self._slow_sum * self.fast


class Breakout:
    """Enter on a new closing high. Exit on a new closing low."""

    def __init__(self, entry: int = 55, exit: int = 20):
        if min(entry, exit) < 1:
            raise ValueError("breakout windows must be positive")
        self.name = f"Breakout {entry} / {exit}"
        self.entry = entry
        self.exit = exit
        self.warmup = max(entry, exit) + 1
        self._highs: deque[Decimal] = deque(maxlen=entry)
        self._lows: deque[Decimal] = deque(maxlen=exit)
        self._long = False

    def on_close(self, bar: Bar) -> bool | None:
        ready = len(self._highs) == self.entry and len(self._lows) == self.exit
        if ready:
            if bar.close > max(self._highs):
                self._long = True
            elif bar.close < min(self._lows):
                self._long = False
        self._highs.append(bar.close)
        self._lows.append(bar.close)
        return self._long if ready else None
