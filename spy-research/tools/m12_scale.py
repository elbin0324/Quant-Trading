"""Secondary three-MES exit comparisons on the V12 decision stream."""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m4_account import START, daily_pnl, fills, interval
from quant.m9_three import combine, realized_drawdown
from quant.m12_account import ID, RISK_FIELDS, SCENARIOS, account_stats, intent
from quant.m12_execution import DELAYS, three_legs

PLANS = ("base", "ladder", "ratchet")
_FIELDS = [
    *ID,
    "side",
    "entry_s",
    "exit_s",
    "reason",
    "gross",
    "net",
    "cost",
    *RISK_FIELDS,
    "first_s",
    "second_s",
    "first_net",
    "second_net",
    "last_net",
    "first_target",
    "second_target",
    "earlier_stops",
]


@dataclass
class _Book:
    cash: int = int(100 * START)
    day: str = ""
    daily: int = 0
    released: int = 0
    rows: list = field(default_factory=list)

    def accepts(self, row, fee):
        if row.date != self.day:
            self.day, self.daily, self.released = row.date, 0, 0
        risk = 3 * (int(500 * row.pts) + fee)
        return row.trigger >= self.released and risk <= min(
            24_000, 30_000 + self.daily, self.cash - 2_000_000
        )

    def record(self, event):
        self.rows.append(event)
        reason = event["reason"]
        self.released = 82800 if reason in ("gap", "unresolved") else event["exit_s"]
        if reason not in ("cancel", "unresolved"):
            value = round(100 * event["net"])
            self.cash += value
            self.daily += value


def _settlements(t, p, row, prefix, fee):
    """Only dispatched offers reach fill lookup. Check the baseline against its stored path."""
    choices = three_legs(t, p, row, DELAYS[prefix])
    base = choices["base"][0]
    side = "long" if row.side == 1 else "short"
    for name in ("entry_s", "exit_s", "reason", "gross"):
        key = f"{prefix}_entry_s" if name == "entry_s" else f"{prefix}_{side}_{name}"
        saved = getattr(row, key)
        if not (pd.isna(saved) if base[name] is None else base[name] == saved):
            raise ValueError(f"Three-contract entry or baseline disagrees with {key}")
    result = {}
    for plan, legs in choices.items():
        event = combine(t, p, row, legs, fee)
        if event["exit_s"] > base["exit_s"]:
            raise ValueError("A partial exit extended a baseline trade")
        result[plan] = dict(
            event,
            **{k: getattr(row, k) for k in ID},
            side=row.side,
            first_target=legs[0]["reason"] == "target",
            second_target=legs[1]["reason"] == "target",
            earlier_stops=sum(
                a["reason"] == "stop" and a["exit_s"] < b["exit_s"]
                for a, b in zip(legs, choices["ladder"], strict=True)
            ),
        )
    return result


def _replay(panel, days, data, policy="v12"):
    if policy not in ("v12", "always", "research"):
        raise ValueError("Expected v12, always or research")
    side = panel.research_side.to_numpy() if policy == "research" else intent(panel, policy)
    if not np.isin(side, [-1, 0, 1]).all() or not set(panel.date).issubset(days):
        raise ValueError("Expected valid actions on the scheduled calendar")
    labels = [
        f"{prefix}_{side}_{key}"
        for prefix in DELAYS
        for side in ("long", "short")
        for key in ("reason", "exit_s", "gross")
    ]
    fields = [*ID, "mark", "pts", "n_entry_s", "z_entry_s", *labels]
    orders = panel.loc[side != 0, fields].assign(side=side[side != 0])
    if (
        orders.duplicated(["date", "s", "d"]).any()
        or not orders.pts.between(3, 20).all()
        or (orders.pts % 0.25).any()
    ):
        raise ValueError("Expected one action per parent and tick-aligned stop widths")
    orders = orders.sort_values(["date", "trigger", "s", "d"])
    books = {scenario: {name: _Book() for name in PLANS} for scenario in SCENARIOS}
    fixed = {scenario: {name: [] for name in PLANS[1:]} for scenario in SCENARIOS}
    for day, group in orders.groupby("date", sort=False):
        tape = None
        for row in group.itertuples(index=False):
            for scenario, (prefix, fee) in SCENARIOS.items():
                accounts = books[scenario]
                admitted = [name for name, book in accounts.items() if book.accepts(row, fee)]
                if not admitted:
                    continue
                if tape is None:
                    raw = read(data / f"{day}.npy")
                    tape = raw[:, 0].astype(int), np.ascontiguousarray(raw[:, 1])
                outcomes = _settlements(*tape, row, prefix, fee)
                for name in admitted:
                    accounts[name].record(outcomes[name])
                if "base" in admitted:
                    for name, events in fixed[scenario].items():
                        events.append(outcomes[name])
    routed = {}
    for scenario, plans in books.items():
        routed[scenario] = {}
        for name, book in plans.items():
            rows = pd.DataFrame(book.rows, columns=_FIELDS)
            if round(100 * rows.net.sum()) + int(START * 100) != book.cash:
                raise ArithmeticError("Three-contract account does not balance")
            routed[scenario][name] = rows
        fixed[scenario] = {
            name: pd.DataFrame(rows, columns=_FIELDS) for name, rows in fixed[scenario].items()
        }
    return routed, fixed


def _stats(rows, days):
    result = account_stats(rows, days)
    priced = fills(rows)
    for name in ("first_target", "second_target", "earlier_stops"):
        result[name] = int(priced[name].sum())
    result["settlement_drawdown"] = realized_drawdown(priced)
    return result


def _change(rows, base, days):
    if rows.reason.eq("unresolved").any() or base.reason.eq("unresolved").any():
        return dict(change=None, ci=None)
    diff = daily_pnl(rows, days) - daily_pnl(base, days)
    return dict(change=round(float(diff.sum()), 2), ci=interval(diff, days))


def study(panel, days, policy="v12", *, data=Path("data/m2")):
    """Compare exits on fixed baseline entries and with each account routed independently."""
    routed, fixed = _replay(panel, days, data, policy)
    out = {}
    for scenario, plans in routed.items():
        base = plans["base"]
        out[scenario] = {"base": {"account": _stats(base, days)}}
        for name in PLANS[1:]:
            rows, anchor = plans[name], fixed[scenario][name]
            if not anchor[ID].equals(base[ID]) or not anchor.entry_s.equals(base.entry_s):
                raise ValueError("Fixed comparison changed its entries")
            common = len(fills(rows)[ID].merge(fills(base)[ID], on=ID, validate="1:1"))
            direct = _change(anchor, base, days)
            routed_change = _change(rows, base, days)
            effect = None
            if direct["change"] is not None and routed_change["change"] is not None:
                effect = round(routed_change["change"] - direct["change"], 2)
            out[scenario][name] = dict(
                account=_stats(rows, days),
                fixed=_stats(anchor, days),
                shared_fills=common,
                fixed_change=direct,
                routed_change=routed_change,
                availability_change=effect,
            )
    return out
