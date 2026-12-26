"""V25 signal diagnostics on uninterrupted ES endpoints before execution costs."""

from math import pi, sqrt

import numpy as np
import pandas as pd

from .m21_paths import FEES, KEY

ID = ["date", "s"]
SEED = 25025
DRAWS = 20_000
PRIOR_ADJUSTED_R2 = 0.0328


def _endpoints(events, paths, *, when, horizon):
    """One dated, uninterrupted reference shared by every side and delay."""
    if (
        events.empty
        or events.date.duplicated().any()
        or events.date.lt("2021-01-01").any()
        or not events.s.between(when, when + 9).all()
        or (events.s % 1).any()
        or paths.duplicated(KEY).any()
        or len(paths) != 4 * len(events)
        or not paths.delay.isin([6, 12]).all()
        or not paths.side.isin([-1, 1]).all()
    ):
        raise ValueError("Expected one evaluation clock and four path keys per date")
    fields = ["endpoint_s", "endpoint"]
    p = paths[[*ID, *fields]]
    known = p.endpoint.notna()
    pairs = p.loc[known, fields].to_numpy(float)
    if (
        not known.equals(p.endpoint_s.notna())
        or not np.isfinite(pairs).all()
        or (pairs % 1).any()
        or (pairs <= 0).any()
        or not (p.loc[known, "endpoint_s"] - p.loc[known, "s"]).between(horizon, horizon + 9).all()
        or p.groupby(ID)[fields].nunique(dropna=False).gt(1).any().any()
    ):
        raise ValueError("All arms must share the same observed or missing endpoint")
    references = p.drop_duplicates(ID)
    frame = events.merge(references, on=ID, validate="1:1").sort_values(ID)
    if len(frame) != len(events) or len(references) != len(events):
        raise ValueError("Path and decision clocks differ")
    return frame


def _panel(events, paths):
    prices = ["prev_mark", "open_mark", "mark"]
    a = events[[*ID, *prices, "d", "open_side"]].copy()
    x = a[prices].to_numpy(float)
    if (
        not np.isfinite(x).all()
        or (x <= 0).any()
        or (x % 1).any()
        or not np.sign(a.mark - a.prev_mark).eq(a.d).all()
        or not np.sign(a.mark - a.open_mark).eq(a.open_side).all()
    ):
        raise ValueError("Invalid signed price comparison")
    frame = _endpoints(a, paths, when=77380, horizon=1800)
    # Common denominator makes the predictor exactly additive across the open.
    frame["overnight"] = (frame.open_mark - frame.prev_mark) / frame.prev_mark
    frame["cash"] = (frame.mark - frame.open_mark) / frame.prev_mark
    frame["pressure"] = (frame.mark - frame.prev_mark) / frame.prev_mark
    frame["response"] = (frame.endpoint - frame.mark) / frame.mark
    frame["points"] = (frame.endpoint - frame.mark) / 4
    return frame


def _ic(x, y):
    if len(x) < 2 or x.nunique() < 2 or y.nunique() < 2:
        return None
    return float(x.corr(y))


def _summary(frame):
    a = frame.loc[frame.response.notna()]
    x, y = a.pressure, a.response
    ic = _ic(x, y)
    overnight = cash = None
    if ic is not None:
        denominator = x.std() * y.std()
        overnight = float(a.overnight.cov(y) / denominator)
        cash = float(a.cash.cov(y) / denominator)
        if abs(ic - overnight - cash) > 1e-10:
            raise ArithmeticError("Closing pressure covariance does not reconcile")
    directional = a.loc[a.d.ne(0)]
    return dict(
        decisions=len(frame),
        paired=len(a),
        missing=len(frame) - len(a),
        nonzero=len(directional),
        ic=ic,
        rank_ic=_ic(x.rank(), y.rank()),
        adjusted_r2=1 - (1 - ic**2) * (len(a) - 1) / (len(a) - 2)
        if ic is not None and len(a) > 2
        else None,
        overnight_component=overnight,
        cash_component=cash,
        overnight_ic=_ic(a.overnight, y),
        cash_ic=_ic((a.mark - a.open_mark) / a.open_mark, y),
        signed_bp=float((directional.d * directional.response).mean() * 1e4)
        if len(directional)
        else None,
        correct=int((directional.d * directional.response > 0).sum()),
        flat=int(directional.response.eq(0).sum()),
        sd_points=float(a.points.std(ddof=0)) if len(a) > 1 else None,
    )


def _months(frame, *, seed=SEED):
    """Whole-month percentile interval for one association, with unequal month sizes."""
    a = frame.loc[frame.response.notna()]
    blocks = pd.period_range(frame.date.min()[:7], frame.date.max()[:7], freq="M")
    report = dict(months=len(blocks), seed=seed, draws=DRAWS, valid=0, lower=None, upper=None)
    if len(blocks) < 2 or _ic(a.pressure, a.response) is None:
        return report
    indexes = blocks.get_indexer(pd.PeriodIndex(a.date.str[:7], freq="M"))
    if len(np.unique(indexes)) < 2:
        return report
    # Center before resampling to reduce cancellation in the second moments.
    x, y = (a[k].to_numpy(float) - a[k].mean() for k in ("pressure", "response"))
    moments = np.zeros((len(blocks), 6))
    np.add.at(moments, indexes, np.column_stack((np.ones(len(x)), x, y, x * x, y * y, x * y)))
    rng = np.random.default_rng(seed)
    ids = rng.integers(0, len(blocks), size=(DRAWS, len(blocks)))
    weights = np.zeros_like(ids, dtype=np.int32)
    np.add.at(weights, (np.arange(DRAWS)[:, None], ids), 1)
    n, sx, sy, xx, yy, xy = (weights @ moments).T
    vx = n * xx - sx * sx
    vy = n * yy - sy * sy
    valid = (n > 1) & (vx > 1e-12 * n * xx) & (vy > 1e-12 * n * yy)
    report["valid"] = int(valid.sum())
    if valid.any():
        ic = (n * xy - sx * sy)[valid] / np.sqrt((vx * vy)[valid])
        low, high = np.quantile(np.clip(ic, -1, 1), [0.025, 0.975])
        report.update(lower=float(low), upper=float(high))
    return report


def _scale(sd):
    """Illustrative centered-normal sign-following scale, with no stop or delay."""
    rho = sqrt(PRIOR_ADJUSTED_R2)
    factor = sqrt(2 / pi)
    result = dict(
        adjusted_r2=PRIOR_ADJUSTED_R2,
        illustrative_rho=rho,
        gross_points=None if sd is None else rho * factor * sd,
    )
    for delay, cents in FEES.items():
        # $5 per ES index point at the MES multiplier.
        cost = cents / 500
        result[str(delay)] = dict(
            cost_points=cost,
            required_sd_points=cost / (rho * factor),
            required_rho=cost / (sd * factor) if sd else None,
        )
    return result


def audit(events, paths):
    """Inspect the economic hypothesis without fitting, ranking or changing any orders."""
    frame = _panel(events, paths)
    summary = _summary(frame)
    condition = np.sign(frame.overnight) * frame.open_side
    return dict(
        scope="Uninterrupted ES endpoints before latency, fees, capital constraints or exits. No observed hedging flows. Illustrative normal benchmark only.",
        overall=summary,
        annual={yr: _summary(rows) for yr, rows in frame.groupby(frame.date.str[:4])},
        alignment={
            k: _summary(frame.loc[condition.eq(v)])
            for k, v in (("agree", 1), ("oppose", -1), ("flat", 0))
        },
        bootstrap=_months(frame),
        prior=_scale(summary["sd_points"]),
    )
