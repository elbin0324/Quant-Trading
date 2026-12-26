"""V16 paired policy replays. Use the same V15 funding and commitment rules."""

import numpy as np
import pandas as pd

from . import m15_account
from .m4_account import daily_pnl, interval
from .m13_account import verdict
from .m16_learn import DESIGNS, ID, decision

LEGACY = {"v15": "early", "v15_veto": "early", "v15_bridge": "bridge", "v15_wide": "wide"}
POLICIES = {**LEGACY, **{f"{arm}_{model}": arm for arm in ("early", "wide") for model in DESIGNS}}
PAIRS = [
    ("early_full", "early_geometry"),
    ("early_full", "v15"),
    ("early_structure", "early_geometry"),
    ("early_full", "early_structure"),
    ("wide_full", "wide_geometry"),
    ("wide_full", "wide_structure"),
    ("wide_full", "early_full"),
    ("wide_full", "v15_wide"),
    ("v15_veto", "v15"),
    ("v15_bridge", "v15"),
    ("v15_wide", "v15_bridge"),
    ("v15_wide", "v15"),
]


def join(panel, extra):
    """Keep the whole visit population. Outcomes remain unknown when prices are missing."""
    if set(panel.columns).intersection(extra.columns) != set(ID):
        raise ValueError("Only visit keys should overlap")
    joined = panel.merge(extra, how="outer", on=ID, validate="one_to_one", indicator="_paired")
    if not joined._paired.eq("both").all():
        raise ValueError("Inconsistent visit sets")
    return joined.drop(columns="_paired")


def proposals(data, policy):
    if policy in LEGACY:
        side = data.hit_side.copy()
        if policy == "v15_veto":
            a, b = data.full_reject, data.geometry_reject
            if not (a.between(0, 1) & b.between(0, 1)).all():
                raise ValueError("Invalid rejection forecast")
            side = side.mask(a > b + 1e-12, 0)
        return side, abs(data.hit_gross)
    common = data[policy + "_common"]
    direction = data[policy + "_direction"]
    side = data[policy + "_side"]
    if not np.array_equal(decision(data.d, common, direction), side):
        raise ValueError("Inconsistent gross gate")
    return side, common + abs(direction)


def route(data, policy, scenario, *, path=None):
    path = POLICIES[policy] if path is None else path
    side, forecast = proposals(data, policy)
    p = m15_account.CASES[scenario][0]
    take = side.ne(0)
    q = data.loc[take]
    subset = q[ID + ["b", "level", "visit", p + "_entry", p + "_entry_s"]].copy()
    subset["hit_side"] = side[take]
    subset["hit_gross"] = forecast[take]
    if path == "early":
        for k in ("trigger", p + "_split", p + "_split_s", p + "_split_reason"):
            subset[k] = q[k]
    elif path in ("bridge", "wide"):
        for old, new in (
            ("trigger", "trigger"),
            ("exit", "split"),
            ("exit_s", "split_s"),
            ("reason", "split_reason"),
        ):
            label = "trigger" if new == "trigger" else p + "_" + new
            subset[label] = np.where(
                subset.hit_side.eq(q.d), q[f"{path}_{p}_follow_{old}"], q[f"{path}_{p}_fade_{old}"]
            )
    else:
        raise ValueError("Unexpected execution path")
    orders = m15_account.route(subset, "hit", scenario, extra_reasons=("target", "stop"))
    return orders.assign(policy=policy, path=path)


def summary(log, days):
    item = m15_account.describe(log, days)
    known = log.loc[log.date.isin(days) & log.net.notna()]
    item.update(
        longs=int(known.side.eq(1).sum()),
        following=int(known.side.eq(known.d).sum()),
        planned=round(float(known.forecast.sum() - known.cost.sum()), 2),
        losses=int(known.net.lt(0).sum()),
        worst=round(float(known.net.min()), 2) if len(known) else None,
        exits={
            reason: {"n": len(rows), "net": round(float(rows.net.sum()), 2)}
            for reason, rows in known.groupby("reason")
        },
    )
    return item


def difference(a, b, days):
    def daily(x):
        log = x.loc[x.date.isin(days) & x.status.eq("sent")]
        return daily_pnl(log, days), int(log.reason.eq("unresolved").sum())

    left, n = daily(a)
    right, m = daily(b)
    delta = np.round(left - right, 2)
    years = np.array([day[:4] for day in days])
    removed = [float(delta[years != y].sum()) for y in sorted(set(years))]
    return dict(
        net=round(float(delta.sum()), 2),
        per_day=float(delta.mean()),
        ci=interval(delta, days),
        changed_pnl_dates=int((delta != 0).sum()),
        unresolved=[n, m],
        without_a_year=[round(min(removed), 2), round(max(removed), 2)]
        if len(removed) > 1
        else None,
    )


def evaluate(panel, days, policies=POLICIES, pairs=PAIRS):
    periods = {
        "all": days,
        "recent": [d for d in days if d >= "2025"],
        "no_volume": [d for d in days if d >= "2026-08"],
    }
    years = sorted({d[:4] for d in days})
    accounts, checks, logs, contrasts = {}, {}, {}, {}
    for policy, path in policies.items():
        accounts[policy] = {}
        for scenario in m15_account.CASES:
            log = logs[policy, scenario] = route(panel, policy, scenario, path=path)
            full = summary(log, days)
            full["annual"] = {}
            for part, block in [
                *list(periods.items())[1:],
                *((yr, [d for d in days if d.startswith(yr)]) for yr in years),
            ]:
                if block:
                    record = summary(log, block)
                    record.pop("ending")
                    (full["annual"] if part in years else full)[part] = record
            accounts[policy][scenario] = full
        checks[policy] = verdict(accounts[policy])
    for a, b in pairs:
        contrasts[a + "_vs_" + b] = {
            case: {k: difference(logs[a, case], logs[b, case], d) for k, d in periods.items() if d}
            for case in m15_account.CASES
        }
    joined = pd.concat(
        [v for v in logs.values() if len(v)] or list(logs.values()), ignore_index=True
    )
    return dict(days=days, accounts=accounts, checks=checks, differences=contrasts), joined
