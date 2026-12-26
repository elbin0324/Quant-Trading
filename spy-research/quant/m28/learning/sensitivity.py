"""Earlier-year block deletion as a fit sensitivity diagnostic, no new gates."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..execution import Config, expected_cost, simulate
from . import apply, fit_predict
from .audit import END, START, load, stats
from .model import FEATURE_GROUPS, _combine, _fit, _score


def study(data, panel, predictions, out):
    years = panel.dates // 10000
    results = []
    reference, _ = apply(panel, predictions, "fixed", calibrated=False)
    book = simulate(data, reference)
    t = book.trades
    d, k = t.day.to_numpy(), np.searchsorted(panel.times, t.t)
    side = (1 - t.side.to_numpy()) // 2
    costs = expected_cost(panel.spot[d, k], panel.risk[d, k])
    ref = predictions.raw[d, k, 2, side]
    r = panel.risk[d, k]
    directions = []
    values = []
    for omission in range(4):
        variant = replace(predictions, raw=np.full_like(predictions.raw, np.nan))
        for year in range(START, END + 1):
            history = np.unique(years[years < year])
            block = np.array_split(history, 4)[omission]
            keep = ~np.isin(years, block)
            view = replace(panel, valid=panel.valid & keep[:, None])
            model = _fit(view, FEATURE_GROUPS["integrated"], year)
            rows = years == year
            signals = _combine(_score(panel, model, rows), [1.0, 1.0])
            variant.raw[rows] = signals * panel.risk[rows, :, None, None]
        pair = variant.raw[d, k, 2]
        val = pair[np.arange(len(d)), side]
        favored = side == pair.argmax(axis=1)
        values.append(val)
        directions.append(favored)
        tickets, _ = apply(panel, variant, "fixed", calibrated=False)
        for cfg in (Config(), Config(delay=3, slip=0.02)):
            account = simulate(data, tickets, config=cfg)
            label = f"drop_block_{omission + 1}_delay{cfg.delay}"
            results.append(
                stats(account, label)
                | {
                    "same_side_pct": np.mean(favored) * 100,
                    "same_qualified_pct": np.mean(favored & (val > costs)) * 100,
                    "mean_shift_R": np.mean((val - ref) / r),
                    "mean_abs_shift_R": np.mean(np.abs(val - ref) / r),
                    "corr_on_reference": np.corrcoef(val / r, ref / r)[0, 1],
                }
            )
    values = np.asarray(values)
    trades = pd.DataFrame(
        {
            "directions": np.sum(directions, axis=0),
            "qualifying": np.sum((values > costs) & np.asarray(directions), axis=0),
            "gross_R": t.gross.to_numpy() / t.qty.to_numpy() / r,
            "net": t.net.to_numpy(),
            "dispersion_R": np.std(values / r, axis=0, ddof=1),
            "est_R": ref / r,
            "est_net_R": (ref - costs) / r,
        }
    )
    compare = trades.groupby("qualifying", as_index=False).agg(
        n=("net", "size"),
        net=("net", "sum"),
        gross_R=("gross_R", "mean"),
        dispersion_R=("dispersion_R", "mean"),
        est_R=("est_R", "mean"),
        est_net_R=("est_net_R", "mean"),
        directions=("directions", "mean"),
    )
    compare.to_csv(out / "agreement.csv", index=False, float_format="%.6f")
    print(compare.round(3).to_string(index=False))
    frame = pd.DataFrame(results)
    frame.to_csv(out / "blocks.csv", index=False, float_format="%.6f")
    print(frame.round(3).to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "context", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    data, panel = load(args.data, args.context)
    predictions, _ = fit_predict(panel, start=START, end=END)
    study(data, panel, predictions, args.out)


if __name__ == "__main__":
    main()
