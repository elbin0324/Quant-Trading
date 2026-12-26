"""Audit the V23 rule with recorded marks. All movements are signed for the traded side."""

from bisect import bisect_left
from statistics import median

import pandas as pd

from .m21_traces import readback

DELAYS = {6: 372, 12: 622}
HOLD = 1800
TRIGGERS = ("stop", "trail", "target")
REASONS = (*TRIGGERS, "time", "gap", "unresolved")


def _require(test, message):
    if not test:
        raise ValueError("V23 execution audit: " + message)


def _integer(x):
    if pd.isna(x):
        return None
    _require(int(x) == x, "noninteger clock, tick or cent")
    return int(x)


def _series(values):
    x = [i for i in values if i is not None]
    return dict(
        n=len(x),
        total=sum(x) if x else None,
        median=median(x) if x else None,
        low=min(x, default=None),
        high=max(x, default=None),
        negative=sum(i < 0 for i in x),
        positive=sum(i > 0 for i in x),
    )


def _trace(event, trace):
    day, start, offsets, changes = trace
    _require(
        (day, start) == (event.date, event.s)
        and len(offsets) == len(changes)
        and all(type(i) is int for i in offsets + changes)
        and all(x < y for x, y in zip(offsets, offsets[1:])),
        "trace key or samples",
    )
    t = [start + x for x in offsets]
    prices = dict(zip(t, (int(event.mark) + x for x in changes)))
    _require(
        event.d in (-1, 1)
        and event.rule in (-1, 1)
        and event.r >= 12
        and event.band >= 2
        and prices.get(start) == event.mark
        and prices.get(event.sweep_s) == event.sweep_mark
        and 60 <= start - event.sweep_s <= 69
        and t[bisect_left(t, event.sweep_s + 60)] == start
        and event.d * (event.sweep_mark - event.level_tick) >= event.band
        and event.rule * (event.mark - event.level_tick) >= event.band,
        "sweep, confirmation or direction differs",
    )
    return t, prices


def _continuous(t, prices, p, risk):
    """Walk one print at a time. Check the first eligible trigger and irrevocable sale."""
    s, side, lag = int(p.s), int(p.side), int(p.delay)
    e = bisect_left(t, s + lag)
    _require(e < len(t) and t[e] == p.entry_s, "entry does not use first arrival")
    due, reason, trigger, touch = s + HOLD, "time", None, None
    peak, floor = 0, -risk
    for j in range(e + 1, len(t)):
        at = t[j]
        if at >= due:
            _require(
                at == p.trail_exit_s
                and due == p.trail_due_s
                and reason == p.trail_reason
                and floor == p.trail_floor
                and touch == _integer(p.touch_s)
                and trigger == _integer(p.trail_trigger_s),
                "runner state, barrier clock or delayed sale differs",
            )
            i = bisect_left(t, s)
            _require(
                all(t[k] - t[k - 1] <= 10 for k in range(i + 1, j + 1)),
                "unreported observation gap",
            )
            return
        if trigger is not None:
            continue
        gain = side * (prices[at] - prices[t[e]])
        if touch is None and gain >= risk and at + lag < due:
            touch = at
        if touch is not None:
            peak = max(peak, gain)
            floor = peak - (3 * risk + 3) // 4
        if gain <= floor:
            signal = "stop" if touch is None else "trail"
        elif gain >= risk * (2 if touch is None else 3):
            signal = "target"
        else:
            continue
        trigger = at
        if at + lag < due:
            due, reason = at + lag, signal
    raise ValueError("V23 execution audit: trace ends before reported exit")


def _measure(t, prices, event, p, sent):
    s, side, risk = int(event.s), int(event.rule), int(event.r)
    lag, reason = int(p.delay), p.trail_reason
    _require(reason in REASONS and lag in DELAYS, "unknown settlement")
    entry_s, entry = _integer(p.entry_s), _integer(p.entry)
    exit_s, exit_price = _integer(p.trail_exit_s), _integer(p.trail_exit)
    gross, net = _integer(p.trail_gross), _integer(p.trail_net)
    _require(
        (entry_s is None) == (entry is None)
        and (entry is None or (entry_s >= s + lag and prices.get(entry_s) == entry))
        and bool(p.trail_gap) == (reason in ("gap", "unresolved"))
        and (not p.entry_gap or p.trail_gap),
        "entry mark or interruption differs",
    )
    if reason == "unresolved":
        _require(exit_s is exit_price is gross is net is None, "unpriced outcome has cash")
    else:
        _require(
            entry is not None
            and exit_s is not None
            and exit_s >= entry_s
            and prices.get(exit_s) == exit_price
            and exit_s >= p.trail_due_s
            and gross == 125 * side * (exit_price - entry)
            and net == gross - DELAYS[lag],
            "exit mark, price or cash differs",
        )
    if not p.trail_gap:
        _continuous(t, prices, p, risk)
    if sent is not None:
        _require(
            sent.side == side
            and sent.runner == "trail"
            and sent.qty == 1
            and sent.early_qty == 0
            and sent.r == risk
            and sent.reason == reason
            and _integer(sent.entry_s) == entry_s
            and _integer(sent.entry) == entry
            and _integer(sent.exit_s) == exit_s
            and _integer(sent.exit) == exit_price
            and _integer(sent.touch_s) == _integer(p.touch_s)
            and _integer(sent.trigger_s) == _integer(p.trail_trigger_s)
            and _integer(sent.due_s) == _integer(p.trail_due_s)
            and _integer(sent.gross_cents) == gross
            and _integer(sent.net_cents) == net,
            "primary ledger differs",
        )
    row = dict(
        key=(event.date, s),
        funded=sent is not None,
        reason=reason,
        gross=gross,
        net=net,
        gap=bool(p.trail_gap),
        touch=_integer(p.touch_s),
        entry_s=None if entry is None else entry_s - s,
        entry_move=None if entry is None else side * (entry - int(event.mark)),
        exit_move=None if exit_s is None else side * (exit_price - int(event.mark)),
        beyond_r=gross is not None and gross < -125 * risk,
    )
    if reason in TRIGGERS:
        at = int(p.trail_trigger_s)
        threshold = 3 * risk if reason == "target" else int(p.trail_floor)
        observed = side * (prices[at] - entry)
        row.update(
            threshold=threshold,
            overshoot=observed - threshold,
            transit=side * (exit_price - prices[at]),
            seconds=exit_s - at,
        )
        _require(
            (threshold + row["overshoot"] + row["transit"]) * 125 == gross,
            "trigger and transit fail to reconcile",
        )
    return row


def _summary(rows):
    settled = [r for r in rows if r["net"] is not None]
    result = dict(
        n=len(rows),
        priced=len(settled),
        gaps=sum(r["gap"] for r in rows),
        actionable=sum(r["touch"] is not None for r in rows),
        loss_over_r=sum(r["beyond_r"] for r in settled),
        entry_seconds=_series(r["entry_s"] for r in rows),
        decision_to_entry_ticks=_series(r["entry_move"] for r in rows),
        by_reason={},
    )
    for reason in REASONS:
        group = [r for r in rows if r["reason"] == reason]
        counts = dict(n=len(group))
        if reason != "unresolved":
            counts.update(
                gross_cents=sum(r["gross"] for r in group),
                net_cents=sum(r["net"] for r in group),
                nonpositive_net=sum(r["net"] <= 0 for r in group),
                loss_over_r=sum(r["beyond_r"] for r in group),
            )
        if reason in TRIGGERS:
            counts.update(
                threshold_ticks=_series(r["threshold"] for r in group),
                observation_overshoot_ticks=_series(r["overshoot"] for r in group),
                trigger_to_exit_ticks=_series(r["transit"] for r in group),
                trigger_to_exit_seconds=_series(r["seconds"] for r in group),
                below_threshold=sum(r["overshoot"] + r["transit"] < 0 for r in group),
            )
        result["by_reason"][reason] = counts
    return result


def _paired(ordinary, stress):
    books = [{r["key"]: r for r in rows if r["funded"]} for rows in (ordinary, stress)]
    a, b = books
    keys = a.keys() & b.keys()
    paired = [(a[k], b[k]) for k in keys if a[k]["net"] is not None and b[k]["net"] is not None]
    entry = sum((x["entry_move"] - y["entry_move"]) * 125 for x, y in paired)
    exit_change = sum((y["exit_move"] - x["exit_move"]) * 125 for x, y in paired)
    fees = (DELAYS[6] - DELAYS[12]) * len(paired)
    net = sum(y["net"] - x["net"] for x, y in paired)
    _require(entry + exit_change + fees == net, "paired decomposition differs")
    return dict(
        shared=len(keys),
        priced=len(paired),
        ordinary_only=len(a) - len(keys),
        stress_only=len(b) - len(keys),
        reason_changed=sum(x["reason"] != y["reason"] for x, y in paired),
        touch_changed=sum(x["touch"] != y["touch"] for x, y in paired),
        interrupted=sum(x["gap"] or y["gap"] for x, y in paired),
        entry_effect_cents=entry if paired else None,
        exit_effect_cents=exit_change if paired else None,
        fee_effect_cents=fees if paired else None,
        net_change_cents=net if paired else None,
    )


def audit(events, paths, ledger, traces):
    """Summarize all proposed rule paths, then only the primary funded one-unit book."""
    key = ["date", "s"]
    book = ledger.loc[ledger.policy.eq("full_dynamic")]
    _require(
        not events.duplicated(key).any()
        and not paths.duplicated(key + ["side", "delay"]).any()
        and len(paths) == 4 * len(events)
        and len(book) == 2 * len(events)
        and not book.duplicated(key + ["scenario"]).any(),
        "incomplete or duplicate keys",
    )
    p = {(r.date, r.s, r.side, r.delay): r for r in paths.itertuples(index=False)}
    b = {(r.date, r.s, r.scenario): r for r in book.itertuples(index=False)}
    rows = {lag: [] for lag in DELAYS}
    confirmation = {"follow": [], "fade": []}
    elapsed = []
    ordered = events.sort_values(key).itertuples(index=False)
    for event, trace in zip(ordered, readback(traces), strict=True):
        t, prices = _trace(event, trace)
        move = int(event.rule * (event.mark - event.sweep_mark))
        confirmation["follow" if event.rule == event.d else "fade"].append(move)
        elapsed.append(int(event.s - event.sweep_s))
        for lag in DELAYS:
            idx = (event.date, event.s)
            order = b.get((*idx, lag))
            _require(order is not None and order.side == event.rule, "missing approval")
            _require(all((*idx, side, lag) in p for side in (-1, 1)), "missing path")
            r = p[*idx, event.rule, lag]
            sent = order if order.status == "sent" else None
            rows[lag].append(_measure(t, prices, event, r, sent))
    return dict(
        scope="Observed ES proxies. Positive ticks favor the prescribed side. Only entry to exit earns cash.",
        confirmation_seconds=_series(elapsed),
        sweep_to_decision_ticks={k: _series(v) for k, v in confirmation.items()},
        proposals={str(k): _summary(v) for k, v in rows.items()},
        funded={str(k): _summary([r for r in v if r["funded"]]) for k, v in rows.items()},
        paired_funded_stress_minus_ordinary=_paired(rows[6], rows[12]),
    )
