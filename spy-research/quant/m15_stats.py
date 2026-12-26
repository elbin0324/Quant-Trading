"""V14 precision, calibration and sign-randomized annual refits. No account orders."""

from math import sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m14_features import FEATURES
from .m14_learn import PENALTY, SLOT, _design, _pairs

REFITS = 999
SIGN_SEED = 15015
POWER_FACTOR = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.8)


def _counts(n, block, draws, seed):
    """Circular moving blocks, reduced to counts of the original month IDs."""
    starts = np.random.default_rng(seed).integers(n, size=(draws, (n + block - 1) // block))
    ids = (starts[:, :, None] + np.arange(block)) % n
    ids = ids.reshape(draws, -1)[:, :n] + n * np.arange(draws)[:, None]
    return np.bincount(ids.ravel(), minlength=draws * n).reshape(draws, n).astype(float)


class Months:
    """One common draw matrix per calendar, including months without trades."""

    def __init__(self, days, draws=5000, seed=4017):
        days = list(days)
        if not days or days != sorted(set(days)) or draws < 2:
            raise ValueError("Expected an ordered, unique session calendar and at least two draws")
        self.days = days
        self.months = pd.Index(sorted({d[:7] for d in days}))
        n = len(self.months)
        self.counts = _counts(n, 1, draws, seed)
        self.blocks = _counts(n, 3, draws, seed)

    def index(self, dates):
        if not set(dates).issubset(self.days):
            raise ValueError("Unexpected session outside the supplied calendar")
        return self.months.get_indexer([date[:7] for date in dates])


def _interval(a):
    valid = a[np.isfinite(a)]
    return np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) >= 2 else None


def _ratio(a, b):
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b > 0)


def _number(x):
    return float(x) if np.isfinite(x) else None


def precision(calendar, dates, net):
    """Sensitivity of a pooled mean to resampling whole calendar months."""
    pnl = np.asarray(net, float)
    if pnl.shape != (len(dates),) or not np.isfinite(pnl).all():
        raise ValueError("Expected a finite known net for every selected observation")
    idx = calendar.index(dates)
    k = len(calendar.months)
    count = np.bincount(idx, minlength=k)
    totals = np.bincount(idx, weights=pnl, minlength=k)
    months = int(np.count_nonzero(count))
    out = dict(
        n=len(pnl),
        sessions=len(set(dates)),
        months=months,
        scheduled_sessions=len(calendar.days),
        scheduled_months=k,
        net=float(pnl.mean()) if len(pnl) else None,
        se_iid=float(pnl.std(ddof=1) / sqrt(len(pnl))) if len(pnl) > 1 else None,
        row_equivalent=None,
        mde80=None,
    )
    for suffix, counts in (("month", calendar.counts), ("3month", calendar.blocks)):
        samples = _ratio(counts @ totals, counts @ count)
        valid = samples[np.isfinite(samples)]
        required = 2 if suffix == "month" else 6
        supported = months >= 2 and k >= required and len(valid) >= 2
        se = float(valid.std(ddof=1)) if supported else None
        out["se_" + suffix] = se
        out["draws_" + suffix] = len(valid)
        out["net_ci" if suffix == "month" else "net_ci_3month"] = (
            _interval(valid) if supported else None
        )
        if suffix == "month" and se is not None and se > 0 and np.ptp(pnl) > 0:
            out["row_equivalent"] = float(pnl.var(ddof=1) / se**2)
            out["mde80"] = POWER_FACTOR * se
    return out


def calibration(calendar, dates, x, y, *, weight=None):
    """Recenter in every draw, both overall and separately within each year."""
    idx = calendar.index(dates)
    x, y = np.asarray(x, float), np.asarray(y, float)
    w = np.ones(len(dates)) if weight is None else np.asarray(weight, float)
    if (
        not len(dates)
        or any(a.shape != idx.shape or not np.isfinite(a).all() for a in (x, y, w))
        or (w <= 0).any()
    ):
        raise ValueError("Expected complete paired forecasts and positive weights")

    # Month sums are sufficient for all slopes. Row zero is the original sample.
    draws = np.vstack((np.ones(len(calendar.months)), calendar.counts))
    moments = np.zeros((len(calendar.months), 5))
    np.add.at(moments, idx, w[:, None] * np.column_stack((np.ones(len(x)), x, y, x * x, x * y)))
    n, sx, sy, xx, xy = (draws @ moments).T
    between_xx, between_xy = np.zeros(len(n)), np.zeros(len(n))
    years = np.array([m[:4] for m in calendar.months])
    annual = {}
    for year in np.unique(years):
        take = years == year
        count, ax, ay = (draws[:, take] @ moments[take, :3]).T
        if count[0] == 0:
            continue
        annual[str(year)] = dict(x=float(ax[0] / count[0]), y=float(ay[0] / count[0]))
        # A year omitted from a bootstrap draw contributes zero to both terms.
        between_xx += np.nan_to_num(_ratio(ax * ax, count))
        between_xy += np.nan_to_num(_ratio(ax * ay, count))
    origin = _ratio(xy, xx)

    def slope(bx, by):
        # A nearly constant predictor can have roundoff-sized centered variance.
        var = xx - bx
        return _ratio(xy - by, np.where(var > 1e-12 * xx, var, 0))

    centered = slope(_ratio(sx * sx, n), _ratio(sx * sy, n))
    slopes = dict(
        origin=origin,
        centered=centered,
        intercept=_ratio(sy - centered * sx, n),
        within_year=slope(between_xx, between_xy),
        vs_zero=_ratio(xx - 2 * xy, n),
        annual_means_vs_zero=_ratio(between_xx - 2 * between_xy, n),
        within_year_vs_zero=_ratio(xx - between_xx - 2 * (xy - between_xy), n),
    )
    out = dict(n=len(x), annual=annual, mean_x=float(sx[0] / n[0]), mean_y=float(sy[0] / n[0]))
    for key, values in slopes.items():
        out[key] = _number(values[0])
        out[key + "_ci"] = _interval(values[1:]) if len(np.unique(idx)) > 1 else None
    return out


def _trials(x, y, w, risk, common, years, event, group, signs, *, batch=64):
    """Refit market and full models. Every column uses one coherent signed history."""
    total = np.zeros((len(signs), 6))
    observed = np.full((len(x), 2), np.nan)
    groups = signs.shape[1]
    k = 1 + len(FEATURES)
    for year in np.unique(years[event]):
        train, test = years < year, event & (years == year)
        if not train.any():
            raise ValueError("Every evaluation year needs earlier training rows")
        gram = x[train].T @ (x[train] * w[train, None]) + PENALTY * np.eye(x.shape[1])
        # Each group is wholly inside or outside a calendar year. The Gram matrix
        # is unchanged. Only X'Wy changes when each group's labels change sign.
        contrib = np.zeros((groups, x.shape[1]))
        np.add.at(contrib, group[train], x[train] * (w[train] * y[train])[:, None])
        rhs = contrib.T @ signs.T
        full = np.linalg.solve(gram, rhs)
        market = np.linalg.solve(gram[:k, :k], rhs[:k])
        live, r, c = x[test], risk[test, None], common[test, None]
        observed[test, 0] = live @ full[:, 0]
        observed[test, 1] = live[:, :k] @ market[:, 0]
        for start in range(0, len(signs), batch):
            sub = slice(start, start + batch)
            target = y[test, None] * signs[sub][:, group[test]].T
            prediction, control = live @ full[:, sub], live[:, :k] @ market[:, sub]
            excess = prediction * (prediction - 2 * target)
            projected = abs(prediction) * r - COST
            ok = projected > 1e-12
            realized = c + np.sign(prediction) * target * r
            total[sub] += np.column_stack(
                (
                    excess.sum(axis=0),
                    (excess - control * (control - 2 * target)).sum(axis=0),
                    ok.sum(axis=0),
                    (ok * projected).sum(axis=0),
                    (ok * realized).sum(axis=0),
                    (ok & (prediction > 0)).sum(axis=0),
                )
            )
    zero, market, count, forecast, net, longs = total.T
    return observed[event], dict(
        vs_zero=zero / event.sum(),
        vs_market=market / event.sum(),
        approved=count.astype(int),
        forecast=_ratio(forecast, count),
        net=_ratio(net, count),
        long_share=_ratio(longs, count),
    )


def _describe(values):
    observed = values[0]
    valid = values[1:][np.isfinite(values[1:])]
    q = np.quantile(valid, [0.025, 0.5, 0.975]) if len(valid) else [np.nan] * 3
    return dict(
        observed=_number(observed),
        draws=len(valid),
        q025=_number(q[0]),
        median=_number(q[1]),
        q975=_number(q[2]),
        le=int((valid <= observed).sum()) if np.isfinite(observed) else None,
        ge=int((valid >= observed).sum()) if np.isfinite(observed) else None,
        positive=int((valid > 0).sum()),
    )


def symmetry(pool, draws=REFITS, seed=SIGN_SEED):
    """Swap protected side labels jointly across grid and reactions within each block."""
    days, x = _design(pool, np.datetime64("2020-01-01"), np.datetime64("2027-01-01"))
    # Slots are wholly inside a date. The weight of a past row cannot change
    # when computing weights on the combined historical and evaluation table.
    known, y, w, _ = _pairs(pool, days)
    frame = pool.loc[known]
    dates = frame.date.to_numpy(str)
    years = frame.date.str[:4].to_numpy(str)
    event = (years >= "2021") & frame.s.notna().to_numpy()
    if not event.any() or draws < 1:
        raise ValueError("Expected evaluation reactions and positive sign draw count")
    risk = USD * frame.pts.to_numpy(float)
    common = (frame.n_long_net.to_numpy(float) + frame.n_short_net.to_numpy(float)) / 2
    result = dict(draws=draws, seed=seed, n=int(event.sum()))
    trials = []
    for block, keys in (("date", dates), ("month", frame.date.str[:7].to_numpy(str))):
        labels, group = np.unique(keys, return_inverse=True)
        signs = np.ones((draws + 1, len(labels)))
        signs[1:] = np.random.default_rng(seed).choice([-1, 1], size=signs[1:].shape)
        for period, use in (("all", event), ("recent", event & (years >= "2025"))):
            if not use.any():
                continue
            check, values = _trials(x[known], y, w, risk, common, years, use, group, signs)
            # The identity column must independently recover every retained forecast.
            published = frame.loc[use, ["signed_r", "market_r"]].to_numpy(float)
            np.testing.assert_allclose(check, published, atol=1e-12, rtol=0, equal_nan=False)
            approved = abs(check[:, 0]) * risk[use] - COST > 1e-12
            np.testing.assert_array_equal(
                np.where(approved, np.sign(check[:, 0]), 0), frame.loc[use, "v14_side"]
            )
            summary = dict(
                n=int(use.sum()),
                groups=len(labels),
                max_error=float(abs(check - published).max()),
                **{name: _describe(val) for name, val in values.items()},
            )
            if period == "all":
                result[block] = summary
            else:
                result[block]["recent"] = summary
            records = dict(block=block, period=period, draw=np.arange(draws + 1), **values)
            trials.append(pd.DataFrame(records))
    return result, pd.concat(trials, ignore_index=True)


def slot_weights(frame):
    """Equal total mass per occupied half hour of complete evaluation reactions."""
    return 1.0 / frame.groupby(["date", frame.trigger // SLOT]).trigger.transform("size").to_numpy()
