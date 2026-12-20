"""Audit the frozen V19 paper ledgers. This module neither selects nor reprices orders."""

from collections import Counter

from .m19_account import DAY_LOSS, FLOOR, HORIZON, ORDER_RISK, START
from .m19_fill import DELAYS, FEE_CENTS, TICK_CENTS
from .m19_signal import ROOM

_ARMS = ("control", "challenger")
_COMPONENTS = (
    "prefill_mid_half_ticks",
    "postfill_mid_half_ticks",
    "spread_half_ticks",
    "stress_ticks",
    "fees_cents",
    "net_cents",
)


def _book(frames, s):
    """Require the exact recorded MES sides. Never substitute a neighboring second."""
    i = s - frames[0].s if frames else -1
    if i < 0 or i >= len(frames) or frames[i].s != s:
        raise ValueError("Missing quote clock")
    bid, ask = frames[i].bid, frames[i].ask
    if type(bid) is not int or type(ask) is not int or not 0 < bid < ask:
        raise ValueError("Missing or invalid quoted sides")
    return bid, ask


def _geometry(i, watch, signal, frames):
    d, b, pivot = watch["d"], watch["b"], watch["pivot"]
    bid, ask = _book(frames, signal["decision_s"])
    entry, liquidation = (ask, bid) if d == 1 else (bid, ask)
    z = (b + 3) // 4
    room = d * (pivot - entry)
    cap = b - z - (ask - bid)
    slack = cap - room
    es = frames[signal["decision_s"] - frames[0].s].es
    if es is None or d * (pivot - es) <= 0:
        raise ValueError("Missing ES recovery or pivot already reached")
    excess = d * (es - pivot) + b - z
    lag = d * (es - liquidation)
    if excess < 0 or excess - lag != slack:
        raise ArithmeticError("Inconsistent ES recovery and liquidation quote")
    ready = signal["status"] == "ready"
    if ready != (room >= ROOM) or signal["confirmed"] != (ready and slack >= 0):
        raise ArithmeticError("Inconsistent room or confirmation")
    stop_ticks = d * (entry - signal["stop"]) if ready else None
    if ready and d * (liquidation - signal["stop"]) <= 0:
        raise ArithmeticError("Decision violates its protective stop")
    # Slack is also the extra stop distance above the first confirming book
    # at this same width. When cap < ROOM, even that book is impossible.
    min_distance = stop_ticks - slack if ready and cap >= ROOM else None
    return dict(
        event=i,
        status=signal["status"],
        width_ticks=ask - bid,
        room_ticks=room,
        max_confirmed_room_ticks=cap,
        confirmation_slack_ticks=slack,
        es_recovery_excess_ticks=excess,
        es_to_liquidation_ticks=lag,
        distance_to_stop_ticks=stop_ticks,
        minimum_confirmed_reserve_cents=(
            (min_distance + 2) * TICK_CENTS + FEE_CENTS if min_distance is not None else None
        ),
    )


def _opportunities(events, sessions):
    free, reserved, geometry = {}, set(), {}
    status = Counter()
    approvals = {name: Counter() for name in _ARMS}
    for i, event in enumerate(events):
        w, q = event["watch"], event["signal"]
        day = w["day"]
        if w["s"] < free.get(day, 0):
            continue
        free[day] = w["s"] + HORIZON
        reserved.add(i)
        status[q["status"]] += 1
        if q["status"] in ("ready", "room"):
            geometry[i] = _geometry(i, w, q, sessions[day])
        if q["status"] == "ready":
            approvals["control"][day] += 1
            if q["confirmed"]:
                approvals["challenger"][day] += 1
    bounds = dict(
        scope=(
            "Upper bounds on this recorded set of reserved contacts only. "
            "Missing observations can hide additional opportunities."
        ),
        supplied_dates=len(sessions),
        dates_without_frames=sum(not frames for frames in sessions.values()),
        dates_with_82799_paired_seconds=sum(
            len(frames) == 82799
            and all(f.es is not None and f.bid is not None and f.ask is not None for f in frames)
            for frames in sessions.values()
        ),
        reserved=len(reserved),
        status=dict(status),
        required_for_mean_one=len(sessions),
        required_for_majority=len(sessions) // 2 + 1,
        period_cadence=None,
    )
    for name, dates in approvals.items():
        bounds[name] = dict(order_ceiling=sum(dates.values()), active_date_ceiling=len(dates))
    return reserved, geometry, bounds


def _parts(frames, row, delay):
    """Attribute one settled order exactly, without rounding a half tick to cents."""
    d, decision, f = row["d"], row["decision_s"], row["fill"]
    if f["entry_s"] != decision + delay or not f["entry_s"] <= f["exit_s"] <= row["s"] + HORIZON:
        raise ArithmeticError("Settlement clock mismatch")
    db, da = _book(frames, decision)
    eb, ea = _book(frames, f["entry_s"])
    xb, xa = _book(frames, f["exit_s"])
    for s in range(f["entry_s"] + 1, f["exit_s"]):
        _book(frames, s)
    haircut = int(delay == 12)
    entry = (ea if d == 1 else eb) + d * haircut
    exit_price = (xb if d == 1 else xa) - d * haircut
    mid = d * (xb + xa - eb - ea)
    spread = (ea - eb) + (xa - xb)
    gross = TICK_CENTS * d * (exit_price - entry)
    if (
        (f["entry"], f["exit"]) != (entry, exit_price)
        or 2 * gross != TICK_CENTS * (mid - spread - 4 * haircut)
        or f["gross_cents"] != gross
        or f["fee_cents"] != FEE_CENTS
        or f["net"] != gross - FEE_CENTS
    ):
        raise ArithmeticError("Quoted sides, costs and cash do not reconcile")
    return dict(
        entry_width_ticks=ea - eb,
        exit_width_ticks=xa - xb,
        prefill_mid_half_ticks=d * (eb + ea - db - da),
        postfill_mid_half_ticks=mid,
        spread_half_ticks=spread,
        stress_ticks=2 * haircut,
        fees_cents=FEE_CENTS,
        net_cents=gross - FEE_CENTS,
    )


def _total(items):
    return dict(n=len(items), **{k: sum(item[k] for item in items) for k in _COMPONENTS})


def _funding(balance, pnl, risk):
    if balance - risk < FLOOR:
        return "floor"
    if risk > ORDER_RISK or pnl - risk < -DAY_LOSS:
        return "loss_budget"
    return "allowed"


def _daily_cash(account, pnl, deficits, lock_day):
    balance, beyond, below = START, 0, 0
    for day in account["days"]:
        values = account["daily"][day]
        locked = lock_day is not None and day >= lock_day
        trough = balance - deficits[day]
        balance += pnl[day]
        below += int(trough < FLOOR)
        beyond += int(deficits[day] > DAY_LOSS)
        if (
            values["unknown"] != locked
            or values["known_net"] != pnl[day]
            or values["net"] != (None if locked else pnl[day])
            or values["balance"] != (None if locked else balance)
            or values["peak_deficit"] != (None if locked else deficits[day])
            or values["below_floor"] != (None if locked else trough < FLOOR)
        ):
            raise ArithmeticError("Daily cash, deficit or lock mismatch")
    if account["sessions_beyond_budget"] != (beyond if lock_day is None else None) or account[
        "sessions_below_floor"
    ] != (below if lock_day is None else None):
        raise ArithmeticError("Session risk counts disagree with marked positions")


def _account(account, events, sessions, reserved, geometry, delay, strict):
    """Check cash independently, including affordability before any confirmation veto."""
    if (
        account["days"] != sorted(sessions)
        or account["delay"] != delay
        or account["confirmed"] != strict
    ):
        raise ValueError("Account calendar or scenario mismatch")
    settled, daily, deficits = {}, Counter(), Counter()
    balance = START
    unknown = None
    for i, (event, row) in enumerate(zip(events, account["ledger"], strict=True)):
        w, q = event["watch"], event["signal"]
        day = w["day"]
        if (
            any(w[k] != row[k] for k in ("day", "s", "d", "pivot", "b"))
            or q["status"] != row["signal"]
            or q["confirmed"] != row["confirmed"]
            or q["decision_s"] != row["decision_s"]
        ):
            raise ValueError("Account uses a different decision")
        risk = funding = None
        if i not in reserved:
            status = "overlap"
        elif unknown is not None:
            status = funding = "locked"
        elif q["status"] != "ready":
            status = "pass"
        else:
            risk = TICK_CENTS * (geometry[i]["distance_to_stop_ticks"] + 2) + FEE_CENTS
            funding = _funding(balance, daily[day], risk)
            status = "sent" if funding == "allowed" else funding
            if strict and not q["confirmed"]:
                status = "unconfirmed"
        if (
            row["status"] != status
            or row["risk"] != risk
            or row["funding_status"] != funding
            or (row["fill"] is not None) != (status == "sent")
        ):
            raise ArithmeticError("Routing or funding mismatch")
        f = row["fill"]
        if f is not None:
            if f["reason"] == "unknown":
                if (
                    any(f[k] is not None for k in ("gross_cents", "net", "exit_s", "exit"))
                    or f["missing_s"] is None
                    or f["entry_s"] != q["decision_s"] + delay
                    or not f["entry_s"] <= f["missing_s"] <= w["s"] + HORIZON
                ):
                    raise ArithmeticError("Unpriced exposure has a cash value or no gap")
                unknown = i
            else:
                if f["reason"] not in ("stop", "target", "time") or f["missing_s"] is not None:
                    raise ArithmeticError("Invalid priced settlement")
                settled[i] = _parts(sessions[day], row, delay)
                deficits[day] = max(deficits[day], f["mae_cents"] - daily[day])
                daily[day] += f["net"]
                balance += f["net"]
        expected = None if status == "overlap" or unknown is not None else balance
        if row["balance"] != expected:
            raise ArithmeticError("Running balance mismatch")
    subtotal = _total(list(settled.values()))
    known = unknown is None
    _daily_cash(account, daily, deficits, None if known else events[unknown]["watch"]["day"])
    if (
        account["complete"] != known
        or account["unknown"] != int(not known)
        or account["n"] != len(settled)
        or account["sent"] != len(settled) + int(not known)
        or account["known_net"] != subtotal["net_cents"]
        or account["net"] != (balance - START if known else None)
        or account["ending"] != (balance if known else None)
    ):
        raise ArithmeticError("Ledger cash or inventory mismatch")
    return settled, dict(priced_commitments=known, unknown_event=unknown, settled_subtotal=subtotal)


def _compare(scenario, orders):
    """All group totals use the executing account's sign, never a hypothetical fill."""
    expected = scenario["comparison"]
    if not all(scenario[k]["complete"] for k in _ARMS):
        if expected["known"] or expected["delta"] is not None:
            raise ArithmeticError("Unresolved pair was scored")
        return None
    a, b = orders["control"], orders["challenger"]
    groups = {
        k: []
        for k in (
            "shared",
            "filter_only",
            "joint_control_only",
            "other_control_only",
            "other_challenger_only",
        )
    }
    for i in sorted(a.keys() | b.keys()):
        left, right = (scenario[k]["ledger"][i] for k in _ARMS)
        if i in a and i in b:
            if left["fill"] != right["fill"]:
                raise ArithmeticError("Shared execution differs")
            key = "shared"
        elif i in b:
            key = "other_challenger_only"
        elif right["status"] == "unconfirmed":
            key = "filter_only" if right["funding_status"] == "allowed" else "joint_control_only"
        else:
            key = "other_control_only"
        groups[key].append(a[i] if i in a else b[i])
    totals = {k: _total(v) for k, v in groups.items()}
    x, y = _total(list(a.values())), _total(list(b.values()))
    delta = {k: y[k] - x[k] for k in x}
    if (
        not expected["known"]
        or expected["delta"] != delta["net_cents"]
        or expected["shared"] != totals["shared"]["n"]
        or expected["avoided_losses"] != sum(max(0, -t["net_cents"]) for t in groups["filter_only"])
        or expected["missed_gains"] != sum(max(0, t["net_cents"]) for t in groups["filter_only"])
        or any(
            expected[k] != totals[k]["net_cents"]
            for k in ("joint_control_only", "other_control_only", "other_challenger_only")
        )
    ):
        raise ArithmeticError("Paired attribution mismatch")
    return dict(
        filter_only_observed=bool(groups["filter_only"]),
        groups=totals,
        challenger_minus_control=delta,
    )


def analyze(report, sessions):
    """Describe recorded quotes and ledger arithmetic only. Never certify period results."""
    events = report["events"]
    reserved, geometry, bounds = _opportunities(events, sessions)
    scenarios = {}
    for delay in DELAYS:
        case = report["results"][str(delay)]
        orders, summary = {}, {}
        for name in _ARMS:
            orders[name], summary[name] = _account(
                case[name], events, sessions, reserved, geometry, delay, name == "challenger"
            )
            if (
                case[name]["approvals"] != bounds[name]["order_ceiling"]
                or case[name]["approval_days"] != bounds[name]["active_date_ceiling"]
            ):
                raise ArithmeticError("Approval totals disagree with observed decisions")
        summary["paired"] = _compare(case, orders)
        summary["settlements"] = [
            dict(event=i, arms=[name for name in _ARMS if i in orders[name]], **item)
            for i, item in sorted((orders["control"] | orders["challenger"]).items())
        ]
        scenarios[str(delay)] = summary
    return dict(
        scope="Conditional arithmetic only. Coverage and calendar require separate evidence.",
        period_net_cents=None,
        activity_bounds=bounds,
        geometry=dict(
            minimum_room_ticks=ROOM,
            infeasible_at_observed_width=sum(
                q["max_confirmed_room_ticks"] < ROOM for q in geometry.values()
            ),
            rows=list(geometry.values()),
        ),
        scenarios=scenarios,
    )
