"""Fill and risk assumptions, with ex-ante friction for policy decisions."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .native import integer, kernel


@dataclass(frozen=True)
class Config:
    cash: float = 30_000.0
    position_risk: float = 75.0
    daily_risk: float = 225.0
    floor: float = 25_000.0
    delay: int = 2
    slip: float = 0.01
    fee: str = "fixed"
    cutoff: int = 389
    long_only: bool = False
    mode: str = "stop_first"
    cooldown: int = 0
    stop_slip: float = 0.0
    # Optional research stresses. No broker margin eligibility is implied.
    gross_limit: float = 1.0
    compound: bool = False
    participation: float = 0.0
    maintenance: float = 0.0

    def array(self):
        if (
            not np.isfinite([self.gross_limit, self.participation, self.maintenance]).all()
            or not 0 < self.gross_limit <= 10
            or not 0 <= self.participation <= 1
            or not 0 <= self.maintenance <= 1
            or self.gross_limit * self.maintenance > 1 + 1e-10
            or not isinstance(self.compound, (bool, np.bool_))
        ):
            raise ValueError("invalid leverage, participation or maintenance assumption")
        numbers = (
            self.cash,
            self.position_risk,
            self.daily_risk,
            self.floor,
            self.slip,
        )
        if (
            not np.isfinite(self.stop_slip)
            or self.stop_slip < 0
            or not np.isfinite(numbers).all()
            or min(numbers) < 0
            or self.floor >= self.cash
            or min(self.position_risk, self.daily_risk) <= 0
        ):
            raise ValueError("invalid cash, risk limits, floor or impact")
        return np.array(
            [
                *numbers,
                integer(self.delay, 1, 389, "delay"),
                ("none", "fixed", "tiered").index(self.fee),
                integer(self.cutoff, 1, 389, "cutoff"),
                int(bool(self.long_only)),
                ("stop_first", "target_first", "close_only").index(self.mode),
                integer(self.cooldown, 0, 390, "cooldown"),
                self.stop_slip,
                self.gross_limit,
                int(self.compound),
                self.participation,
                self.maintenance,
            ],
            dtype=float,
        )


def expected_cost(price, risk, parts=1, config=Config(), weight=1.0, notional_weight=1.0):
    """All planned round-trip tickets, USD/share. Infinite if unfundable.

    Uses the starting balance of config as a constant reference, today's quoted
    price for both directions and a conservative maximum over long and short.
    """
    parts = integer(parts, 1, 3, "parts")
    p, r, w, cap = np.broadcast_arrays(price, risk, weight, notional_weight)
    arrays = [np.ascontiguousarray(a, dtype=float) for a in (p, r, w, cap)]
    out = np.full(p.shape, np.inf)
    kernel("costs", "DiDDDDiD", "costs_v2")(config.array(), out.size, *arrays, parts, out)
    return out
