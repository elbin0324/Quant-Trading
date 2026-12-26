"""Post-selection checks on the full V29 confirmation grid.

These resamples use existing, funded, net daily P&L paths. They are descriptive
conditional checks. The earlier training and design search remains unadjusted.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .. import learning, models
from ..execution import simulate
from ..risk import RESEARCH


def bootstrap(dates, pnl, *, draws=10000, span=3, seed=29038):
    """Common draws across candidates preserve their dependence and all zero dates."""
    month = pd.PeriodIndex(pd.to_datetime(dates.astype(str)), freq="M")
    indexes = month.asi8 - month.asi8[0]
    count = np.bincount(indexes)
    n = len(count)
    totals = np.zeros((n, pnl.shape[1]))
    np.add.at(totals, indexes, pnl)
    rng = np.random.default_rng(seed)
    blocks = rng.integers(n, size=(draws, -(-n // span)))
    chosen = ((blocks[:, :, None] + np.arange(span)) % n).reshape(draws, -1)[:, :n]
    weights = np.zeros((draws, n))
    np.add.at(weights, (np.arange(draws)[:, None], chosen), 1.0)
    return (weights @ totals) / (weights @ count)[:, None]


def comparison(panel, focus, reference=None):
    values = panel.to_numpy()
    names = panel.columns.to_list()
    if reference is not None:
        values = values - panel[reference].to_numpy()[:, None]
    mean = values.mean(0)
    boot = bootstrap(panel.index.to_numpy(), values)
    se = boot.std(0, ddof=1)
    keep = se > 1.0e-9
    centered = (boot[:, keep] - mean[keep]) / se[keep]
    high = centered.max(1)
    stats = {}
    for name in focus:
        j = names.index(name)
        if not keep[j]:
            continue
        t = mean[j] / se[j]
        quantile = np.quantile(boot[:, j], [0.025, 0.975])
        stats[name] = dict(
            delta_net=float(np.round(values[:, j].sum(), 2)),
            dollars_day=float(np.round(mean[j], 4)),
            interval_day=np.round(quantile, 4).tolist(),
            se_day=float(np.round(se[j], 4)),
            standardized=float(np.round(t, 4)),
            centered_tail=float(((boot[:, j] - mean[j]) >= mean[j]).mean()),
            centered_max_tail=float((high >= t).mean()),
        )
    return dict(nonconstant=int(keep.sum()), statistics=stats)


def detailed(panel):
    main = [
        "now_hold_90",
        "now_hold_390",
        "now_reverse_390",
        "repeat_hold_390",
        "repeat_reverse_390",
        "smooth_hold_390",
        "smooth_reverse_390",
    ]
    annual = panel.groupby(panel.index // 10000).sum()
    out = {}
    for name in main:
        net = panel[name]
        month = net.groupby(net.index // 100).sum()
        out[name] = dict(
            net=float(net.sum().round(2)),
            top5_removed=float((net.sum() - net.nlargest(5).sum()).round(2)),
            top_month_removed=float((net.sum() - month.max()).round(2)),
            top_year_removed=float((net.sum() - annual[name].max()).round(2)),
            years={str(y): round(float(v), 2) for y, v in annual[name].items()},
            positive_months=int((month > 0).sum()),
            months=len(month),
        )
    return out


def mechanism(panel, entry):
    # Both path changes affect admission, costs and risk. Average the two possible
    # orders of adding the entry filter and the exit change for an exact split.
    a = panel.now_hold_90
    b = panel.now_hold_390
    c = panel.now_reverse_390
    d = panel[entry + "_hold_390"]
    e = panel[entry + "_reverse_390"]
    pieces = dict(
        deadline=b - a,
        reversal=0.5 * (c - b + e - d),
        entry=0.5 * (d - b + e - c),
        total=e - a,
        confirmation_alone=e - c,
        reversal_alone=e - d,
    )
    np.testing.assert_allclose(
        pieces["deadline"] + pieces["reversal"] + pieces["entry"], e - a, atol=1e-8
    )
    values = pd.DataFrame(pieces)
    boot = bootstrap(values.index.to_numpy(), values.to_numpy())
    return {
        k: dict(
            delta=float(np.round(v.sum(), 2)),
            interval_day=np.round(np.quantile(boot[:, j], [0.025, 0.975]), 4).tolist(),
        )
        for j, (k, v) in enumerate(values.items())
    }


def summarize(book, spans):
    main = [
        "now_hold_90",
        "now_hold_390",
        "now_reverse_390",
        "repeat_hold_390",
        "repeat_reverse_390",
        "smooth_hold_390",
        "smooth_reverse_390",
    ]
    p = pd.DataFrame(book)
    assert len(p.columns) == 36
    gross_rank = p.sum().rank(ascending=False, method="min")
    best = p.sum().idxmax()
    report = dict(
        candidates=len(p.columns),
        rank={k: int(gross_rank[k]) for k in main},
        highest_net=best,
        highest_net_value=round(float(p[best].sum()), 2),
        positive=int((p.sum() > 0).sum()),
        cash=comparison(p, sorted(set(main + [best]))),
        immediate=comparison(p, main, "now_reverse_390"),
        series=detailed(p),
        repeat_attribution=mechanism(p, "repeat"),
        smooth_attribution=mechanism(p, "smooth"),
    )
    for name in ["repeat_reverse_390", "smooth_reverse_390"]:
        report[name + "_overlap"] = spans[name]
    return report


def check_votes(panel, q, entry, z, ctl):
    # Compare loop-equivalent lag checks independent of confirmation.lag.
    from ..execution import expected_cost

    target = expected_cost(panel.spot, panel.risk)
    best = np.sign(q[:, :, 0] - q[:, :, 1])
    known = (np.max(q, axis=2) > target) & panel.valid & np.isfinite(q).all(2)
    votes = best * known
    votes[~known] = 0.0
    allowed = np.zeros_like(known)
    for j, t in enumerate(panel.times):
        if t > 359:
            continue
        if entry == "repeat":
            match = (votes[:, max(0, j - 2) : j] == best[:, j, None]).any(1)
        else:
            ix = slice(max(0, j - 2), j + 1)
            term = ((q[:, ix, 0] - q[:, ix, 1]) / panel.risk[:, ix] / 2).sum(1)
            match = best[:, j] * term > 3 * target[:, j] / panel.risk[:, j]
        allowed[:, j] = match & known[:, j]
    i, j = np.where(allowed)
    np.testing.assert_array_equal(
        z[["day", "t", "side"]], np.column_stack((i, panel.times[j], best[i, j]))
    )
    for label, side in [("exit_long", 1), ("exit_short", -1)]:
        np.testing.assert_equal(ctl[label][:, panel.times], votes == -side)


def study(folder, results):
    from quant.m29.confirmation import plan

    grid = pd.read_csv(results / "v29_confirm.csv")
    variants = grid[["entry", "management", "horizon"]].drop_duplicates()
    assert len(variants) == 36
    e = models.research(folder, 2024, labels=False)
    annual = {}
    for stage in ("pilot", "validation"):
        annual.update(learning.load_models(results / stage / "models.json"))
    q = learning.predict(e.panel, annual).raw[:, :, 2, :]
    cases = dict(normal=RESEARCH, stress=replace(RESEARCH, delay=3, slip=0.02))
    windows = dict(pilot=(2015, 2021), validation=(2022, 2024))
    books = {(w, s): {} for w in windows for s in cases}
    spans = {k: {} for k in books}
    overlap = {k: {} for k in books}
    for a, b, h in variants.itertuples(index=False, name=None):
        name = f"{a}_{b}_{h}"
        orders, ctl = plan(e.panel, q, a, b, horizon=h)
        focal = b == "reverse" and a in ("repeat", "smooth")
        if focal:
            check_votes(e.panel, q, a, orders, ctl)
        for stage, (lo, hi) in windows.items():
            o = models.restrict(orders, e.data, lo, hi)
            for scenario, cfg in cases.items():
                result = simulate(e.data, o, cfg, ctl)
                x = result.daily.loc[result.daily.date.between(lo * 10000, (hi + 1) * 10000 - 1)]
                reference = grid.loc[
                    (grid.entry == a)
                    & (grid.management == b)
                    & (grid.horizon == h)
                    & (grid.start // 10000 == lo)
                    & (grid.scenario == scenario)
                ].iloc[0]
                assert (
                    x.trades.sum() == reference.trades and abs(x.net.sum() - reference.net) < 1.0e-3
                )
                key = (stage, scenario)
                books[key][name] = x.set_index("date").net
                if focal:
                    t = result.trades
                    overlap[key][name] = set(zip(t.date, t.t, t.side))
                    spans[key][name] = dict(
                        n=len(t),
                        long=int((t.side == 1).sum()),
                        short=int((t.side == -1).sum()),
                        net_long=round(float(t.loc[t.side == 1, "net"].sum()), 2),
                        net_short=round(float(t.loc[t.side == -1, "net"].sum()), 2),
                        exit_reversals=int((t.reason == "signal").sum()),
                        exits_after_90=int(((t.exit_t - t.entry_t) > 90).sum()),
                        early_proposals=int((o.t < 24).sum()),
                        early_trades=int((t.t < 24).sum()),
                        early_net=round(float(t.loc[t.t < 24, "net"].sum()), 2),
                    )
                    if a == "smooth":
                        revised = simulate(e.data, o[o.t >= 24], cfg, ctl)
                        spans[key][name].update(
                            three_present_net=round(float(revised.trades.net.sum()), 2),
                            three_present_n=len(revised.trades),
                        )
    out = {}
    for key, series in books.items():
        label = "_".join(key)
        z = summarize(series, spans[key])
        one, two = overlap[key].values()
        z["common_entries"] = len(one & two)
        if key[0] == "validation":
            pilot = out["pilot_" + key[1]]["highest_net"]
            z["pilot_best_net_on_validation"] = round(float(books[key][pilot].sum()), 2)
        out[label] = z
        print(label, z["highest_net"], z["positive"], flush=True)
        for a in ("repeat", "smooth"):
            name = a + "_reverse_390"
            print(
                name,
                z["cash"]["statistics"][name],
                z["immediate"]["statistics"][name],
                z[name + "_overlap"],
                flush=True,
            )
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    result = study(args.source, args.results)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
