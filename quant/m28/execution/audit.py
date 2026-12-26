"""Attribution on a frozen list of SPY proposals. Development only through 2021.

Run with a path to a directory containing dev.npz and devsamples.npz, a path
to the original raw static development orders CSV, and an output directory.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import Config, matched, simulate


def load(directory):
    directory = Path(directory)
    with np.load(directory / "dev.npz") as src:
        length = int(np.searchsorted(src["dates"], 20220101))
        data = {k: src[k][:length] for k in ("dates", "bars", "valid")}
    with np.load(directory / "devsamples.npz") as src:
        off = src["offset"][: length + 1]
        samples = {
            "offset": off,
            "price": src["price"][: off[-1]],
            "sec": src["sec"][: off[-1]],
        }
    return data, samples


def alter(orders, variant):
    df = orders.copy()
    parts = {"timed": 1, "full1": 1, "half1": 2, "trail": 1, "thirds": 3}[variant]
    df["parts"] = parts
    df["first"] = df.risk if variant in ("full1", "half1", "thirds") else 0.0
    df["second"] = 2 * df.risk if variant == "thirds" else 0.0
    df["third"] = 0.0
    df["trail"] = 1.25 * df.risk if variant in ("trail", "thirds") else 0.0
    df["activate"] = df.risk
    if "qty" in df:
        # On the frozen list only, leave an unsplittable original trade alone.
        few = df.qty < parts
        df.loc[few, ["parts", "first", "second", "trail"]] = [1, 0.0, 0.0, 0.0]
    return df


def interval(dates, delta):
    """Unadjusted whole-month bootstrap for the mean daily change."""
    _, month = np.unique(dates // 100, return_inverse=True)
    values = np.bincount(month, weights=delta)
    n = np.bincount(month)
    k = np.random.default_rng(31421).integers(len(n), size=(5000, len(n)))
    return np.quantile(values[k].sum(1) / n[k].sum(1), [0.025, 0.975])


def compare(data, orders, samples, label):
    cfg = Config()
    base = simulate(data, orders, cfg, samples=samples)
    original = base.trades.set_index("order_id")
    first_date = 20150101 if samples is None else 20200101
    valid = data["dates"] >= first_date
    output = []
    for name in ("timed", "full1", "half1", "trail", "thirds"):
        fixed = alter(base.trades, name)
        variant = alter(orders, name)
        same = matched(data, fixed, cfg, samples=samples).paths.set_index("order_id")
        funded = simulate(data, variant, cfg, samples=samples)
        rerun = funded.trades.set_index("order_id")
        shared = original.index.intersection(rerun.index)
        added = rerun.index.difference(shared)
        left = original.index.difference(shared)
        fixed_delta = same.net - original.net
        changed_qty = rerun.loc[shared, "net"] - same.loc[shared, "net"]
        managed = fixed_delta[shared].sum()
        new = rerun.net[added].sum()
        old = original.net[left].sum()
        delta = (funded.daily.net - base.daily.net).to_numpy()
        lower, upper = interval(data["dates"][valid], delta[valid])
        np.testing.assert_allclose(
            delta.sum(), managed + changed_qty.sum() + new - old, atol=1e-5, rtol=0.0
        )
        assert funded.summary["resolved"] and same.status.eq("filled").all()
        if name == "timed":
            np.testing.assert_array_equal(same.net.to_numpy(), original.net.to_numpy())
        extra = np.nan
        if samples is None:
            opposite = simulate(data, variant, replace(cfg, mode="target_first"))
            extra = opposite.summary["net"] - funded.summary["net"]
        output.append(
            {
                "tape": label,
                "manager": name,
                "base": len(original),
                "entries": len(rerun),
                "unsplittable": int((base.trades.qty < variant.parts.iloc[0]).sum()),
                "same_gross_delta": same.gross.sum() - original.gross.sum(),
                "same_fees_delta": same.fees.sum() - original.fees.sum(),
                "same_impact_delta": same.friction.sum() - original.friction.sum(),
                "same_net_delta": fixed_delta.sum(),
                "shared": len(shared),
                "shared_manager": managed,
                "shared_resize": changed_qty.sum(),
                "added": len(added),
                "added_net": new,
                "displaced": len(left),
                "displaced_net": old,
                "net_delta": delta.sum(),
                "net": funded.summary["net"],
                "marked_drawdown": funded.summary["marked_drawdown"],
                "ambiguity": funded.summary["ambiguous"],
                "opposite_order_delta": extra,
                "daily_delta_low": lower,
                "daily_delta_high": upper,
            }
        )
    return output


def risk_checks(data, orders, samples, label):
    tests = {
        "ordinary": Config(),
        "delay_cost": Config(delay=3, slip=0.02),
        "stop_impact": Config(stop_slip=0.02),
        "larger": Config(position_risk=150.0, daily_risk=300.0),
        "larger_stress": Config(position_risk=150.0, daily_risk=300.0, delay=3, slip=0.02),
    }
    output = []
    for name, cfg in tests.items():
        a = simulate(data, orders, cfg, samples=samples)
        trades = a.trades
        exceed = (-trades.net - trades.reserve).clip(lower=0.0)
        above = exceed[exceed > 0.0]
        output.append(
            {
                "tape": label,
                "scenario": name,
                "entries": len(trades),
                "net": a.summary["net"],
                "marked_drawdown": a.summary["marked_drawdown"],
                "over_reserve": len(above),
                "excess_sum": above.sum(),
                "excess_median": above.median(),
                "excess_p95": above.quantile(0.95),
                "worst_excess": exceed.max(),
                "worst_trade": trades.net.min(),
                "worst_day": a.daily.net.min(),
                "over_daily": int((a.daily.net < -cfg.daily_risk).sum()),
                "arrival_veto": int(a.decisions.status.eq("excess_gross").sum()),
                "max_gross_pct": float(
                    (trades.entry * trades.qty / trades.cash_before).max() * 100
                ),
                "gaps": a.summary["gaps"],
                "suspect_wicks": a.summary["wicks"],
            }
        )
    return output


def main():
    p = argparse.ArgumentParser()
    p.add_argument("data", type=Path)
    p.add_argument("orders", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    data, samples = load(args.data)
    orders = pd.read_csv(args.orders, float_precision="round_trip")
    years = data["dates"][orders.day] // 10000
    if np.any(years < 2015) or np.any(years > 2021):
        raise ValueError("use the frozen 2015–21 static references only")
    common = orders[years >= 2020]
    impact, risk = [], []
    for label, frame, tape in (
        ("minutes_2015", orders, None),
        ("minutes_2020", common, None),
        ("samples_2020", common, samples),
    ):
        if label != "minutes_2020":
            impact += compare(data, frame, tape, label)
        risk += risk_checks(data, frame, tape, label)
    args.out.mkdir(parents=True, exist_ok=True)
    for rows, name in ((impact, "management"), (risk, "reserve")):
        df = pd.DataFrame(rows).round(4)
        df.to_csv(args.out / (name + ".csv"), index=False)
        print(df.to_string(index=False))


if __name__ == "__main__":
    main()
