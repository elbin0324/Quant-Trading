"""Annual protected long-minus-short forecasts. See docs/m14-learn.md."""

import numpy as np
import pandas as pd

from .m2_sim import USD
from .m13_execution import HOLD
from .m14_features import CLOCK, EVENTS, FEATURES

SLOT = 1800
PENALTY = 1600.0
KEY = ["date", "s", "d", "stage", "trigger"]
OUTCOMES = ["n_long_net", "n_short_net"]
TRAIN = [*KEY, "pts", *OUTCOMES, *FEATURES, *EVENTS]
TERMS = ["const", *FEATURES, *EVENTS]


def _design(frame, start, stop):
    """Use only explicit, already-scaled predictors. Preserve input row order."""
    if not frame.columns.is_unique:
        raise ValueError("Duplicate columns")
    days = pd.to_datetime(frame.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    if np.isnat(days).any() or (days < start).any() or (days >= stop).any():
        raise ValueError("Rows outside the designated calendar window")
    values = frame[TERMS[1:]].to_numpy(float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise ValueError("Invalid direction inputs")
    return days, np.column_stack((np.ones(len(frame)), values))


def _pairs(train, days):
    """Separate grid and event rows before assigning weight to resolved pairs."""
    s, d, stage, t, pts = train[KEY[1:] + ["pts"]].to_numpy(float, na_value=np.nan).T
    event = ~np.isnan(s)
    grid = ~event
    net = train[OUTCOMES].to_numpy(float, na_value=np.nan)
    if (
        train.duplicated(KEY).any()
        or not np.isfinite(t).all()
        or (t < 0).any()
        or (t >= 82800).any()
        or (t % 1).any()
        or not np.isfinite(pts).all()
        or (pts < 8).any()
        or (pts > 20).any()
        or (pts % 0.25).any()
        or np.isinf(net).any()
    ):
        raise ValueError("Invalid training observation or execution")
    if (
        (s[event] < 0).any()
        or (s[event] > t[event]).any()
        or (s[event] % 1).any()
        or not np.isin(d[event], (-1, 1)).all()
        or not np.isin(stage[event], (1, 2)).all()
        or not np.array_equal(train.f_attack.to_numpy()[event], d[event])
        or not np.isnan(d[grid]).all()
        or not np.isnan(stage[grid]).all()
        or train.loc[grid, list(EVENTS)].to_numpy().any()
    ):
        raise ValueError("Invalid event or grid identity")

    known = np.isfinite(net).all(axis=1)
    if not known.any():
        raise ValueError("No complete payoff pairs")
    # Use session dates, not wall-clock dates. Every nonempty half-hour gets
    # one quarter of a two-hour observation, including all ties in its divisor.
    slots = days[known].astype(int) * (86400 // SLOT) + t[known].astype(int) // SLOT
    groups, index, count = np.unique(slots, return_inverse=True, return_counts=True)
    weight = (SLOT / HOLD) / count[index]
    long, short = net[known].T
    y = (long - short) / (2 * USD * pts[known])
    dates = days[known]
    sources = {}
    for name, rows in (("grid", grid), ("events", event)):
        used = rows[known]
        sources[name] = dict(
            input_n=int(rows.sum()),
            n=int(used.sum()),
            unresolved=int((rows & ~known).sum()),
            ties=int((y[used] == 0).sum()),
            days=len(np.unique(dates[used])),
            slots=len(np.unique(slots[used])),
            weight=float(weight[used].sum()),
        )
    support = dict(
        first=str(dates.min()),
        latest=str(dates.max()),
        input_n=len(train),
        n=len(y),
        unresolved=int((~known).sum()),
        ties=int((y == 0).sum()),
        days=len(np.unique(dates)),
        months=len(np.unique(dates.astype("datetime64[M]"))),
        slots=len(groups),
        weight=float(weight.sum()),
        sources=sources,
    )
    return known, y, weight, support


def fit_predict(train, test, *, year):
    """Fit on prior grid and level rows. Score only the indicated calendar year.

    Grid rows carry null s, d and stage, and zero event features. The scoring
    frame may combine primary and secondary tapes and needs no outcomes.
    """
    year = int(year)
    cutoff = np.datetime64(f"{year}-01-01")
    days, x = _design(train, np.datetime64("2020-01-01"), cutoff)
    _, live = _design(test, cutoff, np.datetime64(f"{year + 1}-01-01"))
    known, y, weight, support = _pairs(train, days)
    x = x[known]
    gram = x.T @ (weight[:, None] * x)
    rhs = x.T @ (weight * y)
    audit = dict(
        year=year,
        cutoff=str(cutoff),
        **support,
        scored=len(test),
        penalty=PENALTY,
        slot_seconds=SLOT,
        horizon_seconds=HOLD,
        xtwx=gram.tolist(),
        xtwy=rhs.tolist(),
        ytwy=float(y @ (weight * y)),
    )

    def forecast(prefix, terms):
        # Refit each restricted control on the same weighted observations.
        idx = [TERMS.index(term) for term in terms]
        h = gram[np.ix_(idx, idx)]
        system = h + PENALTY * np.eye(len(idx))
        coef = np.linalg.solve(system, rhs[idx])
        audit[prefix + "features"] = terms.copy()
        audit[prefix + "coef"] = coef.tolist()
        audit[prefix + "effective_df"] = float(np.trace(np.linalg.solve(system, h)))
        return np.sum(live[:, idx] * coef, axis=1)

    result = pd.DataFrame(
        dict(
            signed_r=forecast("", TERMS),
            market_r=forecast("market_", ["const", *FEATURES]),
            clock_r=forecast("clock_", ["const", *CLOCK]),
        ),
        index=test.index,
    )
    if not np.isfinite(result.to_numpy()).all():
        raise ArithmeticError("Invalid direction forecast")
    return result, audit
