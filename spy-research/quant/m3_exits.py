"""Model 3 frozen brackets and sampled ES paths for one simulated MES."""

from __future__ import annotations

from math import ceil, floor, isfinite, pi

from .m2_sim import MAX_GAP, USD, jump
from .m2_sim import Attempt as BaseAttempt

TICK = 0.25
FAMILIES = ("magnet", "anticipate", "reject", "break", "retest")


def plans(family, side, mark, low, high, *, swing=None, next_level=None, scale=4.0):
    """Size independent actions at signal time. All prices and scale are ES points.

    side is the proposed trade direction. swing is the adverse extreme, next_level
    the facing edge of the next strong zone in the trade direction, and scale a
    trailing one-minute ATR. A plan can fail its own room or exposure check.
    """
    if family not in FAMILIES or side not in (-1, 1) or low > high:
        raise ValueError("Invalid family, direction or zone")
    if any(
        not isfinite(x) or x <= 0 or x % TICK
        for x in (mark, low, high, swing, next_level)
        if x is not None
    ) or not (isfinite(scale) and scale > 0):
        raise ValueError("Expected positive tick prices and a positive range")

    atr = max(0.5, scale)
    pad = TICK * ceil(0.2 * atr / TICK)
    # Orient the zone as if long. Only a magnet trade moves toward the zone.
    lower, upper = (low, high) if side > 0 else (high, low)
    room = float("inf") if next_level is None else (next_level - mark) * side
    adverse = 0.0 if swing is None else (mark - swing) * side
    if family == "magnet":
        room = min(room, (lower - mark) * side)
        quick = atr
        structure = max(1.5 * atr, adverse + pad)
    else:
        # Quick needs the facing edge to hold. Structure allows a test through
        # the entire zone, including any deeper adverse probe already observed.
        quick = max(0.75 * atr, (mark - upper) * side + TICK)
        structure = max(atr, max((mark - lower) * side, adverse) + pad)

    result = []
    for name, distance, shortest, longest in (
        ("quick", quick, 2, 5),
        ("structure", structure, 8, 20),
    ):
        risk = max(1.5, TICK * ceil(distance / TICK))
        if risk > 12:
            continue
        reward = room - TICK
        if name == "quick":
            reward = min(reward, max(2.0, 1.25 * risk))
        elif family != "magnet":
            reward = min(reward, 2 * risk)
        reward = TICK * floor(reward / TICK)
        if reward < 1.5:
            continue
        # Approximate mean exit time between two barriers in a driftless walk.
        minutes = round((8 / pi) * risk * reward / atr**2)
        result.append(
            dict(
                plan=name,
                stop=mark - side * risk,
                target=mark + side * reward,
                horizon=60 * min(longest, max(shortest, minutes)),
                risk=USD * risk,
                risk_pts=risk,
                reward_pts=reward,
            )
        )
    return result


class Attempt(BaseAttempt):
    """Use the Model 2 fill engine and track excursions on fresh observations."""

    def __post_init__(self):
        self.row = self.row.copy()
        super().__post_init__()

    def advance(self, s, price):
        out = super().advance(s, price)
        if self.entry_s < 0 or (out is not None and "exit" not in out):
            return out
        if self.entry_s == s:
            self.best = self.worst = 0.0
            self.best_s = self.worst_s = s
            return None
        # A limit order has already sold/bought at the target. Do not count a
        # better confirming print as profit that could have been given back.
        if out is not None:
            price = out["exit"]
        move = (price - self.entry) * self.side
        if move > self.best:
            self.best, self.best_s = move, s
        elif move < self.worst:
            self.worst, self.worst_s = move, s
        if out is not None:
            out.update(
                entry_slip_pts=(self.entry - self.row["mark"]) * self.side,
                hold_s=s - self.entry_s,
                mfe_pts=self.best,
                mae_pts=abs(self.worst),
                mfe_s=self.best_s - self.entry_s,
                mae_s=self.worst_s - self.entry_s,
                giveback_pts=self.best - move,
                stop_trigger_s=self.stop_due - self.delay // 2 if self.stop_due >= 0 else None,
            )
        return out


def _after_exit(out, order, t, p, i):
    """Add retrospective excursions only for continuous, fully observed windows."""
    out.update(post60_mfe_pts=None, post60_mae_pts=None, post300_mfe_pts=None, post300_mae_pts=None)
    last_s, last, moved = order.last_s, order.last, order.moved
    best = worst = 0.0
    i += 1
    for seconds in (60, 300):
        end = out["exit_s"] + seconds
        while last_s < end:
            if i >= len(t):
                return
            s, price = t[i], p[i]
            if s >= order.limit or s - last_s > MAX_GAP or s - moved >= 180 or jump(price, last):
                return
            if s > end:
                break
            move = (price - out["exit"]) * order.side
            if move > best:
                best = move
            elif move < worst:
                worst = move
            if price != last:
                moved = s
            last_s, last = s, price
            i += 1
        out[f"post{seconds}_mfe_pts"] = best
        out[f"post{seconds}_mae_pts"] = abs(worst)


def path(row, t, p, i, delay=6):
    """Label one action from session arrays. i indexes the signal observation."""
    if len(t) != len(p) or not 0 <= i < len(t) or t[i] != row["s"] or p[i] != row["mark"]:
        raise ValueError("Expected aligned observations starting at the signal")
    order = Attempt(row, delay)
    for j in range(i + 1, len(t)):
        out = order.advance(t[j], p[j])
        if out is not None:
            if "exit" in out:
                _after_exit(out, order, t, p, j)
            return out
    return order.finish()
