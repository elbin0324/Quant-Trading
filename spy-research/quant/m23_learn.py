"""V23 annual dollar estimate for the direction already specified by the setup.

The mechanical book is independent of training support. The second book
uses the forecast only to pass or accept that same market direction.
"""

import numpy as np
import pandas as pd

from .m2_sim import COST
from .m21_paths import DELAYS, KEY
from .m23_events import FEATURES

ID = ["date", "s"]
FLAGS = [f"{tag}_{side}_trail" for tag in ("n", "z") for side in ("long", "short")]
INPUTS = [*ID, "d", "rule", *FEATURES]
PENALTY = 200.0


def _events(events):
    if not events.columns.is_unique or events.duplicated(ID).any():
        raise ValueError("Duplicate decision clock or field")
    ordered = events.sort_values(ID, ignore_index=True)
    a = ordered[INPUTS]
    dates = pd.to_datetime(a.date, format="%Y-%m-%d", errors="raise")
    x = a[list(FEATURES)].to_numpy(float)
    if (
        not dates.dt.strftime("%Y-%m-%d").eq(a.date).all()
        or a.date.lt("2020-01-01").any()
        or not a.s.between(0, 82799).all()
        or (a.s % 1).any()
        or not a[["d", "rule"]].isin([-1, 1]).all().all()
        or not np.isfinite(x).all()
        or (abs(x) > 4).any()
        or not a.f_follow.eq(a.rule * a.d).all()
        or not a.f_open.isin([0, 1]).all()
        or (
            "kind" in ordered
            and (
                not ordered.kind.isin(["pre", "open"]).all()
                or not ordered.kind.eq("open").eq(a.f_open).all()
            )
        )
    ):
        raise ValueError("Expected resolved and consistently oriented setup features")
    return a


def _target(a, paths):
    """Select only the prescribed action's ordinary trailing payout in dollars."""
    if (
        not paths.columns.is_unique
        or paths.duplicated(KEY).any()
        or len(paths) != 4 * len(a)
        or not paths.side.isin([-1, 1]).all()
        or not paths.delay.isin(DELAYS).all()
        or not pd.MultiIndex.from_frame(paths[ID]).isin(pd.MultiIndex.from_frame(a[ID])).all()
    ):
        raise ValueError("Expected complete matching path keys")
    keys = pd.MultiIndex.from_frame(a[ID].assign(side=a.rule, delay=6)[KEY])
    cents = paths.set_index(KEY).trail_gross.reindex(keys).to_numpy(float)
    if np.isinf(cents).any() or (cents[np.isfinite(cents)] % 125).any():
        raise ValueError("Expected observed MES ticks in cents or an unpriced path")
    return cents / 100


def _fit(earlier, y, year, *, features=FEATURES):
    observed = np.isfinite(y)
    rows = earlier.loc[observed]
    record = dict(
        year=year,
        features=list(features),
        penalty=PENALTY,
        n=len(rows),
        omitted=len(earlier) - len(rows),
        dates=int(rows.date.nunique()),
        first=None,
        latest=None,
        intercept=None,
        center=None,
        scale=None,
        coef=None,
    )
    if rows.empty:
        return record
    x = rows[list(features)].to_numpy(float)
    center, scale = x.mean(axis=0), x.std(axis=0)
    # Exact constants can have tiny nonzero computed variance after centering.
    constant = np.ptp(x, axis=0) == 0
    center[constant] = x[0, constant]
    scale[constant] = 1
    z = (x - center) / scale
    intercept = float(y[observed].mean())
    system = z.T @ z + PENALTY * np.eye(z.shape[1])
    beta = np.linalg.solve(system, z.T @ (y[observed] - intercept))
    record.update(
        first=str(rows.date.min()),
        latest=str(rows.date.max()),
        intercept=intercept,
        center=center.tolist(),
        scale=scale.tolist(),
        coef=beta.tolist(),
    )
    return record


def _apply(rows, year, model, *, features=FEATURES):
    if (
        model["year"] != year
        or model["features"] != list(features)
        or model["penalty"] != PENALTY
        or model["n"] < 0
    ):
        raise ValueError("Wrong annual model or ridge specification")
    if not model["n"]:
        if any(
            model[k] is not None
            for k in ("first", "latest", "intercept", "center", "scale", "coef")
        ):
            raise ValueError("An unsupported year must not contain a fitted estimate")
        return np.full(len(rows), np.nan), np.nan
    mu = model["intercept"]
    center, scale, beta = (np.asarray(model[k], float) for k in ("center", "scale", "coef"))
    if (
        not "2020-01-01" <= model["first"] <= model["latest"] < year
        or not np.isfinite(mu)
        or any(
            v.shape != (len(features),) or not np.isfinite(v).all() for v in (center, scale, beta)
        )
        or (scale <= 0).any()
    ):
        raise ValueError("Invalid prior-year fit")
    x = rows[list(features)].to_numpy(float)
    return mu + np.sum((x - center) / scale * beta, axis=1), mu


def _scores(a, fits):
    outputs = []
    for year, rows in a.groupby(a.date.str[:4]):
        if year == "2020":
            continue
        estimate, prior = _apply(rows, year, fits[year])
        scored = rows[ID].copy()
        scored["full_side"] = rows.rule.astype(int)
        scored["base_side"] = np.where(estimate > COST + 1e-12, rows.rule, 0).astype(int)
        scored["predicted_gross"] = estimate
        scored["prior_gross"] = prior
        scored[FLAGS] = 1
        outputs.append(scored)
    if not outputs:
        raise ValueError("Missing evaluation year")
    return pd.concat(outputs, ignore_index=True)


def fit(events, paths):
    """Return year-ahead scores and portable prior-year ridge fits."""
    from threadpoolctl import threadpool_limits

    a = _events(events)
    y = _target(a, paths)
    fits = {}
    with threadpool_limits(limits=1):
        for year in a.date.str[:4].unique():
            if year != "2020":
                earlier = a.date.lt(year)
                fits[year] = _fit(a.loc[earlier], y[earlier], year)
    return _scores(a, fits), fits


def predict(events, fits):
    """Replay the rule and veto using entry features and annual parameters only."""
    return _scores(_events(events), fits)


def verify(events, scores, fits):
    """Reject any score, direction, or management instruction that fails replay."""
    expected = predict(events, fits)
    observed = scores.sort_values(ID, ignore_index=True)
    if not observed.columns.is_unique or not set(expected).issubset(observed):
        raise ValueError("Incomplete saved forecasts")
    try:
        pd.testing.assert_frame_equal(
            expected, observed[expected.columns], check_dtype=False, rtol=0, atol=1e-10
        )
    except AssertionError as exc:
        raise ValueError("V23 forecasts differ from prior-year replay") from exc
    return True
