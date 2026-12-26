"""One MES in paper replay. Reservations use contact times only. Cash is in cents."""

from collections import Counter
from datetime import date

from .m19 import Signal, Watch
from .m19_fill import reserve, settle

START = 3_000_000
FLOOR = 2_000_000
ORDER_RISK = 12_000
DAY_LOSS = 30_000
HORIZON = 600


def _group(sessions, decisions):
    """Validate chronology once. A missing second is a frame without a mark."""
    for day, frames in sessions.items():
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Expected ISO session date")
        if frames and (
            frames[0].s < 1
            or frames[-1].s >= 82800
            or any(type(f.s) is not int or f.s != frames[0].s + i for i, f in enumerate(frames))
        ):
            raise ValueError("Expected consecutive whole-second frames")
    groups = {}
    previous = None
    for w, signal in decisions:
        if not isinstance(w, Watch) or not isinstance(signal, Signal) or w.d not in (-1, 1):
            raise ValueError("Invalid watch or signal")
        if w.day not in sessions:
            raise ValueError("Contact date is outside the supplied calendar")
        current = (w.day, w.s, w.d)
        if previous is not None and current <= previous:
            raise ValueError("Expected distinct contacts in day, second, direction order")
        frames = sessions[w.day]
        if not frames or not frames[0].s <= w.s <= frames[-1].s:
            raise ValueError("Contact outside the observation stream")
        previous = current
        groups.setdefault(w.day, []).append((w, signal))
    return groups


def _entry(w, q):
    return dict(
        day=w.day,
        s=int(w.s),
        d=int(w.d),
        pivot=int(w.pivot),
        b=int(w.b),
        signal=q.status,
        confirmed=bool(q.confirmed),
        decision_s=int(q.decision_s) if q.decision_s is not None else None,
        status=None,
        funding_status=None,
        risk=None,
        fill=None,
        balance=None,
    )


def _activity(counts, complete):
    hist = Counter(min(n, 4) for n in counts)
    good = sum(hist[k] for k in (1, 2, 3))
    mean = sum(counts) / len(counts) if counts else None
    passed = None if not complete or not counts else 1 <= mean <= 3 and 2 * good > len(counts)
    return {
        "hist": [hist[i] for i in range(5)],
        "in_band": good,
        "share": good / len(counts) if counts else None,
        "mean": mean,
        "pass": passed,
    }


def replay(sessions, decisions, *, confirmed, delay):
    """Rebuild one policy. Unknown exposure disables future trading across sessions.

    The confirmation arm checks the same first ES recovery as the baseline.
    All scheduled reservations start at approach, including later passes. A
    600-second window is exclusive at its right edge. All positions have to
    settle by that edge or become unknown, so settled P&L is available to
    the next unblocked watch. Overlap rows carry no future balance.

    "complete" describes pricing of submitted trades only. Activity uses
    supplied dates, even if partial. Neither establishes data coverage.
    """

    if type(confirmed) is not bool or type(delay) is not int or delay not in (6, 12):
        raise ValueError("Expected a boolean confirmation policy and delay 6 or 12")
    groups = _group(sessions, decisions)
    days = sorted(sessions)
    daily = {}
    ledger = []
    balance = START
    locked = False
    overruns = interim_overruns = over_order_risk = 0
    for day in days:
        frames = sessions[day]
        opening = balance
        peak_deficit = 0
        free = 0
        pnl = reserved = ready = approved = sent = paid = 0
        events = groups.get(day, ())
        for w, q in events:
            row = _entry(w, q)
            ledger.append(row)
            if w.s < free:
                row["status"] = "overlap"
                continue
            free = w.s + HORIZON
            reserved += 1
            eligible = q.status == "ready"
            admitted = eligible and (not confirmed or q.confirmed)
            ready += int(eligible)
            approved += int(admitted)
            if locked:
                row["status"] = "locked"
                row["funding_status"] = "locked"
                continue
            row["balance"] = balance
            if not eligible:
                row["status"] = "pass"
                continue
            # Measure both tests independently at the pre-order balance. Otherwise
            # a missing confirmation could claim credit for an unaffordable trade.
            risk = reserve(w, q, frames)
            if type(risk) is not int or risk <= 0:
                raise ValueError("Invalid reserve")
            row["risk"] = risk
            if balance - risk < FLOOR:
                funding = "floor"
            elif risk > ORDER_RISK or pnl - risk < -DAY_LOSS:
                funding = "loss_budget"
            else:
                funding = "allowed"
            row["funding_status"] = funding
            if not admitted or funding != "allowed":
                row["status"] = "unconfirmed" if not admitted else funding
                continue
            fill = settle(w, q, frames, delay)
            sent += 1
            row.update(status="sent", fill=fill)
            value = fill["net"]
            if fill["reason"] == "unknown":
                if value is not None:
                    raise ValueError("Unresolved trade has a cash value")
                locked = True
                row["balance"] = None
                continue
            if (
                fill["reason"] not in ("target", "time", "stop")
                or type(value) is not int
                or fill["entry_s"] != q.decision_s + delay
                or not fill["entry_s"] <= fill["exit_s"] <= free
            ):
                raise ValueError("Invalid settlement")
            paid += 1
            overruns += int(value < -risk)
            adverse = fill["mae_cents"]
            if type(adverse) is not int or adverse < max(0, -value):
                raise ValueError("Invalid adverse excursion")
            interim_overruns += int(adverse > risk)
            over_order_risk += int(adverse > ORDER_RISK)
            # The mark includes closing friction. Only earlier realized cash
            # affects the worst loss relative to the session's opening cash.
            peak_deficit = max(peak_deficit, adverse - pnl)
            pnl += value
            balance += value
            row["balance"] = balance
        daily[day] = dict(
            watches=len(events),
            reserved=reserved,
            ready=ready,
            approvals=approved,
            sent=sent,
            n=paid,
            known_net=pnl,
            net=None if locked else pnl,
            balance=None if locked else balance,
            unknown=locked,
            peak_deficit=None if locked else peak_deficit,
            below_floor=None if locked else opening - peak_deficit < FLOOR,
        )

    def total(key):
        return sum(info[key] for info in daily.values())

    settled = [info["n"] for info in daily.values()]
    known_net = total("known_net")
    if START + known_net != balance or total("sent") - sum(settled) != int(locked):
        raise ArithmeticError("Cash or outstanding inventory mismatch")
    return dict(
        confirmed=confirmed,
        delay=delay,
        days=days,
        ledger=ledger,
        daily=daily,
        watches=len(ledger),
        reserved=total("reserved"),
        ready=total("ready"),
        approvals=total("approvals"),
        approval_days=sum(info["approvals"] > 0 for info in daily.values()),
        sent=total("sent"),
        n=sum(settled),
        unknown=int(locked),
        known_net=known_net,
        net=None if locked else known_net,
        ending=None if locked else balance,
        complete=not locked,
        routing=dict(Counter(row["status"] for row in ledger)),
        active=sum(n > 0 for n in settled),
        beyond_reserve=overruns,
        interim_beyond_reserve=interim_overruns,
        over_order_risk=over_order_risk,
        sessions_beyond_budget=None
        if locked
        else sum(row["peak_deficit"] > DAY_LOSS for row in daily.values()),
        sessions_below_floor=None if locked else total("below_floor"),
        activity=_activity(settled, not locked),
    )
