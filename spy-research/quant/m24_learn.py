"""Annual continuation decisions at V24's single scheduled management review."""

import numpy as np
import pandas as pd

from . import m23_learn
from .m24_paths import FEATURES, KEY

INPUTS = [*KEY, "eligible", *FEATURES]


def _reviews(reviews):
    """Validate observation prefixes without opening either alternative's outcome."""
    if not reviews.columns.is_unique or reviews.duplicated(KEY).any():
        raise ValueError("Duplicate review clock or field")
    a = reviews[INPUTS].sort_values(KEY, ignore_index=True)
    dates = pd.to_datetime(a.date, format="%Y-%m-%d", errors="raise")
    if (
        not dates.dt.strftime("%Y-%m-%d").eq(a.date).all()
        or a.date.lt("2020-01-01").any()
        or not a.s.between(0, 82799).all()
        or (a.s % 1).any()
        or not a.delay.isin([6, 12]).all()
        or not a.duplicated(["date", "s"], keep=False).all()
        or not a.eligible.isin([False, True]).all()
    ):
        raise ValueError("Expected both review clocks for every dated sweep")
    a["eligible"] = a.eligible.astype(bool)
    x = a.loc[a.eligible, list(FEATURES)].to_numpy(float)
    if (
        not np.isfinite(x).all()
        or (abs(x) > 4).any()
        or a.loc[~a.eligible, list(FEATURES)].notna().any().any()
    ):
        raise ValueError("Expected a bounded state for every actionable review and no others")
    return a


def _actions(a, fits):
    outputs = []
    for year, rows in a.groupby(a.date.str[:4]):
        if year == "2020":
            continue
        result = rows[[*KEY, "eligible"]].copy()
        ready = rows.eligible
        prediction, prior = m23_learn._apply(rows.loc[ready], year, fits[year], features=FEATURES)
        result["predicted_gain"] = np.nan
        result["prior_gain"] = np.nan
        result.loc[ready, "predicted_gain"] = prediction
        result.loc[ready, "prior_gain"] = prior
        # An unsupported review has no forecast, so the incumbent order remains.
        result["flatten"] = result.predicted_gain.le(0).astype(int)
        outputs.append(result)
    if not outputs:
        raise ValueError("Missing evaluation year")
    return pd.concat(outputs, ignore_index=True)


def fit(reviews):
    """Estimate hold minus flatten in dollars on earlier ordinary paired reviews."""
    from threadpoolctl import threadpool_limits

    a = _reviews(reviews)
    ordinary = a.eligible & a.delay.eq(6)
    states = a.loc[ordinary]
    y = reviews.sort_values(KEY, ignore_index=True).loc[ordinary, "gain"].to_numpy(float)
    if np.isinf(y).any():
        raise ValueError("Expected a finite paired review value or a missing observation")
    fits = {}
    with threadpool_limits(limits=1):
        for year in a.date.str[:4].unique():
            if year != "2020":
                earlier = states.date.lt(year)
                fits[year] = m23_learn._fit(
                    states.loc[earlier], y[earlier], year, features=FEATURES
                )
    return _actions(a, fits), fits


def predict(reviews, fits):
    """Recreate both latency decisions from state prefixes and earlier-year fits."""
    return _actions(_reviews(reviews), fits)


def verify(reviews, actions, fits):
    """Reconstruct every action without reading either exit alternative."""
    expected = predict(reviews, fits)
    observed = actions.sort_values(KEY, ignore_index=True)
    if not observed.columns.is_unique or not set(expected).issubset(observed):
        raise ValueError("Missing management choices or forecasts")
    try:
        pd.testing.assert_frame_equal(
            expected, observed[expected.columns], check_dtype=False, rtol=0, atol=1e-10
        )
    except AssertionError as exc:
        raise ValueError("V24 management actions differ from prior-year replay") from exc
    return True


def _mean(values):
    return float(values.mean()) if len(values) else None


def _comparison(block, estimate):
    """Hypothetical outcomes on the common list, without funding or occupancy."""
    flat = estimate.le(0)
    observed = estimate.notna() & block.gain.notna()
    net = block.flat_net.where(flat, block.hold_net)
    complete = block.hold_net.notna().all() and block.flat_net.notna().all()
    return dict(
        flatten=int(flat.sum()),
        changed=int(flat.ne(block.flatten).sum()),
        mse=_mean((estimate[observed] - block.gain[observed]) ** 2),
        gain_vs_hold=float((net - block.hold_net).sum() / 100) if complete and len(net) else None,
        net_per_opportunity=_mean(net / 100) if complete else None,
    )


def _diagnostic(block):
    ready = block.loc[block.eligible]
    live = ready.loc[ready.predicted_gain.notna()]
    priced = block.hold_net.notna() & block.flat_net.notna()
    outside = live[list(FEATURES)].astype(bool)
    return dict(
        opportunities=len(block),
        paired=int(priced.sum()),
        missing=int((~priced).sum()),
        n=len(ready),
        fitted=len(live),
        any_outside=int(outside.any(axis=1).sum()),
        features={key: int(outside[key].sum()) for key in FEATURES},
        age_below=int(live.age_below.sum()),
        age_above=int(live.age_above.sum()),
        age_seconds=_mean(ready.age_seconds),
        age_z=_mean(live.age_z),
        age_contribution=_mean(live.age_contribution),
        age_sign_changes=int(
            (live.predicted_gain - live.age_contribution).le(0).ne(live.flatten).sum()
        ),
        frozen=_comparison(block, block.predicted_gain),
        without_age=_comparison(block, block.alternate),
    )


def _by_delay(block):
    return {str(delay): _diagnostic(block.loc[block.delay.eq(delay)]) for delay in (6, 12)}


def support(reviews, actions, fits):
    """Audit age extrapolation and a post-study refit without that term.

    Supply all reviews including the seed. The diagnostic never changes the
    registered actions, orders, exposure or account. Both choices use the
    complete opportunity list and preserve compulsory holds without a review.
    """
    from threadpoolctl import threadpool_limits

    verify(reviews, actions, fits)
    rows = reviews.sort_values(KEY, ignore_index=True)
    labels = rows.eligible.eq(1) & rows.delay.eq(6)
    data = rows.merge(actions, on=[*KEY, "eligible"], validate="1:1")
    alternate = [k for k in FEATURES if k != "age"]
    index = FEATURES.index("age")
    annual, parts = {}, []
    with threadpool_limits(limits=1):
        for year, frame in data.groupby(data.date.str[:4]):
            previous = rows.loc[labels & rows.date.lt(year)]
            earlier = previous.loc[previous.gain.notna()]
            model = fits[year]
            if len(earlier) != model["n"] or len(previous) - len(earlier) != model["omitted"]:
                raise ValueError("Support audit requires complete prior-year training observations")
            reduced = m23_learn._fit(
                previous, previous.gain.to_numpy(float), year, features=alternate
            )
            ready = frame.eligible.eq(1)
            other, _ = m23_learn._apply(frame.loc[ready], year, reduced, features=alternate)
            # Use a separate table of outside-support flags. Keep the original
            # states untouched for both sets of action predictions.
            table = frame[
                ["delay", "eligible", "gain", "hold_net", "flat_net", "predicted_gain", "flatten"]
            ].copy()
            table["eligible"] = ready
            table["age_seconds"] = 60 * frame.age
            table["alternate"] = np.nan
            table.loc[ready, "alternate"] = other
            table[list(FEATURES)] = False
            table["age_below"] = table["age_above"] = False
            table["age_z"] = table["age_contribution"] = np.nan
            details = dict(
                n=len(earlier), age_min_seconds=None, age_max_seconds=None, age_sd_seconds=None
            )
            if len(earlier):
                low = earlier[list(FEATURES)].min()
                high = earlier[list(FEATURES)].max()
                prefix = frame.loc[ready, list(FEATURES)]
                table.loc[ready, list(FEATURES)] = prefix.lt(low) | prefix.gt(high)
                table.loc[ready, "age_below"] = prefix.age.lt(low.age)
                table.loc[ready, "age_above"] = prefix.age.gt(high.age)
                z = (prefix.age - model["center"][index]) / model["scale"][index]
                table.loc[ready, "age_z"] = z
                table.loc[ready, "age_contribution"] = z * model["coef"][index]
                details.update(
                    age_min_seconds=float(60 * low.age),
                    age_max_seconds=float(60 * high.age),
                    age_sd_seconds=float(60 * earlier.age.std(ddof=0)),
                )
            annual[year] = dict(training=details, **_by_delay(table))
            parts.append(table)
    return dict(
        scope="Post-study elapsed-time support and age-free annual refit on overlapping opportunities before funding. All figures in USD except age in seconds and standardized age.",
        annual=annual,
        overall=_by_delay(pd.concat(parts, ignore_index=True)),
    )
