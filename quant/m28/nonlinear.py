"""Shallow boosted regressors as an explicit challenger, including out-of-year scoring."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from . import learning
from .benchdev import stats
from .execution import Config, simulate
from .models import forecast, research
from .risk import RESEARCH


def trees(panel, start, end, depth=2):
    """Direct dollar-normalized stopped long/short payoff, entire prior years only."""
    names = [k for group in panel.groups.values() for k in group]
    estimates = np.full((*panel.valid.shape, 2), np.nan)
    yr = panel.dates // 10000
    for year in range(start, end + 1):
        train = yr < year
        ok = panel.valid[train] & np.isfinite(panel.y[train]).all(axis=(2, 3))
        target = panel.y[train][ok][:, 2].clip(-4, 4)
        y = np.c_[0.5 * (target[:, 0] - target[:, 1]), target.mean(1)]
        # Each session contributes at most one unit, approximately 4-year half-life.
        weights = np.repeat(
            np.exp2((yr[train] + 1 - year) / 4.0) / np.maximum(ok.sum(1), 1), ok.sum(1)
        )
        weights *= len(weights) / weights.sum()
        x = panel.select(names, train)[ok.ravel()]
        day = yr == year
        future = panel.select(names, day)
        z = np.zeros((len(future), 2))
        for j in range(2):
            fitted = HistGradientBoostingRegressor(
                learning_rate=0.05,
                max_iter=48,
                max_depth=depth,
                max_leaf_nodes=2**depth,
                min_samples_leaf=900,
                l2_regularization=400.0,
                max_bins=63,
                early_stopping=False,
                random_state=2829,
            )
            fitted.fit(x, y[:, j], sample_weight=weights)
            z[:, j] = fitted.predict(future)
        diff, common = z.T
        est = np.c_[common + diff, common - diff].reshape(day.sum(), len(panel.times), 2)
        estimates[day] = est * panel.risk[day, :, None]
        print("fit", year, len(x), len(names), flush=True)
    return estimates


def run(folder, end=2021):
    env = research(folder, end)
    ref, _ = forecast(env, end)
    panel = env.panel
    out = []
    with threadpool_limits(1):
        z = trees(panel, 2015, end)
    for mult in (0.0, 1.0 / 3, 1.0):
        raw = ref.raw.copy()
        raw[:, :, 2, :] = mult * z + (1 - mult) * ref.raw[:, :, 2, :]
        scores = learning.Predictions(ref.gross, raw, ref.distribution)
        o, ctl = learning.apply(panel, scores, management="fixed", calibrated=False)
        for cfg in (Config(), RESEARCH):
            r = simulate(env.data, o, cfg, ctl)
            s = simulate(
                env.data,
                o,
                Config(
                    position_risk=cfg.position_risk, daily_risk=cfg.daily_risk, slip=0.02, delay=3
                ),
                ctl,
            )
            q = stats(r)
            available = (
                panel.valid
                & np.isfinite(raw[:, :, 2, :]).all(2)
                & np.isfinite(panel.y[:, :, 2, :]).all(2)
            )
            a = (raw[:, :, 2, 0] - raw[:, :, 2, 1])[available] / panel.risk[available]
            b = (panel.y[:, :, 2, 0] - panel.y[:, :, 2, 1])[available]
            corr = np.corrcoef(a, b)[0, 1]
            out.append(
                dict(
                    tree_weight=mult,
                    risk=cfg.position_risk,
                    **q,
                    stress=round(s.summary["net"]),
                    ic=corr,
                )
            )
    df = pd.DataFrame(out)
    print(df.to_string(index=False))
    df.to_csv(folder / "tree_dev.csv", index=False)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
