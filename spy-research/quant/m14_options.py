"""Lagged Cboe volatility context for a separate V14 hypothesis."""

import numpy as np
import pandas as pd

from . import m14_learn as learn

INDICES = ("VIX", "VIX9D", "VIX3M", "VVIX", "SKEW", "VIX1D")
FACTORS = ("iv", "short", "term", "volvol", "skew", "one_day")
EXTRA = [*FACTORS, "reaction_stress", "trend_stress"]
LAUNCH = "2023-04-24"


def calendar(sessions, exchange_days, prices):
    """Use one common equity session and at least a day before futures open."""
    s = pd.DatetimeIndex(sessions)
    days = pd.DatetimeIndex(exchange_days)
    if (
        not s.is_unique
        or not s.is_monotonic_increasing
        or not days.is_unique
        or not days.is_monotonic_increasing
        or not prices.index.is_unique
    ):
        raise ValueError("Ambiguous calendar")
    ids = days.searchsorted(s - pd.Timedelta(days=2), side="right") - 1
    if (ids < 0).any():
        raise ValueError("Insufficient history")
    old = days[ids]
    ages = (s - old).days
    if (ages < 2).any() or (ages > 5).any():
        raise ValueError("Stale or unavailable previous close")
    obs = prices.loc[:, list(INDICES)].reindex(old).reset_index(drop=True)
    obs.loc[old < pd.Timestamp(LAUNCH), "VIX1D"] = np.nan
    if ((obs <= 0) | np.isinf(obs)).any().any():
        raise ValueError("Nonpositive or infinite index level")
    # Fixed scales in log-ratio or volatility points, no sample normalization.
    x = pd.DataFrame(
        dict(
            iv=np.log(obs.VIX / 20) / 0.4,
            short=np.log(obs.VIX9D / obs.VIX) / 0.15,
            term=np.log(obs.VIX / obs.VIX3M) / 0.10,
            volvol=(obs.VVIX - 100) / 25,
            skew=(obs.SKEW - 135) / 20,
            one_day=np.log(obs.VIX1D / obs.VIX9D) / 0.4,
        )
    )
    x = x.clip(-3, 3).fillna(0.0)
    return pd.DataFrame(
        dict(
            date=s.strftime("%Y-%m-%d"),
            asof=old.strftime("%Y-%m-%d"),
            available=obs.notna().sum(axis=1),
            has_one=obs.VIX1D.notna(),
        )
    ).join(x)


def options(x, lagged):
    """Return an index-aligned, finite block. Missing prices contribute zero."""
    z = lagged.set_index("date", verify_integrity=True).reindex(x.date)
    stamp = pd.to_datetime(z.index) - pd.to_datetime(z["asof"].to_numpy())
    if not np.all((stamp.days >= 2) & (stamp.days <= 5)):
        raise ValueError("Invalid lagged calendar")
    z = z[list(FACTORS)].set_axis(x.index)
    if not np.isfinite(z.to_numpy()).all() or (abs(z) > 3).any().any():
        raise ValueError("Invalid volatility context")
    stress = z.short
    z["reaction_stress"] = x.f_rule * stress
    z["trend_stress"] = (x.f_hour * stress).clip(-4, 4)
    return z


def extended(seed, events, lagged):
    """Augment the same exact training design. Never touch evaluation outcomes to score."""
    train = pd.concat(
        [seed[learn.TRAIN], events.loc[events.date < "2026", learn.TRAIN]], ignore_index=True
    )
    train = train.sort_values(["date", "trigger", "s", "d", "stage"], ignore_index=True)
    result = pd.Series(index=events.index, dtype=float)
    if not events.index.is_unique:
        raise ValueError("Duplicate index")
    factors = options(train, lagged)
    score_features = options(events, lagged)
    fits = {}
    for year, test in events.groupby(events.date.str[:4]):
        past = train[train.date < year]
        end = np.datetime64(year + "-01-01")
        days, x = learn._design(past, np.datetime64("2020-01-01"), end)
        _, v = learn._design(test, end, np.datetime64(str(int(year) + 1) + "-01-01"))
        valid, y, w, audit = learn._pairs(past, days)
        x = np.column_stack([x, factors.loc[past.index]])[valid]
        live = np.column_stack([v, score_features.loc[test.index]])
        gram = x.T @ (x * w[:, None])
        rhs = x.T @ (w * y)
        system = gram + learn.PENALTY * np.eye(len(rhs))
        count = len(learn.TERMS)
        base = np.linalg.solve(system[:count, :count], rhs[:count])
        np.testing.assert_allclose(live[:, :count] @ base, test.signed_r, rtol=0, atol=1e-12)
        coef = np.linalg.solve(system, rhs)
        result.loc[test.index] = live @ coef
        fits[year] = dict(
            features=learn.TERMS + EXTRA,
            coef=coef.tolist(),
            penalty=learn.PENALTY,
            latest=audit["latest"],
            n=audit["n"],
        )
    if not np.isfinite(result).all():
        raise ValueError("Unscored input")
    return result, fits
