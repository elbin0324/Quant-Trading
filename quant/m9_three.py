"""Settle three whole MES on a common delayed entry and observed ES marks."""

from math import isfinite

import numpy as np

from .m2_sim import USD
from .m5_exits import TICK


def combine(t, p, row, legs, fee):
    """Mark each of three contracts until its own exit, then keep its realized gain.

    Each slot represents one whole contract. Identical instructions and
    simultaneous fills are allowed. fee is round-trip cents per contract.
    """
    if len(legs) != 3 or len(t) != len(p) or row.side not in (-1, 1):
        raise ValueError("Expected three legs, one side and an aligned tape")
    if not isfinite(fee) or fee < 0 or fee != int(fee):
        raise ValueError("Expected nonnegative round-trip cents per contract")
    # Preserve input order on ties. An interruption takes priority on a tie.
    ordered = sorted(legs, key=lambda x: (x["exit_s"], x["reason"] in ("gap", "unresolved")))
    first, second, last = ordered
    width, entry_s, entry = first["stop_pts"], first["entry_s"], first["entry"]
    if (
        not 0 < width <= 20
        or width % TICK
        or any(
            (x["stop_pts"], x["entry_s"], x["entry"]) != (width, entry_s, entry) for x in ordered
        )
    ):
        raise ValueError("The three legs must share an entry and stop distance")
    reason = last["reason"]
    event = dict(
        entry_s=entry_s,
        entry=entry,
        first_s=first["exit_s"],
        first_reason=first["reason"],
        second_s=second["exit_s"],
        second_reason=second["reason"],
        exit_s=last["exit_s"],
        reason=reason,
        last_reason=reason,
        risk=3 * (width * USD * 100 + fee) / 100,
        pts=width,
    )
    if any(x["reason"] == "cancel" for x in ordered):
        if (
            entry_s is not None
            or entry is not None
            or any(x["reason"] != "cancel" or x["exit_s"] != last["exit_s"] for x in ordered)
        ):
            raise ValueError("A shared entry must cancel together")
        return dict(event, cost=0, gross=0, net=0)
    if entry_s is None or entry is None or first["exit_s"] <= entry_s:
        raise ValueError("Expected exits strictly after the common entry")
    if any(x["reason"] == "unresolved" for x in ordered):
        if reason != "unresolved":
            raise ValueError("An unpriced leg must block the position through segment end")
        return dict(event, cost=0, gross=None, net=None)
    if any(x["reason"] == "gap" and x["exit_s"] != last["exit_s"] for x in ordered):
        raise ValueError("A gap must close every remaining leg")

    e, a, b, c = t.searchsorted([entry_s, first["exit_s"], second["exit_s"], last["exit_s"]])
    if c >= len(t) or t[e] != entry_s or p[e] != entry:
        raise ValueError("Missing entry or exit observation")
    one = (p[e : c + 1] - entry) * row.side * USD
    for leg, index in zip(ordered, (a, b, c), strict=True):
        if t[index] != leg["exit_s"] or p[index] != leg["exit"] or one[index - e] != leg["gross"]:
            raise ValueError("Exit does not match the selected side and tape")

    # The disjoint slices mark 3, 2, then 1 still-floating contracts.
    # Empty middle slices handle two or three fills at the same observation.
    marks = one.copy()
    marks[: a - e] *= 3
    marks[a - e : b - e] *= 2
    marks[a - e : b - e] += first["gross"]
    marks[b - e :] += first["gross"] + second["gross"]
    cents = [round(100 * x["gross"]) - fee for x in ordered]
    if round(100 * marks[-1]) - 3 * fee != sum(cents):
        raise ValueError("Three leg settlements do not reconcile")
    return dict(
        event,
        cost=3 * fee / 100,
        gross=float(marks[-1]),
        net=sum(cents) / 100,
        first_net=cents[0] / 100,
        second_net=cents[1] / 100,
        last_net=cents[2] / 100,
        low=float(marks.min()),
        high=float(marks.max()),
        intra_drawdown=float((np.maximum.accumulate(marks) - marks).max()),
    )


def realized_drawdown(rows):
    """Largest drop in realized dollars on chronological, completed positions."""
    balance = peak = worst = 0
    for r in rows.itertuples():
        if not r.first_s <= r.second_s <= r.exit_s:
            raise ValueError("Out-of-order settlements")
        changes = {}
        for when, net in (
            (r.first_s, r.first_net),
            (r.second_s, r.second_net),
            (r.exit_s, r.last_net),
        ):
            if not isfinite(net):
                raise ValueError("Unpriced leg in completed positions")
            changes[when] = changes.get(when, 0) + round(net * 100)
        if sum(changes.values()) != round(r.net * 100):
            raise ValueError("Position net disagrees with the three leg settlements")
        for change in changes.values():
            balance += change
            peak = max(peak, balance)
            worst = max(worst, peak - balance)
    return worst / 100
