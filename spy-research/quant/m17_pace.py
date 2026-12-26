"""A single predeclared participation probe on frozen V17 cash forecasts."""

import numpy as np
import pandas as pd

from .m15_account import CASES
from .m16_account import difference
from .m17_account import KEY, describe, projections, route_sides


def offers(panel):
    """Compute the January cutoff from prior cash scores, including every pass."""
    if panel.duplicated(KEY).any() or panel.date.lt("2021").any():
        raise ValueError("Expected unique out-of-sample clocks from 2021")
    side, score = projections(panel, "breadth")
    year = panel.date.str[:4]
    cash = panel.cash.eq(1)
    cutoff = pd.Series(np.nan, index=panel.index)
    stats = {}
    for y in sorted(year[year.ge("2022")].unique()):
        prior = score[cash & year.lt(y)]
        if prior.empty:
            raise ValueError("No prior cash forecasts")
        q = float(np.quantile(prior, 0.90, method="linear"))
        now = cash & year.eq(y)
        cutoff.loc[now] = q
        stats[y] = dict(
            n_prior=len(prior), cutoff=q, cash=int(now.sum()), ties=int(score[now].eq(q).sum())
        )
    wider = side.copy()
    new = side.eq(0) & score.ge(cutoff)
    wider.loc[new] = np.sign(panel.breadth_direction[new]).astype(int)
    selected = cash & year.ge("2022")
    orders = panel.loc[selected, KEY].copy()
    orders["breadth"] = side[selected]
    orders["pace"] = wider[selected]
    orders["forecast"] = score[selected]
    orders["cutoff"] = cutoff[selected]
    return orders, stats


def _summary(log, days, scenario):
    out = describe(log, days)
    q = log.loc[log.date.isin(days)]
    added = q.loc[q.added]
    paid = added.loc[added.net.notna()]
    fee = CASES[scenario][1] / 100
    out["dates_with_approval"] = int(q.date.nunique())
    out["added"] = dict(
        approvals=len(added),
        dates=int(added.date.nunique()),
        below_cost=int(added.forecast.lt(fee).sum()),
        mean_forecast=float(added.forecast.mean()) if len(added) else None,
        routing=added.status.value_counts().to_dict(),
        unresolved=int(added.reason.eq("unresolved").sum()),
        n=len(paid),
        forecast_net=round(float(paid.forecast.sum() - paid.cost.sum()), 2),
        gross=round(float(paid.gross.sum()), 2),
        cost=round(float(paid.cost.sum()), 2),
        net=round(float(paid.net.sum()), 2),
    )
    return out


def _contrast(pace, control, days):
    """Separate the new fills from changes in access to existing proposals."""
    out = difference(pace, control, days)
    q = pace.loc[pace.date.isin(days)]
    a = q.loc[~q.added].set_index(KEY).sort_index()
    b = control.loc[control.date.isin(days)].set_index(KEY).sort_index()
    if not a[["side", "forecast"]].equals(b[["side", "forecast"]]):
        raise ValueError("Original proposals changed")
    shared = a.net.notna() & b.net.notna()
    if not a.net[shared].equals(b.net[shared]):
        raise ArithmeticError("Shared fills changed value")

    def cash(series):
        return dict(n=int(series.count()), net=round(float(series.sum()), 2))

    out["added"] = cash(q.net[q.added])
    out["restored"] = cash(a.net[b.net.isna()])
    out["displaced"] = cash(b.net[a.net.isna()])
    change = out["added"]["net"] + out["restored"]["net"] - out["displaced"]["net"]
    if round(change, 2) != out["net"]:
        raise ArithmeticError("Participation attribution mismatch")
    return out


def evaluate(panel, days):
    if days != sorted(set(days)) or not set(panel.date).issubset(days):
        raise ValueError("Invalid calibration and evaluation calendar")
    orders, cutoffs = offers(panel)
    q = panel.loc[orders.index]
    days = [day for day in days if day >= "2022"]
    periods = {"all": days, "recent": [day for day in days if day >= "2025"]}
    annual = {y: [day for day in days if day.startswith(y)] for y in sorted({d[:4] for d in days})}
    logs, accounts, contrasts = {}, {}, {}
    for policy in ("breadth", "pace"):
        accounts[policy] = {}
        for scenario in CASES:
            log = route_sides(q, policy, scenario, orders[policy], orders.forecast)
            tags = orders[KEY + ["cutoff"]].assign(added=orders.breadth.eq(0))
            log = logs[policy, scenario] = log.merge(tags, on=KEY, validate="one_to_one")
            out = accounts[policy][scenario] = _summary(log, days, scenario)
            out["annual"] = {}
            for key, block in {"recent": periods["recent"], **annual}.items():
                if block:
                    part = _summary(log, block, scenario)
                    part.pop("ending")
                    (out if key == "recent" else out["annual"])[key] = part
    for scenario in CASES:
        contrasts[scenario] = {
            span: _contrast(logs["pace", scenario], logs["breadth", scenario], block)
            for span, block in periods.items()
            if block
        }
    ledger = pd.concat(
        [log for log in logs.values() if len(log)] or list(logs.values()), ignore_index=True
    )
    return dict(days=days, cutoffs=cutoffs, accounts=accounts, differences=contrasts), ledger.drop(
        columns=["d", "cross_in_transit"]
    )
