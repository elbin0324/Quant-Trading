"""One event loop for historical quotes and locally simulated IBKR paper trading."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .model import TICK_CENTS, Risk, Settings, Trade
from .quotes import Quote
from .sessions import Sessions, Window
from .signals import BookSignal, MinuteSignal

NY = ZoneInfo("America/New_York")
MINUTE = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class Order:
    at: datetime
    side: int  # side of transaction
    reason: str


@dataclass(frozen=True, slots=True)
class Position:
    signal_ts: datetime
    entry_ts: datetime
    side: int
    entry: int


class Engine:
    """All positions and orders are local. An absent quote can never fill an order."""

    def __init__(self, settings: Settings, sessions: Sessions, strategy="book", forecast=None):
        if strategy not in {"book", "reversal", "ridge"}:
            raise ValueError("Unknown strategy")
        if strategy == "ridge" and forecast is None:
            raise ValueError("The ridge model requires a fitted forecast")
        self.strategy = strategy
        self.factory = {"book": BookSignal, "reversal": MinuteSignal}.get(strategy)
        if strategy == "ridge":
            self.factory = forecast.signal
        self.s = settings
        self.sessions = sessions
        self.latency = timedelta(milliseconds=settings.latency_ms)
        self.gap = timedelta(milliseconds=settings.max_gap_ms)
        self.hold = timedelta(seconds=settings.max_hold_seconds)
        self.window: Window | None = None
        self.risk = Risk(settings)
        self.trades: list[Trade] = []
        self.counts = Counter()
        self.position: Position | None = None
        self.pending: Order | None = None
        self.first: datetime | None = None
        self.last: Quote | None = None
        self.last_allowed: Quote | None = None
        self.net = self.unrealized = self.peak = self.drawdown = 0
        self.daily = {}
        self._reset_signal()

    def _reset_signal(self):
        self.signal = self.factory()
        self.minute = None
        self.close = None

    def _window(self, ts):
        window = self.sessions.window(ts)
        if not window or self.strategy == "book":
            return window
        # Match the US regular-hours sample used for fitting minute signals.
        day = window.trade_date
        start = datetime.combine(day, time(9, 30), NY).astimezone(ts.tzinfo)
        end = datetime.combine(day, time(16), NY).astimezone(ts.tzinfo)
        if start <= ts < end:
            return Window(max(window.start, start), min(window.end, end), day)
        return None

    def _direction(self, q):
        if self.strategy == "book":
            return self.signal.update(q)
        minute = q.ts.replace(second=0, microsecond=0)
        side = 0
        if minute != self.minute:
            if self.minute and minute == self.minute + MINUTE:
                side = self.signal.update(self.close)
            self.minute = minute
        self.close = q.mid
        return side

    def _blocked(self, q):
        if q.ask - q.bid > self.s.max_spread_ticks:
            return "spread"
        if self.window.end - q.ts <= max(timedelta(minutes=5), self.hold + MINUTE):
            return "closing"
        return self.risk.block(q.ts, self.s.slippage_ticks)

    def _price(self, q, side):
        slip = self.s.slippage_ticks * side
        return (q.ask if side == 1 else q.bid) + slip

    def _cancel_entry(self, reason):
        if self.pending and not self.position:
            self.pending = None
            self.counts["cancel_" + reason] += 1

    def _fill(self, q):
        order = self.pending
        age = q.ts - order.at
        # A simulated market order is committed once sent. A wider book
        # during or after latency cannot retroactively veto a bad price.
        if age < self.latency:
            return
        price = self._price(q, order.side)
        self.pending = None
        pos = self.position
        if not pos:
            self.position = Position(order.at, q.ts, order.side, price)
            self.counts["entries"] += 1
            return
        trade = Trade(
            pos.signal_ts,
            pos.entry_ts,
            q.ts,
            pos.side,
            pos.entry,
            price,
            order.reason,
            2 * self.s.fee_cents,
        )
        self.trades.append(trade)
        self.risk.record(trade)
        self.net += trade.net_cents
        self.daily[self.window.trade_date] = self.risk.net_cents
        self.position = None
        self.unrealized = 0

    def _manage(self, q):
        pos = self.position
        move = ((q.bid if pos.side > 0 else q.ask) - pos.entry) * pos.side
        self.unrealized = (move - self.s.slippage_ticks) * TICK_CENTS - 2 * self.s.fee_cents
        if self.risk.net_cents + self.unrealized <= -self.s.daily_loss_cents:
            self.risk.halted = "daily_loss"
        if self.pending:
            return
        reason = self.risk.halted
        if not reason:
            if self.window.end - q.ts <= MINUTE:
                reason = "session_end"
            elif move <= -self.s.stop_ticks:
                reason = "stop"
            elif move >= self.s.target_ticks:
                reason = "target"
            elif q.ts - pos.entry_ts >= self.hold:
                reason = "timeout"
        if reason:
            self.pending = Order(q.ts, -pos.side, reason)

    def on_quote(self, q: Quote):
        if self.last and q.ts < self.last.ts:
            raise ValueError("Quotes arrived out of order")
        self.first = self.first or q.ts
        self.last = q
        self.counts["quotes"] += 1
        window = self._window(q.ts)
        if not window:
            self.counts["outside_session"] += 1
            self._cancel_entry("session")
            return

        changed = window != self.window
        gap = self.last_allowed and q.ts - self.last_allowed.ts > self.gap
        if changed or gap:
            self._cancel_entry("session" if changed else "gap")
            self._reset_signal()
            if self.window is None or window.trade_date != self.window.trade_date:
                self.risk = Risk(self.s)
                self.daily[window.trade_date] = 0
            self.window = window
            if gap and not changed:
                self.counts["data_gaps"] += 1
            if self.position:
                # The feed went dark with exposure. Charge the next executable
                # price, flag uncertainty and lock the rest of this trading day.
                self.risk.halted = "position_gap"
                self.counts["exposed_gaps"] += 1
                sent = self.pending.at if self.pending else q.ts
                self.pending = Order(sent, -self.position.side, "position_gap")
        self.last_allowed = q
        if self.pending:
            self._fill(q)
        direction = self._direction(q)
        if self.position:
            self._manage(q)
        elif direction and not self.pending:
            self.counts["signals"] += 1
            blocked = self._blocked(q)
            if blocked:
                self.counts["blocked_" + blocked] += 1
            else:
                self.pending = Order(q.ts, direction, "entry")

        mark = self.net + self.unrealized
        self.peak = max(self.peak, mark)
        self.drawdown = max(self.drawdown, self.peak - mark)
