"""One set of entries from two independent signals, one account and common exits."""

import numpy as np
import pandas as pd

from ..execution import expected_cost


def failure_orders(panel, observations, cfg, *, kind="failed", threshold=0.60):
    """Use only the observed failure and planned charge. No forecast vote required."""
    x = observations[kind]
    cost = expected_cost(panel.spot, panel.risk, config=cfg)
    use = (
        panel.valid
        & (panel.times >= 39)
        & (panel.times <= 359)
        & (np.abs(x) >= threshold)
        & (cost <= 0.10 * panel.risk)
    )
    d, k = np.where(use)
    return pd.DataFrame(
        dict(
            day=d,
            t=panel.times[k],
            side=np.sign(x[d, k]).astype(int),
            risk=panel.risk[d, k],
            hold=390,
            spot=panel.spot[d, k],
            cost_est=cost[d, k],
            kind="auction",
            failure=x[d, k],
        )
    )


def union(panel, model_orders, controls, failures, *, avoid_opposite=False):
    """The scheduled model takes precedence at simultaneous decision closes.

    All positions, including auction positions, use the original reversal controls.
    """
    primary = model_orders.assign(kind="model")
    other = failures.copy()
    if avoid_opposite:
        idx = other["day"].to_numpy(), other["t"].to_numpy()
        conflict = np.where(
            other["side"] > 0, controls["exit_long"][idx], controls["exit_short"][idx]
        )
        other = other.loc[~conflict]
    out = pd.concat([primary, other], ignore_index=True).drop_duplicates(["day", "t"], keep="first")
    if not out.empty:
        d, t = out.day.to_numpy(), out.t.to_numpy()
        k = np.searchsorted(panel.times, t)
        if not np.array_equal(panel.times[k], t) or not panel.valid[d, k].all():
            raise ValueError("Combined proposals use unavailable clocks")
    return out.sort_values(["day", "t"], ignore_index=True)
