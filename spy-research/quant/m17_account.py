"""Matched cash, futures and combined account replays for V17."""

import numpy as np
import pandas as pd

from . import m15_account, m16_account
from .m13_account import verdict

KEY = ["date", "s"]
POLICIES = ("momentum", "es", "breadth", "all", "combined")
PAIRS = (("breadth", "es"), ("es", "momentum"), ("combined", "all"))


def join(clock, paths, scores):
    q = clock.copy()
    for extra in (paths, scores):
        if set(q.columns).intersection(extra.columns) != set(KEY):
            raise ValueError("Only clocks should overlap")
        q = q.merge(extra, on=KEY, how="outer", validate="one_to_one", indicator=True)
        if not q._merge.eq("both").all():
            raise ValueError("Mismatched clocks")
        q = q.drop(columns="_merge")
    if not (
        q.pts.between(4, 20) & q.pts.mod(0.25).eq(0) & q["cash"].eq(q.s.between(59400, 77400))
    ).all():
        raise ValueError("Invalid stop or hours")
    return q


def projections(q, model):
    if model not in POLICIES:
        raise ValueError("Unknown policy")
    cash = q.cash.eq(1)

    def field(name):
        if model == "combined":
            return q["breadth_" + name].where(cash, q["all_" + name])
        return q[model + "_" + name]

    c, d, side = field("common"), field("direction"), field("side")
    value = c + abs(d)
    active = pd.Series(True, index=q.index) if model in ("combined", "all") else cash
    if not np.isfinite(value[active]).all() or not side.isin([-1, 0, 1]).all():
        raise ValueError("Missing forecast")
    implied = np.where(active & (value > 3.72 + 1e-12), np.sign(d), 0)
    if not np.array_equal(implied, side):
        raise ValueError("Wrong projected side")
    return side, value


def route(panel, policy, scenario):
    side, forecast = projections(panel, policy)
    return route_sides(panel, policy, scenario, side, forecast)


def route_sides(panel, policy, scenario, side, forecast):
    """Use the same funding rules for the predeclared participation diagnostic."""
    if not (
        panel.index.equals(side.index)
        and panel.index.equals(forecast.index)
        and side.isin([-1, 0, 1]).all()
        and np.isfinite(forecast[side.ne(0)]).all()
    ):
        raise ValueError("Invalid or misaligned orders")
    p = m15_account.CASES[scenario][0]
    q = panel.loc[side.ne(0)]
    # The V15 broker simulator computes risk as B plus a signed offset.
    # Here we use stop distance from fill, so there is zero offset.
    inputs = q[KEY + [p + "_entry_s", p + "_entry"]].copy()
    inputs["hit_side"] = side.loc[q.index]
    inputs["hit_gross"] = forecast.loc[q.index]
    inputs["b"] = q.pts
    inputs["visit"] = inputs["level"] = q.mark
    inputs["d"] = np.sign(q.es_return)
    for name, target in (
        ("exit_s", p + "_split_s"),
        ("exit", p + "_split"),
        ("reason", p + "_split_reason"),
        ("trigger", "trigger"),
    ):
        inputs[target] = np.where(
            inputs.hit_side.eq(1), q[f"{p}_long_{name}"], q[f"{p}_short_{name}"]
        )
    log = m15_account.route(inputs, "hit", scenario, extra_reasons=("stop",))
    meta = q[KEY + ["cash", "pts"]]
    log = log.assign(policy=policy).merge(meta, on=KEY, validate="one_to_one")
    return log


def describe(log, days):
    out = m16_account.summary(log, days)
    q = log.loc[log.date.isin(days) & log.net.notna()]
    out["cash_n"] = int(q.cash.sum())
    out["at_floor"] = int(q.pts.eq(4).sum())
    out["at_cap"] = int(q.pts.eq(20).sum())
    out["cash_net"] = round(float(q.loc[q.cash.eq(1), "net"].sum()), 2)
    return out


def evaluate(panel, days):
    if days != sorted(set(days)) or not set(panel.date).issubset(days):
        raise ValueError("Unordered or incomplete calendar")
    periods = {"all": days, "recent": [d for d in days if d >= "2025"]}
    accounts, checks, logs, contrasts = {}, {}, {}, {}
    for policy in POLICIES:
        accounts[policy] = {}
        for mode in m15_account.CASES:
            log = logs[policy, mode] = route(panel, policy, mode)
            out = describe(log, days)
            out["annual"] = {}
            for k in ["recent"] + sorted({day[:4] for day in days}):
                block = periods["recent"] if k == "recent" else [d for d in days if d.startswith(k)]
                part = describe(log, block)
                part.pop("ending")
                (out if k == "recent" else out["annual"])[k] = part
            accounts[policy][mode] = out
        checks[policy] = verdict(accounts[policy])
    for a, b in PAIRS:
        contrasts[a + "_vs_" + b] = {
            mode: {
                period: m16_account.difference(logs[a, mode], logs[b, mode], dates)
                for period, dates in periods.items()
            }
            for mode in m15_account.CASES
        }
    ledger = pd.concat(
        [record.drop(columns=["d", "cross_in_transit"]) for record in logs.values() if len(record)]
        or [next(iter(logs.values())).drop(columns=["d", "cross_in_transit"])],
        ignore_index=True,
    )
    return dict(accounts=accounts, checks=checks, days=days, differences=contrasts), ledger
