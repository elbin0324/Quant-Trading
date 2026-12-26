"""Audit V19 boundary prices against receipt-ordered MES packets. No repricing of cash."""

from bisect import bisect_left, bisect_right
from collections import Counter
from operator import attrgetter

from .m19_fill import FEE_CENTS, HORIZON, TICK_CENTS
from .m20 import Packet

SECOND = 1_000_000
_BOUNDARY = attrgetter("s")


def _ref(index, packet):
    return dict(
        index=index,
        s=packet.s,
        us=packet.us,
        age=packet.age,
        receipt_us=packet.received_us,
        boundary_age_us=SECOND - packet.us,
        bid=packet.price,
        ask=packet.ask,
        bid_size=packet.size,
        ask_size=packet.ask_size,
    )


def _touch(quote, side, stop, pivot):
    if side * (quote - stop) <= 0:
        return "stop"
    if side * (quote - pivot) >= 0:
        return "target"
    return None


def _comparison(sample, touch, unknown):
    if sample and touch:
        if touch["index"] == sample["index"]:
            return "same"
        if touch["receipt_us"] == sample["receipt_us"]:
            return "tied"
        return "earlier" if touch["receipt_us"] < sample["receipt_us"] else "later"
    if unknown:
        return "unknown"
    if sample:
        return "sample_only"
    return "packet_only" if touch else "none"


def _tied_prices(packets, ref, side):
    """Include the selected quote and subsequent fresh MES rows at this receipt."""
    for i in range(ref["index"], len(packets)):
        packet = packets[i]
        if packet.received_us != ref["receipt_us"]:
            break
        if packet.symbol == "MES" and packet.fresh:
            yield packet.ask if side == "ask" else packet.price


def _check_samples(row, stop, delay, packets, last):
    """Independently derive sampled barrier, release, fill prices and adverse excursion."""
    fill = row["fill"]
    entry, exit_s, missing = fill["entry_s"], fill["exit_s"], fill["missing_s"]
    side, pivot, deadline = row["d"], row["pivot"], row["s"] + HORIZON
    end = missing - 1 if missing is not None else exit_s
    if not entry - int(missing is not None) <= end <= deadline:
        raise ValueError("Invalid exposure window")
    haircut = int(delay == 12)
    trigger = reason = price = mae = None
    for s in range(entry, end + 1):
        if s not in last:
            raise ValueError("Published position crosses a missing MES observation")
        p = packets[last[s]]
        liquidation = p.price if side == 1 else p.ask
        if s == entry:
            price = (p.ask if side == 1 else p.price) + side * haircut
            mae = 0
        mae = max(mae, side * (price - liquidation))
        if trigger is None and (hit := _touch(liquidation, side, stop, pivot)):
            trigger, reason = s, hit
    if (trigger, reason) != (fill["trigger_s"], fill["trigger_reason"]):
        raise ValueError("Packets do not reproduce the sampled trigger")
    cents = (mae + haircut) * TICK_CENTS + FEE_CENTS if mae is not None else None
    if (price, mae, cents) != (fill["entry"], fill["mae_ticks"], fill["mae_cents"]):
        raise ValueError("Packets do not reproduce entry or sampled adverse excursion")
    release, cause = deadline, "time"
    if trigger is not None and trigger + delay < deadline:
        release, cause = trigger + delay, reason
    if missing is not None:
        if missing > release or fill["exit"] is not None:
            raise ValueError("Unpriced exposure disagrees with the release clock")
    elif (exit_s, fill["reason"], fill["exit"]) != (release, cause, liquidation - side * haircut):
        raise ValueError("Packet or trigger does not reproduce the published exit")


def _first_after(samples, entry, exit_s, side, ref, missing_cause, gap, packets):
    """Compare quotes at unchanged arrival clocks, never across an unobserved interval."""
    after = dict(
        entry=None,
        exit=None,
        entry_wire_before_arrival=None,
        exit_wire_before_arrival=None,
        entry_price_tie=None,
        exit_price_tie=None,
        adverse_ticks_range=None,
        entry_adverse_ticks=None,
        exit_adverse_ticks=None,
        adverse_ticks=None,
        missing_cause=None,
    )
    if gap:
        after["missing_cause"] = gap["missing_cause"]
        return after
    opening, closing = ("ask", "bid") if side == 1 else ("bid", "ask")
    after["entry"] = ref(entry + 1)
    after["exit"] = ref(exit_s + 1)
    # A receipt strictly after arrival can carry an earlier whole-second
    # broker stamp. A same-second stamp proves no finer timing.
    after["entry_wire_before_arrival"] = after["entry"]["s"] - after["entry"]["age"] < entry
    entry_costs = [
        side * (price - samples["entry"][opening])
        for price in _tied_prices(packets, after["entry"], opening)
    ]
    after["entry_adverse_ticks"] = entry_costs[0]
    after["entry_price_tie"] = min(entry_costs) != max(entry_costs)
    if after["exit"] is None:
        after["missing_cause"] = missing_cause(exit_s + 1)
    else:
        after["exit_wire_before_arrival"] = after["exit"]["s"] - after["exit"]["age"] < exit_s
        exit_costs = [
            side * (samples["exit"][closing] - price)
            for price in _tied_prices(packets, after["exit"], closing)
        ]
        after["exit_adverse_ticks"] = exit_costs[0]
        after["exit_price_tie"] = min(exit_costs) != max(exit_costs)
        after["adverse_ticks"] = after["entry_adverse_ticks"] + after["exit_adverse_ticks"]
        after["adverse_ticks_range"] = [
            min(entry_costs) + min(exit_costs),
            max(entry_costs) + max(exit_costs),
        ]
    return after


def _audit_order(row, signal, delay, arms, packets, last_s):
    """Scan from decision to settlement. On quote loss stop at the first unknown frame."""
    fill = row["fill"]
    decision = row["decision_s"]
    entry, exit_s, missing = fill["entry_s"], fill["exit_s"], fill["missing_s"]
    unknown = missing is not None
    if unknown != (exit_s is None) or unknown != (fill["reason"] == "unknown"):
        raise ValueError("Inconsistent settlement or missing quote")
    if entry != decision + delay:
        raise ValueError("Inconsistent entry clock")
    # Boundary s samples [(s-1) seconds, s seconds). An order arriving at s
    # could first observe a subsequent quote in the interval ending at s+1.
    final = missing if unknown else exit_s + 1
    side, pivot, stop = row["d"], row["pivot"], signal["stop"]
    closing = "bid" if side == 1 else "ask"
    first, last, stale = {}, {}, set()
    packet_touch = worst = None
    left = bisect_left(packets, decision, key=_BOUNDARY)
    right = bisect_right(packets, min(final, last_s), key=_BOUNDARY)
    for index in range(left, right):
        p = packets[index]
        if p.symbol != "MES":
            continue
        if not p.fresh:
            stale.add(p.s)
            continue
        if not 0 < p.price < p.ask or min(p.size, p.ask_size) <= 0:
            raise ValueError("Invalid MES book")
        first.setdefault(p.s, index)
        last[p.s] = index
        # Exclude every quote preceding nominal entry, even the one used
        # for V19's arrival trigger. Never observe beyond the priced prefix.
        if not entry < p.s <= (missing - 1 if unknown else exit_s):
            continue
        liquidation = p.price if side == 1 else p.ask
        if worst is None or side * (liquidation - worst[closing]) < 0:
            worst = _ref(index, p)
        if packet_touch is None and (hit := _touch(liquidation, side, stop, pivot)):
            packet_touch = dict(**_ref(index, p), reason=hit)

    def ref(lookup, s):
        i = lookup.get(s)
        return _ref(i, packets[i]) if i is not None else None

    def missing_cause(s):
        if s in stale:
            return "stale_only"
        return "capture_end" if s > last_s else "absent_unverified"

    # Distinguish a missing transit second (V19 stays committed and may
    # settle) from an unpriced position (V19 locks on first quote loss).
    transit_gaps = [s for s in range(decision + 1, entry) if s not in last]
    gap = None
    if transit_gaps:
        s = transit_gaps[0]
        gap = dict(s=s, phase="in_transit", missing_cause=missing_cause(s))
    if unknown and gap is None:
        phase = "entry" if missing == entry else "exposed"
        gap = dict(s=missing, phase=phase, missing_cause=missing_cause(missing))
    if decision not in last or missing in last:
        raise ValueError("Packet availability disagrees with the decision or missing quote")
    _check_samples(row, stop, delay, packets, last)
    trigger = fill["trigger_s"]
    reason = fill["trigger_reason"]
    samples = dict(
        decision=ref(last, decision),
        entry=ref(last, entry),
        trigger=ref(last, trigger),
        exit=ref(last, exit_s),
    )
    sample = samples["trigger"]
    comparison = _comparison(sample, packet_touch, unknown)
    changed = packet_touch["reason"] != reason if sample and packet_touch else None
    vanished = opposing = None
    if packet_touch:
        close = ref(last, packet_touch["s"])[closing]
        vanished = _touch(close, side, stop, pivot) != packet_touch["reason"]
        other = "stop" if packet_touch["reason"] == "target" else "target"
        opposing = any(
            _touch(price, side, stop, pivot) == other
            for price in _tied_prices(packets, packet_touch, closing)
        )
    after = _first_after(
        samples, entry, exit_s, side, lambda s: ref(first, s), missing_cause, gap, packets
    )
    return dict(
        day=row["day"],
        s=row["s"],
        d=side,
        delay=delay,
        arms=arms,
        pivot=pivot,
        stop=stop,
        decision_s=decision,
        entry_s=entry,
        exit_s=exit_s,
        sampled_trigger_reason=reason,
        sampled_reason=fill["reason"],
        samples=samples,
        prearrival_trigger=trigger == entry,
        packet_touch=packet_touch,
        comparison=comparison,
        changed_barrier=changed,
        vanished_by_close=vanished,
        opposing_touch_tie=opposing,
        worst_liquidation=worst,
        transit_gap_count=len(transit_gaps),
        first_gap=gap,
        unknown=unknown,
        missing_s=missing,
        missing_cause=missing_cause(missing) if unknown else None,
        first_after=after,
    )


def _summary(rows):
    paired = [r["first_after"] for r in rows if r["first_after"]["adverse_ticks"] is not None]
    return dict(
        orders=len(rows),
        unknown=sum(r["unknown"] for r in rows),
        gaps_in_transit=sum(r["transit_gap_count"] > 0 for r in rows),
        prearrival_triggers=sum(r["prearrival_trigger"] for r in rows),
        changed_barrier=sum(r["changed_barrier"] is True for r in rows),
        vanished_by_close=sum(r["vanished_by_close"] is True for r in rows),
        opposing_touch_ties=sum(r["opposing_touch_tie"] is True for r in rows),
        comparisons=dict(Counter(r["comparison"] for r in rows)),
        after_pairs=len(paired),
        after_tied_prices=sum(r["entry_price_tie"] or r["exit_price_tie"] for r in paired),
        after_prior_wire=sum(
            r["entry_wire_before_arrival"] or r["exit_wire_before_arrival"] for r in paired
        ),
        after_worse=sum(r["adverse_ticks"] > 0 for r in paired),
        after_better=sum(r["adverse_ticks"] < 0 for r in paired),
    )


def audit(report: dict, packets: dict[str, list[Packet]], *, coverage=None) -> dict:
    """Inspect each distinct submitted V19 order once per delay. No new fills or account."""
    orders = []
    summary = {}
    for key in ("6", "12"):
        group = report["results"][key]
        rows = []
        paired = (group[name]["ledger"] for name in ("control", "challenger"))
        for i, (event, a, b) in enumerate(zip(report["events"], *paired, strict=True)):
            arms = [
                name
                for name, order in (("control", a), ("challenger", b))
                if order["status"] == "sent"
            ]
            if not arms:
                continue
            if len(arms) == 2 and a["fill"] != b["fill"]:
                raise ValueError("Shared orders must have identical fills")
            row = a if a["status"] == "sent" else b
            if any(row[k] != v for k, v in event["watch"].items()):
                raise ValueError("Execution ledger and watches disagree")
            day = row["day"]
            last_s = report["coverage"][day]["last_s"]
            if coverage is not None:
                # A subsequent recording cannot complete an earlier missing leg.
                segments = coverage["days"][day]["segments"]
                (last_s,) = (
                    s["last_s"]
                    for s in segments
                    if s["first_s"] <= row["decision_s"] <= s["last_s"]
                )
            order = _audit_order(row, event["signal"], int(key), arms, packets[day], last_s)
            rows.append(dict(event=i, **order))
        summary[key] = _summary(rows)
        orders.extend(rows)
    return dict(
        policy=(
            "Boundary prices unchanged. First fresh MES quote in the following second "
            "at each fixed arrival, without gaps. Positive tick differences are adverse. "
            "No cash repricing."
        ),
        summary=summary,
        orders=orders,
    )
