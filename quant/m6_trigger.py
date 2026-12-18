"""One simulated MES account for the separate trigger-time comparison."""

import numpy as np
import pandas as pd

from .m6_account import SCENARIOS
from .m6_exit import PLANS
from .m6_panel import META, PATH


def orders(a, policy, scenario):
    """Visit observable positive offers in trigger order. A new fill clears old setups."""
    pre, fee = SCENARIOS[scenario]
    score = a[{"joint": "score", "prior": "prior"}[policy]].to_numpy(float)
    if not np.isfinite(score).all() or not a.plan.isin(PLANS).all():
        raise ValueError("Invalid scores or plans")
    b = a.loc[score > 0].copy()
    b["score"] = score[score > 0]
    b["order"] = b.plan.map({p: i for i, p in enumerate(PLANS)})
    b.sort_values(
        ["date", "trigger", "score", "s", "order"],
        ascending=[True, True, False, True, True],
        inplace=True,
        ignore_index=True,
    )
    if (b.trigger < b.s).any() or b.duplicated(["date", "s", "plan"]).any():
        raise ValueError("Offer precedes contact or repeats a plan")
    b["risk"] = (500 * b.pts).round().astype(int) + fee
    # The trigger never changes with execution latency. Only observe the
    # outcome of a selected order, blocking all offers while unavailable.
    day = None
    balance = 3_000_000
    selected = []
    decisions = b[["date", "s", "trigger", "risk"]]
    for i, (date, contact, trigger, risk) in enumerate(
        decisions.itertuples(index=False, name=None)
    ):
        if day != date:
            day = date
            ready = fills = daily = 0
        if (
            contact < ready
            or fills >= 3
            or balance < 2_000_000
            or risk > min(12_000, 30_000 + daily)
        ):
            continue
        reason = b.at[i, pre + "reason"]
        end = b.at[i, pre + "exit_s"]
        if not trigger < end <= 82800:
            raise ValueError("Invalid order chronology")
        selected.append(i)
        if reason in ("unresolved", "cancel"):
            ready = 82800
            continue
        if reason not in ("stop", "trail", "target", "time", "gap"):
            raise ValueError("Invalid order outcome")
        net = round(100 * b.at[i, pre + "gross"]) - fee
        fills += 1
        daily += net
        balance += net
        ready = 82800 if reason == "gap" else end + 300

    out = b.iloc[selected][[*META, "plan", "trigger_mark", "score", "risk"]].reset_index(drop=True)
    result = b.iloc[selected][[pre + k for k in PATH]].reset_index(drop=True)
    result.columns = PATH
    out = pd.concat([out, result], axis=1)
    if not np.array_equal(out.trigger_s, b.iloc[selected].trigger):
        raise ValueError("Unexpected execution trigger")
    out["policy"], out["scenario"] = policy, scenario
    out["risk"] /= 100
    out["cost"] = np.where(out.reason.isin(["cancel", "unresolved"]), 0, fee / 100)
    out["net"] = (out.gross - out.cost).round(2)
    out["balance"] = (30000 + out.net.fillna(0).cumsum()).round(2)
    if round(out.net.sum() * 100) != balance - 3_000_000 or out.duplicated(["date", "s"]).any():
        raise ValueError("Balance discrepancy or reused contact")
    return out
