"""V14 economic decisions and continuous MES account replay."""

import numpy as np
import pandas as pd

from . import m13_account as core
from .m2_sim import USD
from .m12_account import ID as ID
from .m12_account import SCENARIOS as SCENARIOS

POLICIES = ("model", "market", "clock", "rule", "inverse", "shadow")
SIGNALS = {"model": "signed_r", "market": "market_r", "clock": "clock_r"}
BASE = SCENARIOS["normal"][1] / 100
summarize = core.summarize
verdict = core.verdict
ordered = core.ordered


def decision(signed, pts):
    """Evaluate only at reference costs, even in the adverse replay."""
    signed, pts = np.asarray(signed, float), np.asarray(pts, float)
    if (
        signed.ndim != 1
        or signed.shape != pts.shape
        or not np.isfinite(signed).all()
        or not np.isfinite(pts).all()
        or ((pts < 8) | (pts > 20) | (pts % 0.25 != 0)).any()
    ):
        raise ValueError("One finite forecast and valid risk per observation required")
    delta = signed * (USD * pts)
    # Treat roundoff at exactly break-even as zero. Never trade on a tie.
    best = np.where(signed < 0, -1, 1).astype(np.int8)
    approve = np.where(abs(delta) - BASE > 1e-12, best, 0).astype(np.int8)
    return best, approve, delta


def gate(panel):
    result = {}
    for policy, field in SIGNALS.items():
        best, side, delta = decision(panel[field], panel.pts)
        if policy == "model":
            result.update(
                best_side=best,
                v14_side=side,
                edge_r=abs(panel.signed_r),
                p_long=delta - BASE,
                p_short=-delta - BASE,
                score=(abs(delta) - BASE) / (USD * panel.pts),
            )
        else:
            result[policy + "_side"] = best
    return pd.concat(
        [panel, pd.DataFrame(result, index=panel.index)], axis=1, verify_integrity=True
    )


def route(panel, policy, scenario, *, log=None):
    if policy not in POLICIES or scenario not in SCENARIOS:
        raise ValueError("Unknown policy or execution")
    if panel.duplicated(ID).any():
        raise ValueError("Nonunique event")
    field = SIGNALS.get(policy, "signed_r")
    _, side, _ = decision(panel[field], panel.pts)
    if field == "signed_r" and not np.array_equal(panel.v14_side, side):
        raise ValueError("Mismatched activity decision")
    # Reuse the established position, cash and settlement controls. The only
    # V13 signal consumed by that router is replaced here for every replay.
    q = panel.copy(deep=False)
    q["v13_side"] = side
    q["edge_r"] = abs(q[field])
    proxy = "model" if policy in SIGNALS else policy
    book = core.route(q, proxy, scenario, log=log, causal_status=True, extra_exits=("opposite",))
    book["policy"] = policy
    return book


def settled_prefix(book):
    """Stop reporting verified results on the first unobserved settlement.

    Later trades remain available only as a diagnostic continuation. The first
    incomplete position contributes neither an invented zero return nor a cash
    balance that would implicitly value that position.
    """
    if not book[["date", "trigger"]].equals(
        book[["date", "trigger"]].sort_values(["date", "trigger"])
    ):
        raise ValueError("Unordered book")
    bad = np.flatnonzero(book.reason.eq("unresolved"))
    first = int(bad[0]) if len(bad) else len(book)
    closed = book.iloc[:first]
    closed = closed[closed.reason.ne("cancel")]
    if not np.isfinite(closed.net.to_numpy(float)).all():
        raise ValueError("Nonfinite realized P&L")
    net = round(float(closed.net.sum()), 2)
    return dict(
        first_missing=book.iloc[first].date if len(bad) else None,
        trigger=int(book.iloc[first].trigger) if len(bad) else None,
        completed=len(closed),
        net=net,
        ending=None if len(bad) else round(core.START + net, 2),
        later_attempts=len(book) - first - 1 if len(bad) else 0,
    )
