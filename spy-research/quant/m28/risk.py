"""Test sizing and structure-aware protection on frozen raw integrated decisions.

A weight scales the notional ceiling and initial loss cap together. A fill may lose
more than the initial protection estimate. Zero orders are always permitted.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from . import learning
from .context import prices
from .execution import Config, expected_cost, simulate

RESEARCH = Config(position_risk=150.0, daily_risk=300.0)
AGGRESSIVE = Config(position_risk=225.0, daily_risk=450.0)


def volweight(sig, mode):
    if mode == "equal":
        return np.ones_like(sig)
    if mode == "light":
        return np.sqrt(0.01 / sig).clip(0.5, 1.0)
    if mode == "full":
        return (0.01 / sig).clip(0.35, 1.0)
    raise ValueError(mode)


def size(orders, sig, config=RESEARCH, mode="light", hurdle=False, parts=1):
    """Preserve the reference opportunity list. Optionally veto unaffordable low edges."""
    df = orders.copy()
    df["parts"] = parts
    df["weight"] = volweight(sig[df.day.to_numpy(int)], mode)
    df["budget_cost"] = expected_cost(
        df.spot.to_numpy(), df.risk.to_numpy(), parts, config, df.weight.to_numpy()
    )
    df["budget_edge"] = df.forecast - df.budget_cost
    if hurdle:
        df = df[df.budget_edge > 0].copy()
    return df.reset_index(drop=True)


def controls(env, predictions, policy="static"):
    """Use only completed prices. A new resting stop may tighten but never loosen."""
    if policy == "static":
        return {}
    if policy not in ("reversal", "support", "failed", "warning", "structural"):
        raise ValueError(policy)
    z = env.zones
    panel = env.panel
    ix = panel.times
    c = panel.spot
    pred = predictions.raw[:, :, 2, :]
    # Adaptive decisions use similar thresholds to entry, avoiding a flickering vote.
    hurdle = expected_cost(panel.spot, panel.risk)
    ctl = {}
    for key, opposite, side, level in [("long", 1, 1, "support"), ("short", 0, -1, "resistance")]:
        pivot = z[level][:, ix]
        strength = z["strength"][:, ix]
        ref = z["pivot"][:, ix]
        width = z["width"][:, ix]
        failed = (
            (z["direction"][:, ix] == -side)
            & (z["status"][:, ix] >= 2)
            & (z["event_age"][:, ix] <= 5)
        )
        adverse = pred[:, :, opposite] > hurdle
        through = (c - ref) * side < -width
        # Fresh evidence against the trade is more compelling than simple proximity.
        if policy in ("reversal", "warning", "failed", "structural"):
            if policy == "reversal":
                flag = adverse
            elif policy == "failed":
                flag = adverse & (failed | through)
            else:
                flag = adverse & failed & through
            exit_signal = np.zeros_like(env.data["valid"])
            exit_signal[:, ix] = flag & panel.valid
            ctl["exit_" + key] = exit_signal
        if policy in ("support", "warning", "structural"):
            # Buffer outside the clustered level, respect a minimum 0.5R from current
            # price and wait until the confirmed anchor itself is behind the position.
            stop = pivot - side * np.maximum(width, 0.20 * panel.risk)
            allow = (pivot > 0.0) & ((c - stop) * side > 0.50 * panel.risk) & panel.valid
            if policy == "warning":
                allow &= (pred[:, :, opposite] >= 0.0) & (strength > 0.0)
            elif policy == "structural":
                allow &= adverse & through
            stop_signal = np.zeros_like(env.data["bars"][:, :, 0])
            stop_signal[:, ix] = np.where(allow, stop, 0.0)
            ctl["stop_" + key] = stop_signal
    return ctl


def plan(
    env,
    predictions,
    *,
    config=RESEARCH,
    mode="light",
    hurdle=False,
    policy="static",
    parts=1,
    hold=90,
):
    o, _ = learning.apply(env.panel, predictions, management="fixed", calibrated=False)
    sig = prices(env.data)[-1]
    df = size(o, sig, config, mode, hurdle, parts)
    df["hold"] = hold
    if parts > 1:
        df["first"] = 1.25 * df.risk
        if parts > 2:
            df["second"] = 2.5 * df.risk
        df["activate"] = 1.5 * df.risk
        df["trail"] = 1.5 * df.risk
    ctl = controls(env, predictions, policy)
    return df, ctl


def dev(folder):
    from .benchdev import stats
    from .models import forecast, research

    env = research(folder, 2021)
    pred, _ = forecast(env, 2021)
    xs = []
    sizing = [
        (cfg, mode, gate, "static", 1)
        for cfg in (Config(), RESEARCH, AGGRESSIVE)
        for mode in ("equal", "light", "full")
        for gate in (False, True)
    ]
    exits = [
        (RESEARCH, "light", False, policy, parts)
        for policy in ("reversal", "support", "failed", "warning", "structural")
        for parts in (1, 3)
    ]
    for cfg, mode, gate, policy, parts in sizing + exits:
        o, ctl = plan(env, pred, config=cfg, mode=mode, hurdle=gate, policy=policy, parts=parts)
        r = simulate(env.data, o, cfg, ctl)
        s = simulate(env.data, o, replace(cfg, slip=0.02, delay=3), ctl)
        a = stats(r)
        t = r.trades
        bad = o.budget_edge.to_numpy()[t.order_id] < 0
        xs.append(
            dict(
                risk=cfg.position_risk,
                mode=mode,
                gate=gate,
                exit=policy,
                parts=parts,
                **a,
                stress=round(s.summary["net"]),
                stress_dd=round(s.summary["marked_drawdown"]),
                weak=int(bad.sum()),
                weak_pnl=round(t.net[bad].sum()),
                qty=round(t.qty.mean(), 2),
                average_reserve=round(t.reserve.mean(), 2),
                worst=round(r.daily.net.min()),
            )
        )
    df = pd.DataFrame(xs)
    df.to_csv(folder / "riskdev.csv", index=False)
    print(
        df[
            [
                "risk",
                "mode",
                "gate",
                "exit",
                "parts",
                "trades",
                "net",
                "dd",
                "sharpe",
                "stress",
                "no5",
                "weak",
                "weak_pnl",
            ]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    dev(Path(sys.argv[1]))
