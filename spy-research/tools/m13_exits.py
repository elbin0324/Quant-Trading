"""Compare alternative exits on the same Model 13 orders and entry prices."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m4_account import interval
from quant.m5_exits import end
from quant.m12_account import ID, SCENARIOS
from quant.m13_execution import COLUMNS, CONTROLS, HOLD


def _match(offers, orders, prefix, fee):
    """Align the primary account to its own side of each execution comparison."""
    index = pd.MultiIndex.from_frame(offers[ID])
    if not index.is_unique or orders.duplicated(ID).any() or not orders.side.isin([-1, 1]).all():
        raise ValueError("Ambiguous offers or orders")
    a = orders.sort_values(["date", "trigger"]).reset_index(drop=True)
    positions = index.get_indexer(pd.MultiIndex.from_frame(a[ID]))
    if (positions < 0).any():
        raise ValueError("Order missing from offers")
    o = offers.iloc[positions].reset_index(drop=True)

    def chosen(field):
        return np.where(a.side == 1, o[f"{prefix}_long_{field}"], o[f"{prefix}_short_{field}"])

    if not np.array_equal(a.reason, chosen("reason")):
        raise ValueError("Order outcome disagrees with offer")
    expected = dict(
        pts=o.pts,
        entry_s=o[f"{prefix}_entry_s"],
        entry=o[f"{prefix}_entry"],
        exit_s=chosen("exit_s"),
        exit=chosen("exit"),
        gross=chosen("gross"),
        cost=np.where(a.reason.isin(("cancel", "unresolved")), 0.0, fee),
        net=chosen("net"),
    )
    for field, values in expected.items():
        if not np.allclose(
            a[field].astype(float), np.asarray(values, float), rtol=0, atol=1e-8, equal_nan=True
        ):
            raise ValueError(f"Order {field} disagrees with offer")
    a["clipped"] = [s + HOLD > end(day, s) - 30 for day, s in zip(a.date, a.trigger)]
    a["next_trigger"] = a.groupby("date").trigger.shift(-1)
    for rule in (*CONTROLS, "fixed"):
        key = f"{rule}_"
        for field in ("exit_s", "reason", "gross", "net"):
            name = key + field
            a[name] = o[f"{prefix}_{name}"] if rule == "fixed" else chosen(name)
        reason = a[key + "reason"]
        gross = a[key + "gross"].astype(float)
        cancel = reason.eq("cancel")
        if (
            not cancel.equals(a.reason.eq("cancel"))
            or not gross.isna().equals(reason.eq("unresolved"))
            or not np.allclose(
                a[key + "net"].astype(float),
                gross - fee * ~cancel,
                rtol=0,
                atol=1e-8,
                equal_nan=True,
            )
        ):
            raise ValueError(f"Inconsistent {rule} exit or costs")
        # The unprotected fixed-clock path is stored for a long. Invert gross
        # for shorts before debiting the same expense.
        if rule == "fixed":
            a[key + "net"] = (a.side * gross - fee * ~cancel).round(2)
    return a


def _net(values):
    return round(float(values.sum()), 2)


def _primary(orders):
    a = orders.loc[~orders.reason.isin(("cancel", "unresolved"))]
    overrun = (-5 * a.pts - a.gross).clip(lower=0)
    return dict(
        attempts=len(orders),
        n=len(a),
        canceled=int(orders.reason.eq("cancel").sum()),
        unresolved=int(orders.reason.eq("unresolved").sum()),
        gross=_net(a.gross),
        cost=_net(a.cost),
        net=_net(a.net),
        median_stop=float(a.pts.median()) if len(a) else None,
        median_hold=float((a.exit_s - a.entry_s).median()) if len(a) else None,
        clipped_deadlines=int(a.clipped.sum()),
        clipped_time_exits=int((a.clipped & a.reason.eq("time")).sum()),
        overruns=int(overrun.gt(0).sum()),
        excess_loss=_net(overrun),
        max_overrun=float(overrun.max()) if len(a) else None,
        reasons={reason: dict(n=len(g), net=_net(g.net)) for reason, g in a.groupby("reason")},
    )


def _comparison(orders, rule, days):
    """Aggregate paired, resolved trades only, keeping every scheduled day in the interval."""
    reason, when, value = (rule + "_" + field for field in ("reason", "exit_s", "net"))
    valid = ~orders.reason.isin(("cancel", "unresolved"))
    paired = valid & orders[reason].ne("unresolved")
    a = orders.loc[paired]
    change = (a[value] - a.net).round(2)
    daily = change.groupby(a.date).sum().reindex(days, fill_value=0).to_numpy(float)
    stopped = a.loc[a.reason.eq("stop")]
    return dict(
        n=len(a),
        unresolved=int(orders[reason].eq("unresolved").sum()),
        missing_alternative=int((valid & ~paired).sum()),
        alternative_only=int(
            (orders.reason.eq("unresolved") & orders[reason].ne("unresolved")).sum()
        ),
        base_net=_net(a.net),
        net=_net(a[value]),
        change=_net(change),
        better=int(change.gt(0).sum()),
        worse=int(change.lt(0).sum()),
        mean_daily_change=float(daily.mean()) if len(a) else None,
        ci_per_day=interval(daily, days) if len(a) else None,
        median_hold=float((a[when] - a.entry_s).median()) if len(a) else None,
        overlaps_next=int(a[when].gt(a.next_trigger).sum()),
        reasons={r: int(n) for r, n in a[reason].value_counts().items()},
        on_primary_stops=dict(
            n=len(stopped),
            profitable=int(stopped[value].gt(0).sum()),
            base_net=_net(stopped.net),
            net=_net(stopped[value]),
        ),
    )


def _period(orders, days):
    cash = orders.trigger.between(55800, 79200, inclusive="left")
    result = dict(
        days=len(days),
        base=_primary(orders),
        cash=_primary(orders.loc[cash]),
        outside_cash=_primary(orders.loc[~cash]),
    )
    for rule in (*CONTROLS, "fixed"):
        result[rule] = _comparison(orders, rule, days)
    return result


def study(offers, ledger, days):
    """Hold each account's actual decisions fixed. Never reroute after changing exits."""
    days = list(days)
    if not days or len(set(days)) != len(days) or not set(offers.date).issubset(days):
        raise ValueError("Expected a unique calendar covering all opportunities")
    recent = [d for d in days if d[:4] in ("2025", "2026")]
    result = {}
    for scenario, (prefix, cents) in SCENARIOS.items():
        orders = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
        matched = _match(offers, orders, prefix, cents / 100)
        result[scenario] = dict(all=_period(matched, days))
        if recent:
            result[scenario]["recent"] = _period(matched.loc[matched.date.isin(recent)], recent)
    return result


def published(root=Path("artifacts/model13")):
    offers = pd.read_csv(root / "offers.csv.gz", usecols=ID + COLUMNS, float_precision="round_trip")
    ledger = pd.read_csv(root / "ledger.csv.gz", float_precision="round_trip")
    days = json.loads((root / "summary.json").read_text())["days"]
    return study(offers, ledger, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model13"))
    print(json.dumps(published(parser.parse_args().root), allow_nan=False, indent=2))
