"""Attribute position-size and risk-limit changes on existing V21 and V22 ledgers."""

from collections import Counter
from typing import NamedTuple

import pandas as pd

CHANGES = (
    ("full_static", "full_fixed120"),
    ("full_dynamic", "full_runner120"),
    ("full_fixed120", "full_fixed240"),
    ("full_runner120", "full_runner240"),
    ("full_split120", "full_split240"),
)
COST = {6: 372, 12: 622}


class _Trade(NamedTuple):
    units: int
    runner: int
    early: int | None
    value: int


def _int(x):
    if pd.isna(x) or int(x) != x:
        raise ValueError("Expected integer ticks, quantities or cents")
    return int(x)


def _trade(row):
    """One early leg replaces one runner. Its effect is their signed value difference."""
    qty = _int(row.qty)
    fee = COST[row.scenario]
    split = row.policy.startswith("full_split") and qty >= 2
    cap = 24000 if row.policy.endswith("240") else 12000
    reserve = qty * (125 * _int(row.r) + fee)
    if (
        row.side not in (1, -1)
        or not 1 <= qty <= 3
        or (row.policy in ("full_static", "full_dynamic") and qty != 1)
        or _int(row.early_qty) != int(split)
        or reserve != row.risk_cents
        or reserve > cap
        or _int(row.cost_cents) != qty * fee
    ):
        raise ValueError("Invalid quantity, risk or cost")

    def unit(ticks):
        return 125 * int(row.side) * (_int(ticks) - _int(row.entry)) - fee

    runner = unit(row.exit)
    early = unit(row.early_exit) if split else None
    value = qty * runner if early is None else (qty - 1) * runner + early
    if value != row.net_cents or value + qty * fee != row.gross_cents:
        raise ArithmeticError("Per-contract prices do not recover the booked cash")
    return _Trade(qty, runner, early, value)


def _compare(first, last, delay, left, right):
    if left.keys() != right.keys() or any(left[k].r != right[k].r for k in left):
        raise ValueError("Sizing comparisons require identical entry approvals")
    a = {k: r for k, r in left.items() if r.status == "sent"}
    b = {k: r for k, r in right.items() if r.status == "sent"}
    complete = all(pd.notna(r.net_cents) for orders in (a, b) for r in orders.values())
    result = dict(
        control=first,
        alternative=last,
        complete=complete,
        approvals=len(left),
        supported=bool(a or b) and complete,
    )
    if not complete:
        return dict(result, delta_cents=None)
    common = a.keys() & b.keys()
    added = b.keys() - common
    displaced = a.keys() - common
    x = {k: _trade(r) for k, r in a.items()}
    y = {k: _trade(r) for k, r in b.items()}
    qty = cost = size = partial = resized = switched = distinct = 0
    for k in common:
        old, new = x[k], y[k]
        if (
            old.runner != new.runner
            or any(
                getattr(a[k], f) != getattr(b[k], f)
                for f in ("entry_s", "entry", "exit_s", "exit", "runner", "reason")
            )
            or (old.early is not None and new.early is not None and old.early != new.early)
        ):
            raise ValueError("A common exposure has inconsistent management")
        change = new.units - old.units
        qty += change
        cost += COST[delay] * change
        size += change * old.runner
        resized += int(change != 0)
        # Changing quantity can enable or disable the first sale. Keep its
        # contribution separate from adding another copy of the runner.
        if (old.early is None) != (new.early is None):
            switched += 1
            leg = old.runner - old.early if new.early is None else new.early - new.runner
            distinct += int(leg != 0)
            partial += leg
    added_value = sum(y[k].value for k in added)
    displaced_value = sum(x[k].value for k in displaced)
    delta = sum(v.value for v in y.values()) - sum(v.value for v in x.values())
    if delta != size + partial + added_value - displaced_value:
        raise ArithmeticError("Risk attribution mismatch")
    # Separate truly unaffordable single lots from changing daily cash and
    # opportunity timing. The former is a necessary old-cap rejection.
    high = {k for k in added if 125 * _int(right[k].r) + COST[delay] > 12000}
    return dict(
        result,
        delta_cents=delta,
        common=len(common),
        changed_qty=resized,
        qty_change=qty,
        size_gross_cents=size + cost,
        size_cost_cents=cost,
        size_cents=size,
        partial_switches=switched,
        partial_distinct=distinct,
        partial_cents=partial,
        added=len(added),
        added_cents=added_value,
        added_over_old_cap=len(high),
        added_over_old_cap_cents=sum(y[k].value for k in high),
        displaced=len(displaced),
        displaced_cents=displaced_value,
        added_prior_status=dict(Counter(left[k].status for k in sorted(added))),
        displaced_new_status=dict(Counter(right[k].status for k in sorted(displaced))),
    )


def risk(ledger):
    """Decompose higher limits at common orders and reconcile the rerouted difference."""
    if ledger.duplicated(["date", "s", "policy", "scenario"]).any():
        raise ValueError("Duplicate funded decision clock")
    if not ledger.scenario.isin(COST).all():
        raise ValueError("Expected delay 6 or 12")
    entries = {}
    for key, frame in ledger.groupby(["policy", "scenario"], sort=False):
        entries[key] = {(r.date, r.s, r.side): r for r in frame.itertuples(index=False)}
    return dict(
        comparisons={
            f"{b}_vs_{a}": {
                str(z): _compare(a, b, z, entries.get((a, z), {}), entries.get((b, z), {}))
                for z in COST
            }
            for a, b in CHANGES
        }
    )
