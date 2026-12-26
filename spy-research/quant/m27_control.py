"""V27 session rollouts and independent funded replays. Cash is in USD cents.

An entry and its eventual management are one commitment. Costs and the proceeds
of any earlier partial sale are already in the aggregate settlement. No free
capital or position slot is exposed until the last unit settles.
"""

from bisect import bisect_left
from collections import defaultdict
from datetime import date
from functools import cache
from operator import index
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from .m21_account import COST, DAY, FLOOR, START, TICK

CAP = 12_000
TRAIN_PNL = (0, -15_000)
_CLOCK = ["date", "s", "phase", "d", "r"]
_LEDGER = [
    *_CLOCK,
    *(
        "status side qty mode release touch_s review_s limit pnl_cents headroom_cents "
        "risk_cents gross_cents cost_cents net_cents max_adverse_cents max_favorable_cents "
        "drawdown_cents gap entry_direct entry_advantage review_direct review_advantage"
    ).split(),
]


class _Clock(NamedTuple):
    day: str
    s: int
    phase: str
    d: int
    r: int


def _integer(x):
    try:
        if isinstance(x, bool):
            raise TypeError
        return index(x)
    except TypeError as exc:
        raise ValueError("V27 requires whole clocks, ticks, quantities and cents") from exc


def _sessions(events):
    """Retain only the five public event fields. No eligibility from later rows."""
    if not events.columns.is_unique or events.duplicated(["date", "s"]).any():
        raise ValueError("Resolve simultaneous events before replay")
    result = defaultdict(list)
    rows = events[_CLOCK].sort_values(["date", "s"])
    for day, s, phase, d, r in rows.itertuples(index=False, name=None):
        s, d, r = map(_integer, (s, d, r))
        if (
            date.fromisoformat(day).isoformat() != day
            or not 0 <= s < 82800
            or phase not in ("sweep", "response")
            or d not in (-1, 1)
            or r < 12
        ):
            raise ValueError("Invalid V27 event")
        result[day].append(_Clock(day, s, phase, d, r))
    return result


def _limit(e, delay, opening, pnl, cap):
    """Before the per-position cap both balances move one-for-one with cash."""
    unit = TICK * e.r + COST[delay]
    floor_room = opening + pnl - FLOOR
    room = min(floor_room, DAY + pnl)
    limit = max(0, min(3, min(cap, room) // unit))
    return limit, unit, room, floor_room


def _propose(e, features, actor, pnl, limit):
    if not limit:
        return 0, 0, None, None
    if actor is None:
        return (e.d, 1, None, None) if e.phase == "sweep" else (0, 0, None, None)
    args = (features[e.day, e.s, 0, 0], e.d, e.r, pnl, limit)
    if hasattr(actor, "propose_details"):
        side, qty, direct, advantage = actor.propose_details(*args)
    else:
        side, qty = actor.propose(*args)
        direct = advantage = None
    side, qty = _integer(side), _integer(qty)
    if (side, qty) != (0, 0) and not (side in (-1, 1) and 1 <= qty <= limit):
        raise ValueError("Expected a wait or a feasible entry")
    return side, qty, direct, advantage


def _manage(e, features, actor, delay, side, qty, pnl):
    if actor is None:
        return "trail", None, None
    args = (features[e.day, e.s, delay, side], e.d, side, qty, e.r, pnl)
    if hasattr(actor, "manage_details"):
        mode, direct, advantage = actor.manage_details(*args)
    else:
        mode = actor.manage(*args)
        direct = advantage = None
    if mode not in ("flat", "static", "trail") and not (mode == "split" and qty >= 2):
        raise ValueError("Invalid management instruction for the funded quantity")
    return mode, direct, advantage


def _settled(e, outcomes, delay, side, qty, mode, touch):
    """Reject an incomplete selected branch. Never substitute a different action."""
    out = outcomes[e.day, e.s, delay, side, qty, mode]
    if (
        out.touch != touch
        or _integer(out.net) != _integer(out.gross) - qty * COST[delay]
        or not (e.s if touch is None else _integer(touch)) + delay <= _integer(out.release) < 82800
        or (touch is not None and touch < e.s + delay)
    ):
        raise ValueError("V27 outcome disagrees with the order or its costs")
    return out


def _position(e, outcomes, features, actor, delay, side, qty, pnl):
    # The first +R opportunity is common to all four arms. Read only its
    # timestamp before deciding whether a live review exists.
    touch = outcomes[e.day, e.s, delay, side, qty, "trail"].touch
    if touch is None:
        mode, direct, advantage = "trail", None, None
    else:
        mode, direct, advantage = _manage(e, features, actor, delay, side, qty, pnl)
    out = _settled(e, outcomes, delay, side, qty, mode, touch)
    return out, mode, direct, advantage


def _utility(cents):
    usd = cents / 100
    return usd - min(usd, 0) ** 2 / 600


def _training_day(clocks, outcomes, features, actor):
    from .m27_learn import Sample

    stamps = [e.s for e in clocks]

    def after(i, pnl, out):
        # At a simultaneous settlement and new decision, post the cash first.
        next_pnl = pnl + out.net
        if out.halt:
            return next_pnl
        return finish(bisect_left(stamps, out.release, i + 1), next_pnl)

    @cache
    def finish(i, pnl):
        """End-of-day P&L from this flat state under the frozen continuation."""
        if i == len(clocks):
            return pnl
        e = clocks[i]
        limit = _limit(e, 6, START, pnl, CAP)[0]
        side, qty, _, _ = _propose(e, features, actor, pnl, limit)
        if not qty:
            return finish(i + 1, pnl)
        out = _position(e, outcomes, features, actor, 6, side, qty, pnl)[0]
        return after(i, pnl, out)

    for i, e in enumerate(clocks):
        # Deliberately independent of whether an earlier policy reached this
        # state. Reference and intervention always start with identical cash.
        for pnl in TRAIN_PNL:
            limit = _limit(e, 6, START, pnl, CAP)[0]
            if not limit:
                continue
            wait = finish(i + 1, pnl)
            for side in (1, -1):
                for qty in range(1, limit + 1):
                    held = _position(e, outcomes, features, actor, 6, side, qty, pnl)[0]
                    yield Sample(
                        e.day,
                        e.s,
                        "entry",
                        features[e.day, e.s, 0, 0],
                        e.d,
                        side,
                        qty,
                        e.r,
                        pnl,
                        "entry",
                        held.net / 100,
                        _utility(pnl + held.net) - _utility(pnl),
                        _utility(after(i, pnl, held)) - _utility(wait),
                    )
                    if held.touch is None:
                        continue
                    x = features[e.day, e.s, 6, side]
                    flat = _settled(e, outcomes, 6, side, qty, "flat", held.touch)
                    end_flat = after(i, pnl, flat)
                    for mode in ("static", "trail", "split"):
                        if mode == "split" and qty == 1:
                            continue
                        out = _settled(e, outcomes, 6, side, qty, mode, held.touch)
                        yield Sample(
                            e.day,
                            e.s,
                            "review",
                            x,
                            e.d,
                            side,
                            qty,
                            e.r,
                            pnl,
                            mode,
                            (out.net - flat.net) / 100,
                            _utility(pnl + out.net) - _utility(pnl + flat.net),
                            _utility(after(i, pnl, out)) - _utility(end_flat),
                        )


def examples(events, outcomes, features, actor):
    """Paired labels for one year, using one earlier-fit actor or the anchor.

    Each feasible action generates one comparison against its reference.
    The later policy is fixed on both branches. There is no maximization of
    observed payouts and no roll into a later training or validation date.
    """
    groups = _sessions(events)
    if len({day[:4] for day in groups}) != 1:
        raise ValueError("Supply one training year and its frozen continuation")
    return [
        sample
        for clocks in groups.values()
        for sample in _training_day(clocks, outcomes, features, actor)
    ]


def simulate(events, outcomes, features, days, actor, delay, *, reset=False, cap=CAP):
    """Replay a continuous account or independent daily starts on a calendar.

    An actor map contains one forecast policy for each evaluation year. None
    gives the outward one-unit sweep anchor. Financial totals are cents. Only
    the four optional forecast columns are in USD.
    """
    delay, cap = _integer(delay), _integer(cap)
    days = list(days)
    if (
        not days
        or days != sorted(set(days))
        or any(date.fromisoformat(day).isoformat() != day for day in days)
        or delay not in COST
        or cap not in (CAP, 24_000)
        or type(reset) is not bool
    ):
        raise ValueError("Invalid calendar, delay, capital limit or funding convention")
    groups = _sessions(events.loc[events.date.isin(days)])
    ledger, daily = [], []
    balance = peak = START
    dd = 0
    for day in days:
        if reset:
            balance = peak = START
            dd = 0
        policy = None if actor is None else actor[day[:4]]
        opening = balance
        gross = cost = n = units = floors = over = free = 0
        halt = False
        for e in groups[day]:
            row = dict(
                date=day,
                s=e.s,
                phase=e.phase,
                d=e.d,
                r=e.r,
                status="wait",
                side=0,
                qty=0,
                risk_cents=0,
                gross_cents=0,
                cost_cents=0,
                net_cents=0,
            )
            ledger.append(row)
            # The preceding settlement may be in the future at this clock.
            # Do not disclose its cash, choice or eventual halt on blocked rows.
            if e.s < free:
                row["status"] = "occupied"
                continue
            if halt:
                row["status"] = "halt"
                continue
            pnl = balance - opening
            limit, unit, room, floor_room = _limit(e, delay, opening, pnl, cap)
            row.update(limit=limit, pnl_cents=pnl, headroom_cents=room)
            if policy is None and e.phase == "response":
                continue
            if not limit:
                row["status"] = "floor" if floor_room < unit else "loss_budget"
                floors += int(row["status"] == "floor")
                continue
            side, qty, direct, advantage = _propose(e, features, policy, pnl, limit)
            row.update(entry_direct=direct, entry_advantage=advantage)
            if not qty:
                continue
            out, mode, direct, advantage = _position(
                e, outcomes, features, policy, delay, side, qty, pnl
            )
            risk = qty * unit
            fee = qty * COST[delay]
            free, halt = out.release, out.halt
            row.update(
                status="sent",
                side=side,
                qty=qty,
                mode=mode,
                release=free,
                touch_s=out.touch,
                review_s=out.touch if policy is not None else None,
                review_direct=direct,
                review_advantage=advantage,
                risk_cents=risk,
                gross_cents=out.gross,
                cost_cents=fee,
                net_cents=out.net,
                max_adverse_cents=out.mae,
                max_favorable_cents=out.mfe,
                drawdown_cents=out.dd,
                gap=int(halt),
            )
            # A position's own drawdown and a drawdown from the older peak
            # cover all chronologies, including staggered partial exits.
            dd = max(dd, peak - balance + out.mae, out.dd)
            peak = max(peak, balance + out.mfe)
            balance += out.net
            gross += out.gross
            cost += fee
            n += 1
            units += qty
            over += int(-out.net > risk)
        if balance - opening != gross - cost:
            raise ArithmeticError("Daily cash failed reconciliation")
        daily.append(
            dict(
                date=day,
                n=n,
                contracts=units,
                net_cents=gross - cost,
                gross_cents=gross,
                cost_cents=cost,
                balance_cents=balance,
                marked_drawdown_cents=dd,
                floor_blocks=floors,
                over_reserve=over,
            )
        )
    frame = pd.DataFrame.from_records(ledger, columns=_LEDGER)
    for key in _LEDGER:
        if key.endswith(("_direct", "_advantage")):
            frame[key] = frame[key].astype(float)
        elif key not in ("date", "phase", "status", "mode"):
            frame[key] = frame[key].astype("Int64" if frame[key].isna().any() else "int64")
    return frame, pd.DataFrame.from_records(daily)


def verify_funding(ledger, daily):
    """Audit reservations from the public ledger, without the simulator or path table.

    Work backward from each day's opening cash, then post a position's proceeds
    only at final release. Count affordable sizes explicitly under all limits.
    """
    book = ["policy", "delay", "funding"]
    session = [*book, "date"]
    days = daily.sort_values(session).copy()
    previous = days.groupby(book).balance_cents.shift().fillna(START)
    days["opening"] = previous.where(days.funding.eq("continuous"), START)
    if not (days.opening + days.net_cents).eq(days.balance_cents).all():
        raise ValueError("Opening and settled cash disagree")
    rows = ledger.merge(days[session + ["opening"]], how="left", on=session, validate="m:1")
    if rows.opening.isna().any() or rows.duplicated([*session, "s"]).any():
        raise ValueError("Missing funding date or duplicate decision")
    rows.sort_values([*session, "s"], inplace=True, ignore_index=True)
    pending = last = None
    for row in rows.itertuples(index=False):
        day = row.policy, row.delay, row.funding, row.date
        if day != last:
            pnl, halt, pending, last = 0, False, None, day
        if pending is not None and row.s >= pending.release:
            pnl += pending.net_cents
            halt = bool(pending.gap)
            pending = None
        if pending is not None or halt:
            expected = "occupied" if pending is not None else "halt"
            if row.status != expected or any(
                pd.notna(v) for v in (row.limit, row.pnl_cents, row.headroom_cents)
            ):
                raise ValueError("A pending sale or interruption did not block the account")
            continue
        reserve = TICK * row.r + COST[row.delay]
        cap = 24_000 if row.policy == "higher" else CAP
        room = row.opening + pnl - FLOOR
        available = min(room, DAY + pnl)
        limit = sum(available >= q * reserve and cap >= q * reserve for q in (1, 2, 3))
        actual = row.pnl_cents, row.headroom_cents, row.limit
        if any(pd.isna(v) for v in actual) or actual != (pnl, available, limit):
            raise ValueError("Pre-entry budget differs from posted cash")
        if row.policy == "anchor" and row.phase == "response":
            allowed = ("wait",)
        elif limit == 0:
            allowed = ("floor",) if room < reserve else ("loss_budget",)
        else:
            allowed = ("sent", "wait")
        if row.status not in allowed:
            raise ValueError("Inconsistent order admission")
        if row.status == "sent":
            if (
                not 1 <= row.qty <= limit
                or row.risk_cents != row.qty * reserve
                or pd.isna(row.release)
                or row.release < row.s + row.delay
                or (pd.notna(row.review_s) and row.release < row.review_s + row.delay)
            ):
                raise ValueError("Invalid reserve or premature release")
            pending = row

    # For these sessions, the equity floor can never restrict feasible size
    # beyond the day allowance. Floor-vs-budget status ties need not agree.
    if set(rows.funding) == {"continuous", "reset"}:
        keys = ["policy", "delay", "date", "s"]
        actions = ["side", "qty", "mode", "net_cents"]
        a = rows.loc[rows.funding.eq("continuous") & rows.opening.ge(FLOOR + DAY)]
        b = rows.loc[rows.funding.eq("reset")].set_index(keys)
        a = a.set_index(keys)[actions]
        if not a.equals(b.reindex(a.index)[actions]):
            raise ValueError("Reset changed a decision when the daily budget bound first")
    return True


def verify_anchor(ledger, daily, root=Path("artifacts")):
    """Compare the continuous anchor to every V24 hold day and sweep at both delays."""

    def previous(name):
        rows = pd.read_csv(Path(root) / "model24" / f"hold_{name}.csv.gz", low_memory=False)
        return rows.loc[rows.policy.eq("full_dynamic")].rename(
            columns={
                "scenario": "delay",
                "release_s": "release",
                "mae_cents": "max_adverse_cents",
                "mfe_cents": "max_favorable_cents",
            }
        )

    def anchor(rows):
        return rows.loc[rows.policy.eq("anchor") & rows.funding.eq("continuous")]

    def compare(a, b, keys, values):
        if set(a.delay) != set(COST) or a.duplicated(keys).any() or b.duplicated(keys).any():
            raise ValueError("Missing delay or duplicate anchor rows")
        try:
            pd.testing.assert_frame_equal(
                a.sort_values(keys, ignore_index=True)[keys + values],
                b.sort_values(keys, ignore_index=True)[keys + values],
                check_dtype=False,
                check_exact=True,
            )
        except AssertionError as exc:
            raise ValueError("V27 anchor differs from V24 hold") from exc

    keys = ["delay", "date"]
    compare(
        anchor(daily),
        previous("daily"),
        keys,
        "n contracts gross_cents cost_cents net_cents balance_cents marked_drawdown_cents".split(),
    )
    current = anchor(ledger)
    reactions = current.loc[current.phase.eq("response")]
    if not reactions.status.isin(("wait", "occupied", "halt")).all():
        raise ValueError("The anchor cannot submit at a response")
    a = current.loc[current.phase.eq("sweep")]
    b = previous("ledger")
    keys.append("s")
    compare(a, b, keys, ["r", "status", "qty"])
    sent = a.loc[a.status.eq("sent")]
    if not sent["mode"].eq("trail").all() or sent.review_s.notna().any():
        raise ValueError("Anchor must retain the original trail")
    compare(
        sent,
        b.loc[b.status.eq("sent")],
        keys,
        (
            "side risk_cents release gap gross_cents cost_cents net_cents "
            "max_adverse_cents max_favorable_cents drawdown_cents"
        ).split(),
    )
    return verify_funding(ledger, daily)
