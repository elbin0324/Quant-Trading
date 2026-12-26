"""Causal provenance and packet checks for the unchanged V19 contact and recovery."""

from bisect import bisect_left
from dataclasses import asdict
from operator import attrgetter

import numpy as np

from . import m12_swing, m13_signal
from .m19 import Frame, Watch
from .m19_context import describe
from .m19_signal import HORIZON, LAST_OFFSET, decide
from .m19_stream import watches
from .m20 import Packet


def _formations(day, frames, detected):
    """Recover the exact V13 origins, extrema and widths behind V19's filtered visits."""
    wanted = {(w.s, w.d) for w in detected}
    ticks = [(f.s, f.es) for f in frames if f.es is not None]
    t, price = np.asarray(ticks, dtype=np.int64).T
    start, _, atr = m12_swing._history(day, t, price / 4)
    formations = {}
    for i, d, base, pivot, height, band in m13_signal._contacts(price / 4, start, atr):
        key = (int(t[i]), int(d))
        if key not in wanted:
            continue
        # A swing becomes knowable at the first sufficient retreat, not at its extreme.
        retreat = d * (price[pivot:i] - price[pivot])
        hits = np.flatnonzero(retreat <= -int(4 * height))
        if not len(hits) or not base < pivot < i or key in formations:
            raise ValueError("Invalid level formation for a V19 visit")
        confirm = pivot + int(hits[0])
        turn = pivot + int(np.argmin(retreat))
        formations[key] = dict(
            origin_s=int(t[base]),
            origin_price=int(price[base]),
            pivot_s=int(t[pivot]),
            pivot_age_s=int(t[i] - t[pivot]),
            confirm_s=int(t[confirm]),
            turn_s=int(t[turn]),
            turn_price=int(price[turn]),
            height_ticks=int(4 * height),
            band_ticks=int(4 * band),
            missing_since_origin=int(t[i] - t[base] - (i - base)),
            missing_since_pivot=int(t[i] - t[pivot] - (i - pivot)),
            missing_since_confirm=int(t[i] - t[confirm] - (i - confirm)),
        )
    return formations


def _availability(w, frames, formation, context):
    """Attribute *all* earlier completed responses in the original contiguous lookback."""
    prior = context["previous_response"]
    end = w.s - frames[0].s
    start = None
    previous = None
    episodes = []
    for f in frames[end - prior["observed_seconds"] : end]:
        q = w.d * (f.es - w.pivot)
        if start is None:
            if previous is not None and previous < -prior["radius_ticks"] <= q:
                start = f.s
        elif q <= -w.b:
            episodes.append((start, f.s))
            start = None
        previous = q
    last = prior["last"]
    if len(episodes) != prior["completed"] or (
        episodes and episodes[-1] != (last["first_s"], last["last_s"])
    ):
        raise ValueError("Prior response count or clock differs from V19")
    origin, pivot, confirm = (formation[k] for k in ("origin_s", "pivot_s", "confirm_s"))
    short = context["short_bar"]
    reaction = context["reaction"]
    return dict(
        asof_s=context["asof_s"],
        reference=context["reference"],
        short_bar=short is not None,
        baseline_bar=context["baseline_bar"] is not None,
        volume_ratio=short is not None and short["volume_vs_previous_five"] is not None,
        sma_5m=context["averages"]["sma_5m"]["price"] is not None,
        sma_15m=context["averages"]["sma_15m"]["price"] is not None,
        prior_range=prior["observed_seconds"] >= 900,
        depth_change=reaction is not None and reaction["signed_depth_change"] is not None,
        previous=dict(
            observed_seconds=prior["observed_seconds"],
            completed=len(episodes),
            same_radius=prior["radius_ticks"] == formation["band_ticks"],
            pivot_in_lookback=w.s - prior["observed_seconds"] <= pivot,
            includes_pivot=any(a <= pivot <= b for a, b in episodes),
            last_includes_pivot=bool(episodes and episodes[-1][0] <= pivot <= episodes[-1][1]),
            before_origin=sum(b < origin for a, b in episodes),
            overlaps_formation=sum(a <= confirm and b >= origin for a, b in episodes),
            after_confirmation=sum(a > confirm for a, b in episodes),
        ),
    )


def _location(i, p):
    loc = dict(
        index=i,
        s=p.s,
        us=p.us,
        age=p.age,
        receipt_us=p.received_us,
        boundary_age_us=1_000_000 - p.us,
    )
    if p.symbol == "ES":
        return dict(loc, price=p.price, size=p.size)
    return dict(loc, bid=p.price, ask=p.ask, bid_size=p.size, ask_size=p.ask_size)


def _batch(packets, i, frame):
    """Require the same final trades, quantities and quotes on every examined boundary."""
    trades, book, stale = [], None, {"ES": 0, "MES": 0}
    volume = 0
    while i < len(packets) and packets[i].s == frame.s:
        p = packets[i]
        if not p.fresh:
            stale[p.symbol] += 1
        elif p.symbol == "ES":
            trades.append((i, p))
            volume += p.size
        else:
            book = i, p
        i += 1
    price = trades[-1][1].price if trades else None
    quote = (None, None, 0, 0)
    if book:
        p = book[1]
        quote = p.price, p.ask, p.size, p.ask_size
    if Frame(frame.s, price, volume, *quote) != frame:
        raise ValueError("Packet and V19 frame disagree")
    return i, trades, book, stale


def _boundary(w, price):
    distance = w.d * (price - w.pivot)
    if distance >= w.b:
        return "favorable"
    if distance <= -w.b:
        return "adverse"
    return None


def _trace(w, signal, frames, packets, last_s):
    """Stop at the first terminal close. Never let a hidden packet reschedule a decision."""
    start = w.s - frames[0].s
    i = bisect_left(packets, w.s, key=attrgetter("s"))
    recovery = w.pivot - w.d * (w.b - (w.b + 3) // 4)
    adverse = decision = terminal = boundary = None
    missing = side = cause = None
    contact = contact_touch = first_touch = first_recovery = None
    raw_reversal = None
    hidden = {}
    boundary_es = decision_es = decision_mes = None
    worst_close = worst_print = None
    stale_es = 0
    for offset in range(LAST_OFFSET + 1):
        s = w.s + offset
        if s > last_s:
            missing, side, cause = s, "ES", "capture_end"
            break
        f = frames[start + offset]
        i, trades, book, stale = _batch(packets, i, f)
        stale_es += stale["ES"]
        if not trades:
            terminal = missing = s
            side = "ES"
            cause = "stale_only" if stale[side] else "absent_unverified"
            break
        # The raw diagnostic starts at the first print through either boundary.
        # It can resolve inside a tied ES batch. Such file order is not a trade clock.
        if offset and raw_reversal is None:
            for j, p in trades:
                if first_touch is None:
                    if hit := _boundary(w, p.price):
                        first_touch = dict(
                            **_location(j, p), side=hit, vanished=_boundary(w, f.es) != hit
                        )
                elif first_touch["side"] == "favorable":
                    break
                elif w.d * (p.price - recovery) >= 0:
                    raw_reversal = dict(
                        **_location(j, p),
                        same_second=first_touch["s"] == s,
                        tied_receipt=first_touch["receipt_us"] == p.received_us,
                    )
                    break
        if adverse is None:
            # The contact interval elapsed before the watch existed. Report it separately.
            at_close = _boundary(w, f.es)
            for j, p in trades:
                hit = _boundary(w, p.price)
                if hit is None:
                    continue
                if not offset:
                    if contact_touch is None:
                        contact_touch = dict(**_location(j, p), side=hit, vanished=True)
                    continue
                if at_close != hit and hit not in hidden:
                    hidden[hit] = _location(j, p)
            if not offset:
                contact = _location(*trades[-1])
                continue
            boundary = at_close
            if boundary is None:
                continue
            boundary_es = _location(*trades[-1])
            if boundary == "favorable":
                terminal = s
                break
            adverse = s

        # Compare extrema on identical whole intervals, including the adverse close.
        if worst_close is None or w.d * (f.es - worst_close) < 0:
            worst_close = f.es
        for j, p in trades:
            if worst_print is None or w.d * (p.price - worst_print["price"]) < 0:
                worst_print = _location(j, p)
            if s > adverse and first_recovery is None and w.d * (p.price - recovery) >= 0:
                first_recovery = dict(**_location(j, p), vanished=w.d * (f.es - recovery) < 0)
        if s > adverse and w.d * (f.es - recovery) >= 0:
            terminal = decision = s
            decision_es = _location(*trades[-1])
            if book:
                decision_mes = _location(*book)
            else:
                missing, side = s, "MES"
                cause = "stale_only" if stale[side] else "absent_unverified"
            break
    else:
        terminal = w.s + LAST_OFFSET

    if (
        signal.adverse_s != adverse
        or signal.decision_s != decision
        or (signal.status == "missing") != (missing is not None)
        or (signal.status == "favorable") != (boundary == "favorable")
        or (signal.status == "expired")
        != (missing is None and decision is None and boundary != "favorable")
    ):
        raise ValueError("Packet timeline contradicts V19 signal")
    return dict(
        status=signal.status,
        adverse_s=adverse,
        decision_s=decision,
        terminal_s=terminal,
        first_missing_s=missing,
        missing_side=side,
        missing_cause=cause,
        packet_path=dict(
            contact=contact,
            contact_touch=contact_touch,
            boundary=boundary,
            boundary_es=boundary_es,
            first_touch=first_touch,
            raw_reversal=raw_reversal,
            hidden_boundaries=hidden,
            first_recovery=first_recovery,
            decision_es=decision_es,
            decision_mes=decision_mes,
            decision_skew_us=decision_mes["receipt_us"] - decision_es["receipt_us"]
            if decision_mes
            else None,
            decision_slack_us=min(decision_mes["boundary_age_us"], decision_es["boundary_age_us"])
            if decision_mes
            else None,
            stale_es_packets=stale_es,
            worst_close=worst_close,
            worst_print=worst_print,
            extra_adverse_ticks=w.d * (worst_close - worst_print["price"]) if worst_print else None,
        ),
    )


def journal(
    day: str,
    frames: list[Frame],
    packets: list[Packet],
    events: list[dict],
    *,
    segments: list[dict] | None = None,
) -> list[dict]:
    """Verify and annotate every contact on one day, including overlaps and interrupted paths."""
    detected = sorted(watches(day, frames), key=lambda w: (w.s, w.d)) if frames else []
    if [asdict(w) for w in detected] != [event["watch"] for event in events]:
        raise ValueError("Missing, misordered or inconsistent V19 watches")
    if not detected:
        return []
    formations = _formations(day, frames, detected)
    if segments is None:
        segments = [dict(first_s=frames[0].s, last_s=frames[-1].s)]
    owner: Watch | None = None
    rows = []
    for w, event in zip(detected, events, strict=True):
        reserved = owner is None or w.s >= owner.s + HORIZON
        if reserved:
            owner = w
        # A later restart cannot turn a censored watch into an observed empty second.
        ends = [seg["last_s"] for seg in segments if seg["first_s"] <= w.s <= seg["last_s"]]
        if len(ends) != 1 or ends[0] > frames[-1].s:
            raise ValueError("Contact must belong to exactly one recorded segment")
        formation = formations[w.s, w.d]
        signal = decide(w, frames)
        context = describe(w, signal, frames)
        if event["signal"] != asdict(signal) or event["context"] != context:
            raise ValueError("Decision or context changed from V19")
        rows.append(
            dict(
                **asdict(w),
                reserved=reserved,
                reserved_until_s=owner.s + HORIZON,
                owner_s=owner.s,
                owner_d=owner.d,
                formation=formation,
                availability=_availability(w, frames, formation, context),
                **_trace(w, signal, frames, packets, ends[0]),
            )
        )
    return rows
