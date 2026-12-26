"""Continuous one-position MES proxy accounts. Prices in ticks, money in USD cents."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import NamedTuple

import numpy as np
import pandas as pd

from .m12_execution import _tape

START = 3_000_000
FLOOR = 2_000_000
DAY = 30_000
TICK = 125
COST = {6: 372, 12: 622}
DELAYS = tuple(COST)
KEY = ["date", "s"]
MATCHED = {
    "base_static": "base_dynamic",
    "full_static": "full_dynamic",
    "full_fixed120": "full_split120",
    "full_fixed240": "full_split240",
    "full_runner120": "full_split120",
    "full_runner240": "full_split240",
}


class Plan(NamedTuple):
    side: str
    manager: str
    limit: int = 1
    cap: int = 12_000


PLANS = {
    "base_static": Plan("base_side", "static"),
    "full_static": Plan("full_side", "static"),
    "base_dynamic": Plan("base_side", "dynamic"),
    "full_dynamic": Plan("full_side", "dynamic"),
    "full_trail": Plan("full_side", "trail"),
    **{
        f"full_{name}{cap}": Plan("full_side", manager, 3, cap * 100)
        for cap in (120, 240)
        for name, manager in (("fixed", "static"), ("runner", "dynamic"), ("split", "split"))
    },
}
POLICIES = tuple(PLANS)
TEXT = ("date", "policy", "status", "runner", "reason", "early_reason")
FIELDS = (
    "date s policy scenario side r qty risk_cents status entry_s entry entry_gap touch_s runner "
    "trigger_s due_s exit_s exit reason early_qty early_trigger_s early_due_s early_exit_s "
    "early_exit early_reason release_s gap open_seconds contract_seconds gross_cents cost_cents "
    "known_net_cents net_cents balance_cents mae_cents mfe_cents drawdown_cents "
    "matched_dynamic_cents"
).split()


def _number(x):
    if pd.isna(x):
        return None
    n = int(x)
    if n != x:
        raise ValueError("Expected integer ticks, clocks or cents")
    return n


def _row_index(events, paths, scores, days):
    """Require exactly one forecast vector and four potential paths per contact."""
    if (
        not days
        or days != sorted(set(days))
        or any(date.fromisoformat(d).isoformat() != d for d in days)
    ):
        raise ValueError("Supply an ordered calendar including idle dates")
    keys = pd.MultiIndex.from_frame(events[KEY])
    if (
        not keys.is_unique
        or not events.date.isin(days).all()
        or len(paths) != 4 * len(events)
        or paths.duplicated(KEY + ["side", "delay"]).any()
        or not paths.side.isin((-1, 1)).all()
        or not paths.delay.isin(DELAYS).all()
        or not pd.MultiIndex.from_frame(paths[KEY]).isin(keys).all()
    ):
        raise ValueError("Missing or misaligned paths")
    sides = ["base_side", "full_side"]
    choices = [f"{k}_{side}_trail" for k in ("n", "z") for side in ("long", "short")]
    if (
        len(scores) != len(events)
        or not scores[sides].isin((-1, 0, 1)).all().all()
        or not scores[choices].isin((0, 1)).all().all()
    ):
        raise ValueError("Missing or invalid forecast")
    offers = events[KEY + ["r", "mark"]].merge(
        scores[KEY + sides + choices], on=KEY, validate="one_to_one"
    )
    if (
        len(offers) != len(events)
        or not offers.r.ge(12).all()
        or not offers.mark.gt(0).all()
        or not offers[["r", "mark", "s"]].mod(1).eq(0).all().all()
    ):
        raise ValueError("Misaligned forecasts or invalid geometry")
    offers = offers.loc[offers[sides].ne(0).any(axis=1)].sort_values(KEY)
    groups = defaultdict(list)
    for row in offers.itertuples(index=False):
        groups[row.date].append(row)
    use = pd.concat(
        [offers.loc[offers[k].ne(0), KEY + [k]].rename(columns={k: "side"}) for k in sides]
    ).drop_duplicates()
    cols = ["date", "s", "side", "delay", "entry_s", "entry", "entry_gap", "touch_s"] + [
        f"{a}_{k}"
        for a in ("static", "early", "trail")
        for k in ("trigger_s", "due_s", "exit_s", "exit", "reason", "gross", "net", "gap")
    ]
    needed = paths[cols].merge(use, on=KEY + ["side"], validate="many_to_one")
    lookup = {(p.date, p.s, p.side, p.delay): p for p in needed.itertuples(index=False)}
    return groups, lookup


def _mark(t, p, when, ticks):
    i = t.searchsorted(when)
    if i >= len(t) or t[i] != when or p[i] != ticks:
        raise ValueError("Order price or clock disagrees with the ES tape")
    return i


def _arm(plan, row, path, qty, deterministic):
    split = int(plan.manager == "split" and qty >= 2)
    if plan.manager in ("dynamic", "split"):
        prefix = "n" if path.delay == 6 else "z"
        side = "long" if path.side == 1 else "short"
        trail = getattr(row, f"{prefix}_{side}_trail")
        if trail and not deterministic and pd.isna(path.touch_s):
            raise ValueError("A learned switch requires an observed management state")
        runner = "trail" if trail else "static"
    else:
        runner = plan.manager
    return runner, split


def _leg(path, arm):
    def value(key):
        return getattr(path, f"{arm}_{key}")

    reason = value("reason")
    exit_s, price, net = map(_number, (value("exit_s"), value("exit"), value("net")))
    if reason == "unresolved":
        if exit_s is not None or price is not None or net is not None:
            raise ValueError("Unresolved sale has a price or cash")
    else:
        due = _number(value("due_s"))
        if (
            reason not in ("time", "stop", "target", "trail", "review", "gap")
            or exit_s is None
            or price is None
            or pd.isna(path.entry_s)
            or pd.isna(path.entry)
            or not path.s + path.delay <= path.entry_s <= exit_s
            or due is None
            or exit_s < due
        ):
            raise ValueError("Invalid release or fill")
        gross = TICK * int(path.side) * (price - _number(path.entry))
        if gross != value("gross") or gross - COST[path.delay] != net:
            raise ValueError("Nonreconciling per-contract settlement")
    return net


def _fixed(plan, event, path, qty, deterministic):
    runner, split = _arm(plan, event, path, qty, deterministic)
    value = _leg(path, runner)
    early = _leg(path, "early") if split else 0
    return None if value is None or early is None else (qty - split) * value + early


def _realize(record, event, path, t, p, deterministic):
    """Keep a sold unit flat while every still-open unit follows each observed mark."""
    qty, policy = record["qty"], record["policy"]
    runner, split = _arm(PLANS[policy], event, path, qty, deterministic)
    record.update(
        entry_s=_number(path.entry_s),
        entry=_number(path.entry),
        entry_gap=int(path.entry_gap),
        touch_s=_number(path.touch_s),
        runner=runner,
        early_qty=split,
    )
    legs = [(runner, qty - split, "")]
    if split:
        legs.append(("early", 1, "early_"))
    gap, unknown, known = bool(path.entry_gap), False, 0
    cash = Counter()
    if record["entry_s"] is not None:
        e = _mark(t, p, record["entry_s"], record["entry"])
    for arm, n, prefix in legs:
        net = _leg(path, arm)
        for k in ("trigger_s", "due_s", "exit_s", "exit", "reason"):
            x = getattr(path, arm + "_" + k)
            record[prefix + k] = x if k == "reason" else _number(x)
        gap |= bool(getattr(path, arm + "_gap"))
        if net is None:
            unknown = True
        else:
            when = record[prefix + "exit_s"]
            _mark(t, p, when, record[prefix + "exit"])
            cash[when] += n * net
            known += n * net
    record.update(gap=int(gap), known_net_cents=known)
    if unknown:
        return None
    release = max(cash)
    last = t.searchsorted(release)
    one = (p[e : last + 1] - record["entry"]) * (TICK * int(path.side))
    cost = qty * COST[path.delay]
    values = np.full_like(one, -cost)
    seconds = 0
    for _, n, prefix in legs:
        when = record[prefix + "exit_s"]
        stop = t.searchsorted(when) - e
        values[:stop] += n * one[:stop]
        values[stop:] += n * one[stop]
        seconds += n * (when - record["entry_s"])
    if values[-1] != known:
        raise ArithmeticError("Path marks do not reconcile with realized legs")
    low, high = int(values.min()), int(values.max())
    dd = max(-low, int((np.maximum.accumulate(values) - values).max()))
    record.update(
        release_s=release,
        open_seconds=release - record["entry_s"],
        contract_seconds=seconds,
        cost_cents=cost,
        gross_cents=known + cost,
        net_cents=known,
        mae_cents=-low,
        mfe_cents=max(high, 0),
        drawdown_cents=dd,
    )
    if policy in MATCHED:
        record["matched_dynamic_cents"] = _fixed(
            PLANS[MATCHED[policy]], event, path, qty, deterministic
        )
    return [cash[when] for when in sorted(cash)]


@dataclass
class _Book:
    name: str
    delay: int
    deterministic: bool
    balance: int = START
    locked: bool = False
    marked_peak: int = START
    settled_peak: int = START
    marked_dd: int = 0
    settled_dd: int = 0
    records: list = field(default_factory=list)
    daily: list = field(default_factory=list)

    def session(self, day, offers, paths, t, p):
        plan = PLANS[self.name]
        opening = self.balance
        active = not self.locked
        free = 0
        halt = False
        worst_mark = worst_close = opening
        n = units = sent = gross = cost = partial = 0
        matched = 0 if self.name in MATCHED else None
        for row in offers:
            side = int(getattr(row, plan.side))
            if not side:
                continue
            unit = TICK * int(row.r) + COST[self.delay]
            rec = dict(
                date=day,
                s=int(row.s),
                policy=self.name,
                scenario=self.delay,
                side=side,
                r=int(row.r),
                qty=0,
            )
            self.records.append(rec)
            if not active:
                rec["status"] = "locked"
                continue
            if row.s < free:
                rec["status"] = "occupied"
                continue
            if halt:
                rec["status"] = "halt"
                continue
            floor = self.balance - FLOOR
            capacity = min(floor, DAY + self.balance - opening, plan.cap)
            qty = min(plan.limit, capacity // unit)
            if qty < 1:
                rec["status"] = "floor" if floor < unit else "loss_budget"
                continue
            # Consult the delayed side and management path only once funded.
            rec.update(status="sent", qty=qty, risk_cents=unit * qty)
            sent += 1
            path = paths[day, row.s, side, self.delay]
            changes = _realize(rec, row, path, t, p, self.deterministic)
            if changes is None:
                # A missing committed leg occupies this session and locks later sessions.
                self.locked = True
                free = 82_800
                partial += rec["known_net_cents"]
                continue
            free, halt = rec["release_s"], bool(rec["gap"])
            n += 1
            units += qty
            gross += rec["gross_cents"]
            cost += rec["cost_cents"]
            if matched is not None:
                other = rec["matched_dynamic_cents"]
                matched = None if other is None else matched + other
            bottom = self.balance - rec["mae_cents"]
            worst_mark = min(worst_mark, bottom)
            self.marked_dd = max(self.marked_dd, self.marked_peak - bottom, rec["drawdown_cents"])
            self.marked_peak = max(self.marked_peak, self.balance + rec["mfe_cents"])
            # Group coincident fills before changing the settlement high-water mark.
            for change in changes:
                self.balance += change
                worst_close = min(worst_close, self.balance)
                self.settled_peak = max(self.settled_peak, self.balance)
                self.settled_dd = max(self.settled_dd, self.settled_peak - self.balance)
            rec["balance_cents"] = self.balance
        if self.balance - opening != gross - cost:
            raise ArithmeticError("Daily balance does not reconcile")

        def priced(value):
            return None if self.locked else value

        self.daily.append(
            dict(
                date=day,
                policy=self.name,
                scenario=self.delay,
                sent=sent,
                n=priced(n),
                contracts=priced(units),
                known_n=n,
                known_net_cents=gross - cost + partial,
                net_cents=priced(gross - cost),
                gross_cents=priced(gross),
                cost_cents=priced(cost),
                matched_dynamic_cents=priced(matched),
                balance_cents=priced(self.balance),
                peak_deficit_cents=priced(opening - worst_mark),
                settled_deficit_cents=priced(opening - worst_close),
                below_floor=priced(int(worst_mark < FLOOR)),
                marked_drawdown_cents=priced(self.marked_dd),
                settled_drawdown_cents=priced(self.settled_dd),
            )
        )

    def describe(self):
        actual = [r for r in self.records if r["status"] == "sent"]
        priced = [r for r in actual if "net_cents" in r]
        cash = sum(r["known_net_cents"] for r in actual)
        info = dict(
            complete=not self.locked,
            approvals=len(self.records),
            sent=len(actual),
            routing=dict(Counter(x["status"] for x in self.records)),
            known_n=len(priced),
            known_net_cents=cash,
            unknown=len(actual) - len(priced),
        )
        if self.locked:
            return dict(
                info,
                **{
                    key: None
                    for key in (
                        "n contracts active one_to_three gross_cents cost_cents net_cents ending_cents "
                        "marked_drawdown_cents settled_drawdown_cents worst_day_cents worst_trade_cents "
                        "worst_marked_day_cents worst_mae_cents over_reserve interim_over_reserve "
                        "days_over_budget marked_days_over_budget marked_days_below_floor "
                        "open_seconds contract_seconds gaps qty early_targets learned_trails matched_dynamic_cents"
                    ).split()
                },
            )

        def total(key):
            return sum(x[key] for x in priced)

        fixed = [r["matched_dynamic_cents"] for r in self.daily]
        if cash != self.balance - START or cash != total("gross_cents") - total("cost_cents"):
            raise ArithmeticError("Whole account cash mismatch")
        return dict(
            info,
            n=len(priced),
            contracts=total("qty"),
            qty={str(q): sum(r["qty"] == q for r in priced) for q in (1, 2, 3)},
            active=sum(x["n"] > 0 for x in self.daily),
            one_to_three=sum(1 <= x["n"] <= 3 for x in self.daily),
            gross_cents=total("gross_cents"),
            cost_cents=total("cost_cents"),
            net_cents=cash,
            ending_cents=self.balance,
            settled_drawdown_cents=self.settled_dd,
            marked_drawdown_cents=self.marked_dd,
            worst_day_cents=min(x["net_cents"] for x in self.daily),
            worst_trade_cents=min((r["net_cents"] for r in priced), default=None),
            worst_mae_cents=max((r["mae_cents"] for r in priced), default=None),
            worst_marked_day_cents=-max(x["peak_deficit_cents"] for x in self.daily),
            days_over_budget=sum(x["settled_deficit_cents"] > DAY for x in self.daily),
            marked_days_over_budget=sum(x["peak_deficit_cents"] > DAY for x in self.daily),
            marked_days_below_floor=sum(x["below_floor"] for x in self.daily),
            over_reserve=sum(-x["net_cents"] > x["risk_cents"] for x in priced),
            interim_over_reserve=sum(x["mae_cents"] > x["risk_cents"] for x in priced),
            gaps=total("gap"),
            open_seconds=total("open_seconds"),
            contract_seconds=total("contract_seconds"),
            early_targets=sum(r.get("early_reason") == "target" for r in priced),
            learned_trails=sum(r["runner"] == "trail" and r["touch_s"] is not None for r in priced)
            if not self.deterministic and PLANS[self.name].manager in ("dynamic", "split")
            else 0,
            matched_dynamic_cents=None if None in fixed else sum(fixed),
        )


def _compare(control, alternative):
    """Split revaluation, size and occupancy on two independently funded books."""

    def sent(book):
        return {(r["date"], r["s"], r["side"]): r for r in book.records if r["status"] == "sent"}

    a, b = sent(control), sent(alternative)
    info = dict(
        control=control.name,
        alternative=alternative.name,
        complete=not (control.locked or alternative.locked),
    )
    if not info["complete"]:
        return dict(info, delta_cents=None)
    common = a.keys() & b.keys()
    added, displaced = b.keys() - common, a.keys() - common
    delta = alternative.balance - control.balance
    out = dict(
        info,
        delta_cents=delta,
        common=len(common),
        added=len(added),
        displaced=len(displaced),
        changed_qty=sum(a[k]["qty"] != b[k]["qty"] for k in common),
        added_cents=sum(b[k]["net_cents"] for k in added),
        displaced_cents=sum(a[k]["net_cents"] for k in displaced),
    )
    fixed = [x["matched_dynamic_cents"] for x in a.values()]
    out["matched_delta_cents"] = None if None in fixed else sum(fixed) - (control.balance - START)
    # Even if one displaced hypothetical order lacks a price, a common
    # revaluation may remain possible. Never credit it with zero.
    out["management_cents"] = out["size_cents"] = None
    if all(a[k]["matched_dynamic_cents"] is not None for k in common):
        out["management_cents"] = sum(
            a[k]["matched_dynamic_cents"] - a[k]["net_cents"] for k in common
        )
        out["size_cents"] = sum(b[k]["net_cents"] - a[k]["matched_dynamic_cents"] for k in common)
        if (
            delta
            != out["management_cents"]
            + out["size_cents"]
            + out["added_cents"]
            - out["displaced_cents"]
        ):
            raise ArithmeticError("Funded comparison does not reconcile")
    return out


def _frame(rows, columns=None):
    data = pd.DataFrame.from_records(rows, columns=columns)
    for k in data:
        if k not in TEXT:
            data[k] = data[k].astype("Int64" if data[k].isna().any() else "int64")
    return data


def replay(days, events, paths, scores, loader, *, deterministic=False):
    """Return an approved-order ledger, full daily panel and integer-cents account summaries.

    Supply only evaluation events, paths and scores. loader(day) returns the
    raw ES tape with observed seconds and prices in points as its first columns.
    """
    days = list(days)
    groups, lookup = _row_index(events, paths, scores, days)
    if type(deterministic) is not bool:
        raise ValueError("Expected a boolean management selection")
    if deterministic:
        flags = [f"{k}_{side}_trail" for k in ("n", "z") for side in ("long", "short")]
        if not scores[flags].eq(1).all().all():
            raise ValueError("Unconditional trailing requires all trail flags")
    books = {(k, d): _Book(k, d, deterministic) for k in POLICIES for d in DELAYS}
    for day in days:
        offers = groups[day]
        t = p = None
        if offers:
            t, points = _tape(np.asarray(loader(day)))
            p = (points * 4).astype(np.int64)
            for row in offers:
                _mark(t, p, row.s, row.mark)
        for book in books.values():
            book.session(day, offers, lookup, t, p)
    accounts = dict(
        policies={k: {str(d): books[k, d].describe() for d in DELAYS} for k in POLICIES},
        comparisons={
            f"{b}_vs_{a}": {str(d): _compare(books[a, d], books[b, d]) for d in DELAYS}
            for a, b in MATCHED.items()
        },
    )
    ledger = _frame([r for b in books.values() for r in b.records], FIELDS)
    daily = _frame([r for b in books.values() for r in b.daily])
    return ledger, daily, accounts
