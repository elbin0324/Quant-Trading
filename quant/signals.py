"""Causal signals. Neither strategy has access to subsequent observations."""

from collections import deque
from datetime import timedelta
from math import sqrt

from .quotes import Quote


class MinuteSignal:
    """Look for a reversal after an unusually large move away from the local mean."""

    def __init__(self):
        self.closes = deque(maxlen=16)

    def update(self, close_ticks: float) -> int:
        # Fit the band on 15 earlier closes, *excluding* the excursion and reversal.
        side = 0
        if len(self.closes) == self.closes.maxlen:
            *history, extreme = self.closes
            mean = sum(history) / len(history)
            sigma = sqrt(sum((p - mean) ** 2 for p in history) / len(history))
            # Require at least 4 points of displacement, then a 1 point retracement.
            threshold = max(16, 2 * sigma)
            if extreme - mean >= threshold and close_ticks <= extreme - 4:
                side = -1
            elif mean - extreme >= threshold and close_ticks >= extreme + 4:
                side = 1
        self.closes.append(close_ticks)
        return side


class BookSignal:
    """Short-horizon breakout with directional efficiency and bid/ask size support."""

    def __init__(self):
        self.samples = deque(maxlen=31)

    def update(self, quote: Quote) -> int:
        if self.samples and quote.ts - self.samples[-1].ts < timedelta(seconds=1):
            return 0
        self.samples.append(quote)
        if len(self.samples) < 31:
            return 0
        prices = [q.mid for q in self.samples]
        change = prices[-1] - prices[0]
        side = 1 if change > 0 else -1
        travel = sum(abs(b - a) for a, b in zip(prices, prices[1:]))
        if abs(change) < max(8, 0.35 * travel) or side * (prices[-1] - prices[-6]) < 3:
            return 0
        if side * prices[-1] < max(side * p for p in prices[:-1]) + 1:
            return 0
        support = (
            sum(
                (q.bid_size - q.ask_size) / (q.bid_size + q.ask_size)
                for q in list(self.samples)[-5:]
            )
            / 5
        )
        return side if side * support >= 0.1 else 0
