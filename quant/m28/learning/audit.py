"""Development diagnostics for the first SPY integrated proposal.

Run as a package module with paths to dev.npz, context.npz, and an output
directory. All inputs are restricted to the initial development sample.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .. import structure
from ..execution import Config, simulate
from . import apply, diagnostics, fit_predict, make_panel

START, END = 2015, 2021
DIRECT_VISIT = {"z_memory", "z_fatigue", "z_interaction", "z_repeat", "z_trend_repeat"}


def load(path, context_path):
    with np.load(path, allow_pickle=False) as f:
        n = int(np.searchsorted(f["dates"], (END + 1) * 10000))
        data = {k: f[k][:n].copy() for k in f.files}
    with np.load(context_path, allow_pickle=False) as f:
        context = {k: f[k][:n].copy() for k in f.files}
    levels = {k: data[k] for k in structure.LEVELS}
    zones = structure.build(data["dates"], data["bars"], data["valid"], levels=levels)
    return data, make_panel(data, zones=zones, context=context)


def sample(res):
    return res.daily.loc[res.daily.date >= START * 10000].copy()


def stats(res, label):
    days = sample(res)
    t = res.trades
    net = days.net.sum()
    row = {
        "name": label,
        "days": len(days),
        "trades": len(t),
        "active": int((days.trades > 0).sum()),
        "one_to_three": int(days.trades.between(1, 3).sum()),
        "net": net,
        "gross": days.gross.sum(),
        "marked_dd": res.summary["marked_drawdown"],
        "day_sharpe": np.sqrt(252) * days.net.mean() / days.net.std() if days.net.std() else 0.0,
        "ex_best5": net - days.net.nlargest(5).sum(),
        "ex_best_month": net - days.groupby(days.date // 100).net.sum().max(),
        "long": t.loc[t.side == 1, "net"].sum(),
        "short": t.loc[t.side == -1, "net"].sum(),
        "winners": int((t.net > 0).sum()),
        "worst_trade": t.net.min() if len(t) else 0.0,
        **{str(y): a for y, a in days.groupby(days.date // 10000).net.sum().items()},
    }
    return row


def controls(data, panel, out):
    records = []
    issued = None
    base = Config()
    stress = replace(base, delay=3, slip=0.02)
    variants = ("integrated", "flow", "core", "nocontext", "nozone", "norepeat", "clock")
    for variant in variants:
        print("Fitting", variant, flush=True)
        v = variant
        if variant == "norepeat":
            groups = dict(panel.groups)
            groups["zones"] = [k for k in groups["zones"] if k not in DIRECT_VISIT]
            view = replace(panel, groups=groups)
            v = "integrated"
        elif variant == "clock":
            view = replace(
                panel, groups={"flow": ["opening", "closing", "clock", "late_rebalance"]}
            )
            v = "flow"
        else:
            view = panel
        pred, models = fit_predict(view, v, start=START, end=END)
        signals, controls = apply(view, pred, management="fixed", horizon=90, calibrated=False)
        diag = diagnostics(view, pred)["90"]
        for tag, cfg in (("", base), ("_stress", stress)):
            result = simulate(data, signals, controls=controls, config=cfg)
            records.append(stats(result, variant + tag) | {"ic": diag["directional_corr"]})
        if variant != "integrated":
            continue
        issued = signals
        result = simulate(data, signals, controls=controls, config=base)
        summarize_trades(result, signals, panel, out)
        # Same proposal clocks, re-admitted in each funded account.
        for name, direction in (("all_long", 1), ("all_short", -1), ("invert", -signals.side)):
            test = signals.assign(side=direction)
            records.append(stats(simulate(data, test, controls=controls), name))
        for tag, cfg in [
            ("extra_minute", replace(base, delay=3)),
            ("extra_three", replace(base, delay=5)),
            ("double_slip", replace(base, slip=0.02)),
            ("tiered", replace(base, fee="tiered")),
            ("no_cost", replace(base, fee="none", slip=0.0)),
            ("close_only", replace(base, mode="close_only")),
            ("long_only", replace(base, long_only=True)),
            ("risk150", replace(base, position_risk=150.0)),
            ("risk150_stress", replace(stress, position_risk=150.0)),
        ]:
            records.append(stats(simulate(data, signals, controls=controls, config=cfg), tag))
        for h in (45, 90):
            for calibrated in (False, True):
                for mode in ("fixed", "reverse", "adaptive", "split"):
                    label = f"{mode}_{h}_{'scaled' if calibrated else 'raw'}"
                    ticket, dynamic = apply(panel, pred, mode, horizon=h, calibrated=calibrated)
                    records.append(stats(simulate(data, ticket, controls=dynamic), label))
    if issued is None:
        raise ValueError("No reference")
    report = pd.DataFrame(records)
    report.to_csv(out / "checks.csv", index=False, float_format="%.6f")
    return report


def summarize_trades(res, proposals, panel, out):
    t = res.trades.copy()
    k = np.searchsorted(panel.times, t.t)
    idx = (np.asarray(t.day), k)
    t["end"] = t.exit_t - t.entry_t
    t["score_R"] = proposals.forecast.iloc[t.order_id].to_numpy() / t.risk
    t["gross_R"] = t.gross / t.qty / t.risk
    t["net_R"] = t.net / t.qty / t.risk
    t["risk_bps"] = 1e4 * t.risk / t.entry
    t["win"] = (t.net > 0).astype(int)
    t["activity"] = panel.features["activity30"][idx]
    t["day_vol"] = panel.features["day_vol"][idx]
    t["hour"] = t.t // 60
    t["side_vs_trend"] = np.sign(t.side * panel.features["session_move"][idx])
    t["side_vs_level"] = np.sign(t.side * panel.features["z_defense"][idx])
    t["side_vs_gap"] = np.sign(t.side * panel.features["gap"][idx])
    rows = []
    for column in (
        "activity",
        "day_vol",
        "hour",
        "reason",
        "score_R",
        "risk_bps",
        "side_vs_trend",
        "side_vs_level",
        "side_vs_gap",
        "side",
    ):
        key = t[column]
        if column in ("activity", "day_vol", "score_R", "risk_bps"):
            key = pd.qcut(key, 5, duplicates="drop")
        for band, block in t.groupby(key, observed=True):
            rows.append(
                {
                    "feature": column,
                    "bin": str(band),
                    "n": len(block),
                    "net": block.net.sum(),
                    "gross": block.gross.sum(),
                    "win_rate": block.win.mean(),
                    "avg_minutes": block.end.mean(),
                    "predicted_R": block.score_R.mean(),
                    "gross_R": block.gross_R.mean(),
                    "net_R": block.net_R.mean(),
                    "p10_net_R": block.net_R.quantile(0.1),
                    "p90_net_R": block.net_R.quantile(0.9),
                    "worst": block.net.min(),
                }
            )
    pd.DataFrame(rows).to_csv(out / "attribution.csv", index=False, float_format="%.6f")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "context", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    data, panel = load(args.data, args.context)
    results = controls(data, panel, args.out)
    print(
        results[["name", "trades", "net", "gross", "day_sharpe", "ex_best5"]]
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
