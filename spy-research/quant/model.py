"""Common risk units and accounting for one Micro E-mini Nasdaq-100 contract."""

from dataclasses import dataclass, fields
from datetime import datetime, timedelta

TICK_CENTS = 50  # 0.25 index points at USD 2 per point


@dataclass(frozen=True, slots=True)
class Settings:
    fee_cents: int = 61  # per contract, per side
    bar_cost_ticks: int = 2  # total spread + slippage proxy for OHLC prices, per side
    slippage_ticks: int = 1  # additional to crossing the observed book in quote replay
    latency_ms: int = 250
    max_spread_ticks: int = 2
    max_gap_ms: int = 5000
    stop_ticks: int = 48
    target_ticks: int = 72
    max_hold_seconds: int = 180
    cooldown_seconds: int = 60
    daily_loss_cents: int = 15000
    max_trades: int = 20
    max_consecutive_losses: int = 4

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            minimum = (
                0
                if field.name
                in {"bar_cost_ticks", "slippage_ticks", "fee_cents", "cooldown_seconds"}
                else 1
            )
            if type(value) is not int or value < minimum or value > 10**8:
                raise ValueError(f"{field.name} requires an integer in [{minimum}, 100000000]")
        if self.latency_ms >= self.max_gap_ms:
            raise ValueError("latency_ms must be less than max_gap_ms")

    @classmethod
    def fast(cls):
        return cls(stop_ticks=16, target_ticks=28, max_hold_seconds=90, cooldown_seconds=15)


@dataclass(frozen=True, slots=True)
class Trade:
    signal_ts: datetime
    entry_ts: datetime
    exit_ts: datetime
    side: int
    entry: int  # ticks
    exit: int
    reason: str
    fees_cents: int

    @property
    def gross_cents(self) -> int:
        return (self.exit - self.entry) * self.side * TICK_CENTS

    @property
    def net_cents(self) -> int:
        return self.gross_cents - self.fees_cents

    @property
    def seconds(self) -> float:
        return (self.exit_ts - self.entry_ts).total_seconds()


class Risk:
    """Checked before a signal is accepted and again before a simulated fill."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.count = self.net_cents = self.loss_streak = 0
        self.after = None
        self.halted = ""

    def block(self, ts: datetime, exit_cost_ticks: int) -> str | None:
        s = self.settings
        if self.halted:
            return self.halted
        if self.count >= s.max_trades:
            return "trade_limit"
        if self.loss_streak >= s.max_consecutive_losses:
            return "loss_streak"
        budget = (s.stop_ticks + exit_cost_ticks) * TICK_CENTS + 2 * s.fee_cents
        if self.net_cents - budget < -s.daily_loss_cents:
            return "loss_budget"
        if self.after and ts < self.after:
            return "cooldown"
        return None

    def record(self, trade: Trade) -> None:
        self.count += 1
        self.net_cents += trade.net_cents
        self.loss_streak = self.loss_streak + 1 if trade.net_cents < 0 else 0
        self.after = trade.exit_ts + timedelta(seconds=self.settings.cooldown_seconds)
        if self.net_cents <= -self.settings.daily_loss_cents:
            self.halted = "daily_loss"
