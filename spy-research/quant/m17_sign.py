"""Session-sign reference for the frozen V17 cash breadth experiment."""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m17_learn import ES, ETF, ID, PENALTY, decision
from .m17_stats import _cashflow

SEED = 17017
DRAWS = 999


def _refit(x, z, target, session, signs):
    """Only ES-by-ETF products and ETF-by-target products depend on the signs."""
    if not len(target):
        raise ValueError("Missing complete earlier cash pairs")
    k, m = x.shape[1], z.shape[1]
    n, dates = signs.shape
    design = np.column_stack((x, z))
    gram = design.T @ design + PENALTY * np.eye(k + m)
    systems = np.broadcast_to(gram, (n, k + m, k + m)).copy()
    rhs = np.broadcast_to(design.T @ target, (n, k + m)).copy()
    terms = np.zeros((dates, k + 1, m))
    np.add.at(terms[:, :k], session, x[:, :, None] * z[:, None, :])
    np.add.at(terms[:, k], session, target[:, None] * z)
    products = (signs @ terms.reshape(dates, -1)).reshape(n, k + 1, m)
    systems[:, :k, k:] = products[:, :k]
    systems[:, k:, :k] = products[:, :k].transpose(0, 2, 1)
    rhs[:, k:] = products[:, k]
    coef = np.linalg.solve(systems, rhs[:, :, None])[:, :, 0]

    # Verify the first scrambled history by direct row-level augmented least squares.
    design[:, k:] *= signs[1, session, None]
    direct = np.linalg.lstsq(
        np.vstack((design, np.sqrt(PENALTY) * np.eye(k + m))),
        np.r_[target, np.zeros(k + m)],
        rcond=None,
    )[0]
    if not np.allclose(direct, coef[1], atol=1e-11, rtol=0):
        raise ArithmeticError("Refit differs from direct ridge")
    return coef


def _fold(history, live, signs):
    x = history[list(ES)].to_numpy(float)
    z = history[list(ETF)].to_numpy(float)
    target = (history.n_long_gross - history.n_short_gross) / (2 * USD * history.pts)
    coef = _refit(x, z, target.to_numpy(), history.session.to_numpy(), signs)
    x, z = live[list(ES)].to_numpy(float), live[list(ETF)].to_numpy(float)
    scale = USD * live.pts.to_numpy(float)
    long, short = live.n_long_gross.to_numpy(float), live.n_short_gross.to_numpy(float)
    paired = np.isfinite(long) & np.isfinite(short)
    priced = paired & live.n_long_reason.ne("cancel").to_numpy()
    fee = COST * priced
    d = (long - short) / 2
    fallback = live.c_ok.eq(0).to_numpy()
    es = live.es_direction.to_numpy(float)
    baseline_error = (es[priced] - d[priced]) ** 2
    baseline_net = _cashflow(live.es_side.to_numpy(), long, short, fee)
    results = np.zeros((len(signs), 3))
    for i in range(0, len(signs), 64):
        batch = slice(i, i + 64)
        b = coef[batch]
        pred = b[:, : len(ES)] @ x.T
        pred += (b[:, len(ES) :] @ z.T) * signs[batch, live.session.to_numpy()]
        pred *= scale
        pred[:, fallback] = es[fallback]
        side = decision(np.broadcast_to(live.breadth_common.to_numpy(), pred.shape), pred)
        if i == 0 and (
            not np.allclose(pred[0], live.breadth_direction, atol=1e-10, rtol=0)
            or not np.array_equal(side[0], live.breadth_side)
        ):
            raise ArithmeticError("Unaltered refit differs from published forecasts")
        net = _cashflow(side, long, short, fee)
        results[batch, 0] = ((pred[:, priced] - d[priced]) ** 2 - baseline_error).sum(axis=1)
        results[batch, 1] = (net[:, paired] - baseline_net[paired]).sum(axis=1)
        results[batch, 2] = (side != 0).sum(axis=1)
    return results, int(priced.sum()), int(paired.sum())


def _summary(values):
    original, others = float(values[0]), values[1:]
    lo, median, hi = np.quantile(others, [0.025, 0.5, 0.975])
    return dict(
        observed=original,
        median=float(median),
        interval=[float(lo), float(hi)],
        le=int((others <= original).sum()),
        ge=int((others >= original).sum()),
    )


def reference(data, *, draws=DRAWS, seed=SEED):
    if draws < 1:
        raise ValueError("Expected at least one scrambled history")
    a = data.loc[data.cash.eq(1)].sort_values(ID, ignore_index=True)
    if a.duplicated(ID).any() or not a.date.str.startswith("2020-").any():
        raise ValueError("Missing seed or repeated clock")
    dates, a["session"] = np.unique(a.date, return_inverse=True)
    signs = np.ones((1 + draws, len(dates)))
    signs[1:] = np.random.default_rng(seed).choice([-1, 1], size=(draws, len(dates)))
    years = a.date.str[:4].astype(int)
    eligible = a.n_long_reason.isin(["time", "gap", "stop"]) & a.n_short_reason.isin(
        ["time", "gap", "stop"]
    )
    folds = {
        year: _fold(a.loc[(years < year) & eligible], a.loc[years.eq(year)], signs)
        for year in sorted(set(years))
        if year >= 2021
    }
    report = dict(draws=draws, seed=seed, sessions=len(dates))
    ledger = []
    for period, start in (("all", 2021), ("recent", 2025)):
        parts = [f for year, f in folds.items() if year >= start]
        if not parts:
            continue
        sums = sum(f[0] for f in parts)
        priced, paired = sum(f[1] for f in parts), sum(f[2] for f in parts)
        if not priced:
            raise ValueError("No complete uncanceled evaluation pairs")
        metrics = dict(
            direction_mse_delta=sums[:, 0] / priced,
            net_delta=sums[:, 1] / paired,
            approved=sums[:, 2].astype(int),
        )
        report[period] = dict(
            priced=priced, paired=paired, **{k: _summary(v) for k, v in metrics.items()}
        )
        ledger.append(pd.DataFrame(dict(period=period, draw=np.arange(draws + 1), **metrics)))
    if not ledger:
        raise ValueError("Missing evaluation period")
    return report, pd.concat(ledger, ignore_index=True)
