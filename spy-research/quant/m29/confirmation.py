"""Decouple an expensive round trip from the five-minute forecast refresh.

All decision surfaces are functions of the completed price prefix. Re-evaluations
can exit an existing position but cannot retroactively alter an entry or fill.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..m28.execution import expected_cost


def lag(a, k=1, fill=0.0):
    if k < 0:
        raise ValueError("causal delays must be nonnegative")
    if k == 0:
        return a.copy()
    x = np.full_like(a, fill)
    x[:, k:] = a[:, :-k]
    return x


def dense(panel, signal):
    y = np.zeros((len(panel.dates), 390), dtype=signal.dtype)
    y[:, panel.times] = np.where(panel.valid, signal, 0)
    return y


def signals(panel, q, entry="now", multiplier=1.0):
    """q is the long and short gross forecast in dollars per share, before costs."""
    if q.shape != (*panel.valid.shape, 2):
        raise ValueError("unexpected score axes")
    price = panel.spot
    target = expected_cost(price, panel.risk)
    bet = np.where(q[:, :, 0] > q[:, :, 1], 1, -1)
    edge = q.max(-1)
    valid = panel.valid & np.isfinite(q).all(-1) & np.isfinite(target)
    vote = np.where(valid & (edge > target * multiplier), bet, 0)
    # Require a prior same-direction reading and reconfirm today, within 10m.
    same = (lag(vote) == bet) | (lag(vote, 2) == bet)
    momentum = panel.features["vwap_dist"] * bet
    direction = panel.features["session_move"] * bet
    if entry == "now":
        check = True
    elif entry == "repeat":
        check = same
    elif entry == "sequence":
        check = (lag(vote) == bet) & (lag(vote, 2) == bet)
    elif entry == "recent":
        check = np.zeros_like(vote, bool)
    elif entry == "vwap":
        check = momentum > 0
    elif entry == "price":
        check = (momentum > 0) & (direction > 0)
    elif entry == "recover":
        check = same & (momentum > 0)
    elif entry == "agree":
        check = (momentum > 0) & (direction > 0) & same
    elif entry == "neutral":
        check = (momentum < 0) & (direction < 0)
    elif entry == "fade":
        check = momentum < 0
    elif entry == "smooth":
        raw = (q[:, :, 0] - q[:, :, 1]) / panel.risk / 2
        filtered = (raw + lag(raw) + lag(raw, 2)) / 3
        check = filtered * bet * panel.risk > target
    else:
        raise ValueError(entry)
    if entry == "recent":
        for k in range(1, 7):
            check |= lag(vote, k) == bet
    return vote, check & (vote != 0), target


def plan(panel, q, entry="now", exit="reverse", multiplier=1.0, *, horizon=390, stop=1.0):
    vote, allowed, cost = signals(panel, q, entry, multiplier)
    d, k = np.nonzero(allowed & (panel.times <= 359))
    z = pd.DataFrame(
        dict(
            day=d,
            t=panel.times[k],
            side=vote[d, k],
            risk=panel.risk[d, k] * stop,
            hold=horizon,
            spot=panel.spot[d, k],
            forecast=q[d, k].max(-1),
            cost_est=cost[d, k],
            edge_R=q[d, k].max(-1) / panel.risk[d, k],
        )
    )
    ctl = {}
    if exit == "hold":
        return z, ctl
    for name, side in [("long", 1), ("short", -1)]:
        lose = vote == -side
        if exit == "reverse":
            action = lose
        elif exit == "repeat":
            action = lose & (lag(lose, fill=False) | lag(lose, 2, fill=False))
        elif exit == "soft":
            against = side * (q[:, :, 0] - q[:, :, 1]) < 0.0
            action = lose | (against & lag(against) & lag(against, 2))
        elif exit == "vwap":
            action = (panel.features["vwap_dist"] * side < 0) & ((panel.times + 1) % 30 == 0)
        elif exit == "dual":
            action = lose & (panel.features["vwap_dist"] * side < 0)
        else:
            raise ValueError(exit)
        ctl[f"exit_{name}"] = dense(panel, action)
    return z, ctl
