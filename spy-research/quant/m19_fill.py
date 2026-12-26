"""One committed MES paper order with delayed, side-correct quoted fills."""

from operator import index

from .m19 import Frame, Signal, Watch

TICK_CENTS = 125
FEE_CENTS = 122
HORIZON = 600
DELAYS = (6, 12)


def _integer(value):
    if isinstance(value, bool):
        raise ValueError("Expected a whole tick or second")
    try:
        return index(value)
    except TypeError as exc:
        raise ValueError("Expected a whole tick or second") from exc


def _at(frames, second):
    """Frames cover consecutive boundaries. Never substitute a later observation."""
    if not frames:
        return None
    i = second - _integer(frames[0].s)
    if i < 0 or i >= len(frames) or frames[i].s != second:
        return None
    return frames[i]


def _sides(frame, d):
    if frame is None or frame.bid is None or frame.ask is None:
        return None
    bid, ask = _integer(frame.bid), _integer(frame.ask)
    if not 0 < bid < ask:
        raise ValueError("Invalid MES book")
    return (ask, bid) if d == 1 else (bid, ask)


def _plan(watch, signal, frames):
    d, pivot = _integer(watch.d), _integer(watch.pivot)
    deadline = _integer(watch.s) + HORIZON
    if signal.status != "ready" or d not in (-1, 1):
        raise ValueError("A ready signal and valid approach are required")
    decision, stop = _integer(signal.decision_s), _integer(signal.stop)
    if not watch.s <= decision < deadline - 2 * max(DELAYS) or stop <= 0:
        raise ValueError("Invalid decision clock or stop")
    book = _sides(_at(frames, decision), d)
    if book is None:
        raise ValueError("Missing MES decision quote")
    opposite, liquidation = book
    if d * (pivot - opposite) < 3 or d * (liquidation - stop) <= 0:
        raise ValueError("Decision lacks room to the pivot or has crossed the stop")
    return d, pivot, deadline, decision, stop, opposite


def reserve(watch: Watch, signal: Signal, frames: list[Frame]) -> int:
    """Cents at the decision quote, including a two-tick allowance in both runs."""
    d, _, _, _, stop, opposite = _plan(watch, signal, frames)
    return TICK_CENTS * (d * (opposite - stop) + 2) + FEE_CENTS


def _unearned(frames, signal, d, decision):
    if signal.adverse_s is None:
        return None
    adverse = _integer(signal.adverse_s)
    if adverse >= decision:
        raise ValueError("Recovery must follow the adverse crossing")
    a, b = _at(frames, adverse), _at(frames, decision)
    if a is None or a.es is None or b.es is None:
        return None
    return d * (_integer(b.es) - _integer(a.es))


def settle(watch: Watch, signal: Signal, frames: list[Frame], delay: int) -> dict:
    """A prequeued time exit wins ties. Missing MES observations leave net unknown."""
    delay = _integer(delay)
    if delay not in DELAYS:
        raise ValueError("Expected delay 6 or 12 seconds")
    d, pivot, deadline, decision, stop, opposite = _plan(watch, signal, frames)
    haircut = int(delay == 12)
    entry_s = decision + delay
    result = dict(
        entry_s=entry_s,
        entry=None,
        exit_s=None,
        exit=None,
        reason="unknown",
        trigger_s=None,
        trigger_reason=None,
        missing_s=None,
        fee_cents=FEE_CENTS,
        gross_cents=None,
        net=None,
        entry_slippage_ticks=None,
        exit_slippage_ticks=None,
        mae_ticks=None,
        mae_cents=None,
        unearned_ticks=_unearned(frames, signal, d, decision),
    )
    release = deadline
    reason = "time"
    ref = None
    for s in range(entry_s, deadline + 1):
        book = _sides(_at(frames, s), d)
        if book is None:
            result["missing_s"] = s
            return result
        current, liquidation = book
        if s == entry_s:
            entry = current + d * haircut
            result["entry"] = entry
            result["entry_slippage_ticks"] = d * (entry - opposite)
            result["mae_ticks"] = 0
        result["mae_ticks"] = max(result["mae_ticks"], d * (entry - liquidation))
        result["mae_cents"] = (result["mae_ticks"] + haircut) * TICK_CENTS + FEE_CENTS

        # Trigger at the displayed liquidation quote, without adding synthetic stress ticks.
        if result["trigger_s"] is None:
            hit = None
            if d * (liquidation - stop) <= 0:
                hit = "stop"
            elif d * (liquidation - pivot) >= 0:
                hit = "target"
            if hit is not None:
                result.update(trigger_s=s, trigger_reason=hit)
                if s + delay < release:
                    release = s + delay
                    reason = hit

        if s == release - delay:
            ref = liquidation
        if s == release:
            exit_price = liquidation - d * haircut
            gross = TICK_CENTS * d * (exit_price - entry)
            result.update(
                reason=reason,
                exit_s=s,
                exit=exit_price,
                gross_cents=gross,
                net=gross - FEE_CENTS,
                exit_slippage_ticks=d * (ref - exit_price),
            )
            return result
    raise ArithmeticError("No terminal disposition")
