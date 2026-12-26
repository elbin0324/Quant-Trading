"""Annual forecasts for Model 13. See docs/m13-learn.md."""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m13_signal import FEATURES as SIGNAL_FEATURES

FEATURES = (*SIGNAL_FEATURES, "pts")
OUTCOMES = ["n_long_net", "n_short_net"]
COMMON_SHRINK = 0.5
LOSSES = dict(direction="log_loss", magnitude="poisson", common="squared_error")
PARAMS = dict(
    max_iter=48,
    learning_rate=0.04,
    max_leaf_nodes=4,
    min_samples_leaf=80,
    max_bins=31,
    l2_regularization=20.0,
    random_state=13026,
    early_stopping=False,
)


def _inputs(frame, start, stop):
    """Only explicit decision-time predictors enter the three estimators."""
    if not frame.columns.is_unique:
        raise ValueError("Duplicate columns")
    days = pd.to_datetime(frame.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    if np.isnat(days).any() or (days < start).any() or (days >= stop).any():
        raise ValueError("Observations outside the designated time window")
    x = frame[list(FEATURES)].to_numpy(float, na_value=np.nan)
    pts = frame.pts.to_numpy(float)
    d = frame.d.to_numpy(float)
    if (
        not np.isfinite(x).all()
        or not np.isin(d, [-1, 1]).all()
        or (frame.atr <= 0).any()
        or (frame.current_atr <= 0).any()
        or (pts < 8).any()
        or (pts > 20).any()
        or (pts % 0.25).any()
    ):
        raise ValueError("Invalid decision features or protective distance")
    return days, x, d, pts * USD


def _learn(x, diff, common, test):
    from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

    # A tie has no directional weight. Keep it in both conditional mean fits.
    magnitude = np.abs(diff)
    moving = magnitude > 0
    better = diff[moving] > 0
    if not len(better):
        share = np.full(len(test), 0.5)
    elif (better == better[0]).all():
        share = np.full(len(test), float(better[0]))
    else:
        model = HistGradientBoostingClassifier(loss=LOSSES["direction"], **PARAMS)
        model.fit(x[moving], better, sample_weight=magnitude[moving])
        share = model.predict_proba(test)[:, 1]

    def estimate(name, y):
        if (y == y[0]).all():
            return np.full(len(test), y[0])
        reg = HistGradientBoostingRegressor(loss=LOSSES[name], **PARAMS)
        return reg.fit(x, y).predict(test)

    return share, estimate("magnitude", magnitude), estimate("common", common)


def fit_predict(train, test, *, year):
    """Train through prior September. Score prior Q4 and year without reading outcomes.

    Supply ordinary training paths in train. Test may include secondary-tape rows,
    even with repeated indices. Predictions follow its original order and index.
    """
    year = int(year)
    cutoff = np.datetime64(f"{year - 1}-10-01")
    prior, x, d, risk = _inputs(train, np.datetime64("2020-01-01"), cutoff)
    live, features, direction, dollars = _inputs(test, cutoff, np.datetime64(f"{year + 1}-01-01"))
    net = train[OUTCOMES].to_numpy(float, na_value=np.nan)
    paired = np.isfinite(net).all(axis=1)
    if np.isinf(net).any() or not paired.any():
        raise ValueError("Invalid or missing historical payoff pairs")
    prior = prior[paired]
    long, short = net[paired].T
    diff = d[paired] * (long - short) / (2 * risk[paired])
    # Restore the ordinary fee before training. A canceled pair has net zero.
    common = ((long + short) / 2 + COST) / risk[paired]
    if len(test):
        p, mag, raw = _learn(x[paired], diff, common, features)
    else:
        p, mag, raw = (np.empty(0) for _ in range(3))
    scaled = COMMON_SHRINK * raw
    shared = scaled * dollars - COST
    advantage = (2 * p - 1) * mag
    delta = direction * advantage * dollars
    buy, sell = shared + delta, shared - delta
    side = np.where(buy == sell, direction, np.sign(buy - sell))
    result = pd.DataFrame(
        dict(
            p_follow=p,
            mag_r=mag,
            raw_common_r=raw,
            common_r=scaled,
            edge_r=np.abs(advantage),
            p_long=buy,
            p_short=sell,
            best_side=side.astype(np.int8),
            score=np.maximum(buy, sell) / dollars,
        ),
        index=test.index,
    )
    if not np.isfinite(result.to_numpy()).all() or (mag < 0).any():
        raise ArithmeticError("Invalid forecast")
    calibration = int((live < np.datetime64(f"{year}-01-01")).sum())
    audit = dict(
        year=year,
        cutoff=str(cutoff),
        first=str(prior.min()),
        latest=str(prior.max()),
        n=len(prior),
        input_n=len(train),
        days=len(np.unique(prior)),
        months=len(np.unique(prior.astype("datetime64[M]"))),
        unresolved=len(train) - len(prior),
        contrast_n=int(np.count_nonzero(diff)),
        contrast_mass_r=float(np.abs(diff).sum()),
        features=list(FEATURES),
        losses=LOSSES.copy(),
        params=PARAMS.copy(),
        common_shrink=COMMON_SHRINK,
        scored=len(test),
        calibration_n=calibration,
        eval_n=len(test) - calibration,
    )
    return result, audit
