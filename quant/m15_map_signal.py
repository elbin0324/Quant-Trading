"""A single prospective ES watch with two adjacent targets registered in advance.

The first mark strictly outside the center's ±1 point band sets the approach.
An observed return to the near edge, including a jump through, begins the test.
From here on, reaching either adjacent node before or on the decision ends it.
In approach coordinates a move to −2 rejects. A move to +2 accepts a break.
After that break, a fresh return to +1 or below must precede a move to +2
for a hold. Reaching −1 first invalidates the break. All crossings include
equality. There is no second attempt after rejection, hold or invalidation.

Aim at the adjacent node in the chosen direction and invalidate at the opposite
band edge. Require room from the current ES mark greater than the previous
30 complete seconds' ES range plus current MES spread and cash costs in points.
Execution and account constraints are separate.
"""

from collections import deque
from math import isfinite

BAND = 1.0
CONFIRM = 2.0
LOOKBACK = 30
USD = 5.0


def _price(value):
    return type(value) in (int, float) and isfinite(value) and value > 0 and value % 0.25 == 0


def detect(quotes, levels, *, fee=1.22):
    """Read a contiguous one-second prefix up to the first terminal decision.

    Quotes are synchronized records with session second s, ES price es and
    MES prices bid and ask. The caller supplies the pre-registered window and
    map [lower, center, upper]. A pending result may change with later marks.
    """
    lower, level, upper = levels
    if not (all(map(_price, (lower, level, upper))) and lower < level < upper):
        raise ValueError("Expected three increasing ES prices on the quarter-point grid")
    if type(fee) not in (int, float) or not isfinite(fee) or fee < 0:
        raise ValueError("Expected nonnegative round-trip cash cost")
    prior = deque(maxlen=LOOKBACK)
    previous = direction = None
    trace = dict(armed_s=None, approach=None, contact_s=None, break_s=None, retest_s=None)
    state = "no_contact"
    for quote in quotes:
        s, es, bid, ask = (quote[k] for k in ("s", "es", "bid", "ask"))
        if type(s) is not int or s < 0 or (previous is not None and s != previous + 1):
            raise ValueError("Expected consecutive whole session seconds")
        if not all(map(_price, (es, bid, ask))) or bid > ask:
            raise ValueError("Bad ES mark or MES quote")
        previous = s
        if direction is None:
            if abs(es - level) > BAND:
                direction = 1 if es < level else -1
                trace.update(armed_s=s, approach=direction)
            prior.append(es)
            continue

        x = direction * (es - level)
        if state == "no_contact" and x >= -BAND:
            state = "await_reaction"
            trace["contact_s"] = s
        if state != "no_contact" and not lower < es < upper:
            return dict(status="target_reached", s=s, **trace)

        if state == "await_reaction" and x <= -CONFIRM:
            side, kind = -direction, "reject"
        elif state == "await_hold" and x >= CONFIRM:
            side, kind = direction, "hold"
        else:
            if state == "await_reaction" and x >= CONFIRM:
                state = "await_retest"
                trace["break_s"] = s
            elif state == "await_retest" and x <= BAND:
                state = "await_hold"
                trace["retest_s"] = s
            if state == "await_hold" and x <= -BAND:
                return dict(status="invalidated", s=s, **trace)
            prior.append(es)
            continue

        if len(prior) < LOOKBACK:
            return dict(status="warmup", s=s, **trace)
        target = upper if side == 1 else lower
        pace = max(prior) - min(prior)
        room = side * (target - es)
        needed = pace + (ask - bid) + fee / USD
        trace.update(room=room, pace=pace, required_room=needed)
        if room <= needed:
            return dict(status="room", s=s, **trace)
        return dict(
            status="signal",
            s=s,
            side=side,
            level=level,
            target=target,
            stop=level - side * BAND,
            kind=kind,
            **trace,
        )
    return dict(status=state, s=None, **trace)
