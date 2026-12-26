"""Decision-time ES Last and MES book diagnostics. These never authorize an order."""

from collections.abc import Sequence

from .m19 import Frame, Signal, Watch


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _bar(block, d, pivot):
    if not block:
        return None
    prices = [f.es for f in block]
    high, low = max(prices), min(prices)
    opening, close = prices[0], prices[-1]
    far = high if d == 1 else low
    return dict(
        first_s=block[0].s,
        last_s=block[-1].s,
        open=opening,
        high=high,
        low=low,
        close=close,
        range_ticks=high - low,
        signed_body_ticks=d * (close - opening),
        upper_wick_ticks=high - max(opening, close),
        lower_wick_ticks=min(opening, close) - low,
        close_location=_ratio(close - low, high - low),
        signed_close_vs_pivot_ticks=d * (close - pivot),
        crossed_and_closed_inside=d * (far - pivot) > 0 and d * (close - pivot) < 0,
        volume=sum(f.volume for f in block) if all(f.volume > 0 for f in block) else None,
    )


def _previous(watch, prior, radius):
    """Scan only complete older approaches and retreats in the observed prefix."""
    start = None
    count = 0
    last = None
    d, pivot = watch.d, watch.pivot
    for i, f in enumerate(prior):
        q = d * (f.es - pivot)
        if start is None:
            if i and q >= -radius and d * (prior[i - 1].es - pivot) < -radius:
                start = i
        elif q <= -watch.b:
            count += 1
            last = _bar(prior[start : i + 1], d, pivot)
            peak = last["high"] if d == 1 else last["low"]
            last["max_through_ticks"] = max(0, d * (peak - pivot))
            last["seconds_since_retreat"] = watch.s - f.s
            start = None
    return dict(observed_seconds=len(prior), radius_ticks=radius, completed=count, last=last)


def _references(trailing, prior, now, watch):
    d = watch.d
    averages = {}
    levels = {}
    for minutes in (5, 15):
        width = minutes * 60
        name = f"sma_{minutes}m"
        value = None
        if len(trailing) >= width:
            # A trailing minute ends at the current receipt boundary, then every 60s back.
            total = sum(trailing[-1 - j * 60].es for j in range(minutes))
            value = (total + minutes // 2) // minutes
            levels[name] = value
        averages[name] = dict(
            price=value, distance_ticks=d * (value - now) if value is not None else None
        )
    if len(prior) >= 900:
        history = [f.es for f in prior[-900:]]
        levels["prior_high"] = max(history)
        levels["prior_low"] = min(history)
    references = []
    for name, price in sorted(levels.items(), key=lambda kv: (abs(kv[1] - now), kv[0])):
        distance = d * (price - now)
        references.append(
            dict(
                name=name,
                price=price,
                distance_ticks=distance,
                between=0 < distance < d * (watch.pivot - now),
            )
        )
    return averages, references


def _book(watch, frame, radius):
    if frame.bid is None or frame.ask is None:
        return None
    d = watch.d
    entry, liquidation = (frame.ask, frame.bid) if d == 1 else (frame.bid, frame.ask)
    imbalance = None
    if frame.bid_size > 0 and frame.ask_size > 0:
        imbalance = d * (frame.bid_size - frame.ask_size) / (frame.bid_size + frame.ask_size)
    width = frame.ask - frame.bid
    return dict(
        bid=frame.bid,
        ask=frame.ask,
        width_ticks=width,
        bid_size=frame.bid_size or None,
        ask_size=frame.ask_size or None,
        signed_depth_imbalance=imbalance,
        entry_room_ticks=d * (watch.pivot - entry),
        liquidation_from_adverse_ticks=d * (liquidation - watch.pivot) + watch.b,
        room_after_confirmation_ticks=watch.b - radius - width,
    )


def describe(watch: Watch, signal: Signal, frames: Sequence[Frame]) -> dict:
    """Use trailing consecutive fresh ES seconds, cut at the first recovery or original visit."""
    decision = signal.decision_s
    at = decision if decision is not None else watch.s
    if not frames or not watch.s <= at < watch.s + 576 or watch.d not in (-1, 1) or watch.b < 1:
        raise ValueError("Expected a valid observed watch and decision")
    end = at - frames[0].s
    if not 0 <= end < len(frames) or frames[end].s != at:
        raise ValueError("Missing decision clock")
    # At most 30 minutes before contact and the observed decision path.
    reverse = []
    for i in range(end, max(-1, watch.s - frames[0].s - 1801), -1):
        f = frames[i]
        if f.s != at - (end - i) or f.es is None:
            break
        reverse.append(f)
    current = at - watch.s + 1
    if len(reverse) < current:
        raise ValueError("A decision requires uninterrupted ES observations from first contact")
    tape = reverse[::-1]
    prior = tape[:-current]
    d, pivot = watch.d, watch.pivot
    radius = (watch.b + 3) // 4
    now = tape[-1]
    short = _bar(tape[-60:], d, pivot) if len(tape) >= 60 else None
    base = _bar(tape[-360:-60], d, pivot) if len(tape) >= 360 else None
    if short is not None:
        short["volume_vs_previous_five"] = None
        short["range_vs_previous_five"] = None
        short["range_overlap"] = None
    if base is not None:
        if base["volume"] and short["volume"]:
            short["volume_vs_previous_five"] = 5 * short["volume"] / base["volume"]
        blocks = [tape[-60 * (i + 2) : -60 * (i + 1)] for i in range(5)]
        span = sum(max(f.es for f in window) - min(f.es for f in window) for window in blocks)
        short["range_vs_previous_five"] = _ratio(5 * short["range_ticks"], span)
        overlap = min(short["high"], base["high"]) - max(short["low"], base["low"])
        short["range_overlap"] = _ratio(max(0, overlap), short["range_ticks"])
    averages, nearby = _references(tape, prior, now.es, watch)
    mes = _book(watch, now, radius)
    reaction = None
    if decision is not None:
        a = signal.adverse_s
        if a is None or not watch.s < a < decision:
            raise ValueError("A recovery must follow the adverse crossing")
        move = tape[-(decision - a + 1) :]
        barrier = pivot - d * watch.b
        extreme = min(move, key=lambda f: d * f.es)
        if d * (move[0].es - barrier) > 0 or d * (now.es - barrier) < radius:
            raise ValueError("Recovery is inconsistent with observed ES marks")
        past_book = _book(watch, move[0], radius)
        reaction = dict(
            adverse_s=a,
            adverse_price=move[0].es,
            extreme_s=extreme.s,
            extreme_price=extreme.es,
            overshoot_ticks=d * (barrier - extreme.es),
            recovery_seconds=decision - a,
            unearned_ticks=d * (now.es - move[0].es),
            rebound_ticks=d * (now.es - extreme.es),
            bar=_bar(move, d, pivot),
            signed_depth_change=None,
        )
        if mes and past_book:
            before = past_book["signed_depth_imbalance"]
            after = mes["signed_depth_imbalance"]
            if before is not None and after is not None:
                reaction["signed_depth_change"] = after - before
    return dict(
        asof_s=at,
        reference="decision" if decision is not None else "contact",
        direction=d,
        pivot_distance_ticks=d * (pivot - now.es),
        es=now.es,
        short_bar=short,
        baseline_bar=base,
        averages=averages,
        nearby=nearby,
        previous_response=_previous(watch, prior, radius),
        reaction=reaction,
        mes=mes,
    )
