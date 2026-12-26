"""Decide at the first ES recovery after a failed test. All prices are integer ticks."""

from collections.abc import Sequence
from datetime import date

from .m19 import Frame, Signal, Watch

HORIZON = 600
LAST_OFFSET = HORIZON - 2 * 12 - 1
ROOM = 3


def _validate(watch: Watch) -> None:
    if (
        not isinstance(watch, Watch)
        or not isinstance(watch.day, str)
        or date.fromisoformat(watch.day).isoformat() != watch.day
        or any(type(x) is not int for x in (watch.s, watch.d, watch.pivot, watch.b))
        or not 1 <= watch.s < 82_800 - HORIZON
        or watch.d not in (-1, 1)
        or not watch.pivot > watch.b > 0
    ):
        raise ValueError("Expected a dated watch with positive tick boundaries and room for expiry")


def _clock(frame: Frame) -> int:
    if not isinstance(frame, Frame) or type(frame.s) is not int or not 1 <= frame.s < 82_800:
        raise ValueError("Expected a whole-second session frame")
    return frame.s


def _decision(watch: Watch, frame: Frame, adverse_s: int, extreme: int, reclaim: int) -> Signal:
    """Consume this book exactly once. A rejected reclaim ends both watches."""
    d, bid, ask = watch.d, frame.bid, frame.ask
    if bid is None and ask is None:
        return Signal("missing", adverse_s, frame.s)
    if type(bid) is not int or type(ask) is not int or not 0 < bid < ask:
        raise ValueError("Expected a complete, positive, uncrossed MES book in ticks")
    if d * (watch.pivot - frame.es) <= 0:
        return Signal("overshoot", adverse_s, frame.s)
    entry, liquidation = (ask, bid) if d == 1 else (bid, ask)
    stop = extreme - d
    if stop <= 0 or d * (liquidation - stop) <= 0:
        return Signal("unsafe", adverse_s, frame.s)
    if d * (watch.pivot - entry) < ROOM:
        return Signal("room", adverse_s, frame.s)
    return Signal("ready", adverse_s, frame.s, stop, d * (liquidation - reclaim) >= 0)


def decide(watch: Watch, frames: Sequence[Frame]) -> Signal:
    """Read the consecutive ES prefix from contact until a terminal decision.

    The input can start partway through a session. No observations beyond the
    decision are needed, including the entry quote or future settlement data.
    """
    _validate(watch)
    if not frames:
        return Signal("missing")
    index = watch.s - _clock(frames[0])
    if index < 0:
        return Signal("missing")
    d = watch.d
    adverse = watch.pivot - d * watch.b
    reclaim = adverse + d * ((watch.b + 3) // 4)
    adverse_s = None
    for offset in range(LAST_OFFSET + 1):
        if index + offset >= len(frames):
            return Signal("missing", adverse_s)
        frame = frames[index + offset]
        t = _clock(frame)
        if t > watch.s + offset or frame.es is None:
            return Signal("missing", adverse_s)
        if t < watch.s + offset:
            raise ValueError("Expected consecutive increasing session seconds")
        price = frame.es
        if type(price) is not int or price <= 0:
            raise ValueError("Expected positive ES tick prices")
        distance = d * (price - watch.pivot)
        if offset == 0 and abs(distance) >= watch.b:
            raise ValueError("Both ES boundaries must be open at first contact")
        if adverse_s is None:
            if distance >= watch.b:
                return Signal("favorable")
            if distance <= -watch.b:
                adverse_s, extreme = t, price
        elif d * (price - reclaim) >= 0:
            # The recovery is strictly later and cannot worsen the extreme.
            return _decision(watch, frame, adverse_s, extreme, reclaim)
        elif d * (price - extreme) < 0:
            extreme = price
    return Signal("expired", adverse_s)
