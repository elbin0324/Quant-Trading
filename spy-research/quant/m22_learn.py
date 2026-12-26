"""V22 annual entry estimates on paired gross dollars from deterministic trailing.

One estimator is shared by both horizons. The BASE model uses the two
approach-relative actions. FULL includes signed market context and learns
long and short actions. Scores expose the same approach-relative convention.
"""

import numpy as np
import pandas as pd

from . import m16_learn, m21_learn
from .m21_learn import ID, PARAMS, ROUTES
from .m21_paths import KEY
from .m22_context import FEATURES

CORE = m21_learn.DESIGNS["full"].copy()
DESIGNS = {"base": CORE, "full": [*CORE, *FEATURES]}
TARGETS = {"base": ("follow", "fade"), "full": ("long", "short")}
INPUTS = [*ID, "d", "r", *DESIGNS["full"]]


def _events(events):
    core = m21_learn._events(events)
    ordered = events.sort_values(ID, ignore_index=True)
    extra = ordered[list(FEATURES)]
    x = extra.to_numpy(float)
    if (
        not np.isfinite(x).all()
        or (abs(x) > 4).any()
        or not extra.a_d.eq(core.d).all()
        or not extra.a_level_d.isin([-1, 1]).all()
        or ("level_d" in ordered and not extra.a_level_d.eq(ordered.level_d).all())
    ):
        raise ValueError("Expected bounded features with a signed approach at each visit")
    return pd.concat([core, extra], axis=1, verify_integrity=True)


def _targets(a, paths):
    """Both arms train on exactly the same fully priced ordinary pairs."""
    if not paths.columns.is_unique or len(paths) != len(ROUTES) * len(a):
        raise ValueError("Expected four path keys per decision")
    routes = pd.DataFrame([(side, delay) for _, side, delay in ROUTES], columns=["side", "delay"])
    keys = a[ID].merge(routes, how="cross")
    labeled = keys.merge(
        paths[[*KEY, "trail_gross"]], on=KEY, how="left", validate="1:1", indicator=True
    )
    if not labeled._merge.eq("both").all():
        raise ValueError("Unmatched trailing path")
    cents = labeled.trail_gross.to_numpy(float).reshape(-1, len(ROUTES))[:, :2]
    if (cents[np.isfinite(cents)] % 125).any() or np.isinf(cents).any():
        raise ValueError("Expected gross cents from whole MES ticks or a missing outcome")
    dollars = cents / 100
    dollars[np.isnan(dollars).any(axis=1)] = np.nan
    long, short = dollars.T
    up = a.d.to_numpy() == 1
    return dict(
        follow=np.where(up, long, short),
        fade=np.where(up, short, long),
        long=long,
        short=short,
    )


def _scores(a, fits):
    output = []
    for year, rows in a.groupby(a.date.str[:4]):
        if year == "2020":
            continue
        annual = fits[year]
        if annual["year"] != year or annual["params"] != PARAMS:
            raise ValueError("Unexpected forecast year or learner specification")
        result = rows[ID].copy()
        for name, features in DESIGNS.items():
            x = rows[features].to_numpy(float)
            first, second = (
                m21_learn._apply(annual[name][key], year, features, x) for key in TARGETS[name]
            )
            common = (first + second) / 2
            direction = (first - second) / 2
            if name == "full":
                direction *= rows.d.to_numpy()
            result[name + "_common"] = common
            result[name + "_direction"] = direction
            result[name + "_side"] = m16_learn.decision(rows.d, common, direction)
        # These are standing instructions. A path that never reaches an
        # actionable touch automatically retains its original protection.
        for prefix, _, _ in ROUTES:
            result[prefix + "_trail"] = 1
        output.append(result)
    if not output:
        raise ValueError("Missing evaluation year")
    return pd.concat(output, ignore_index=True)


def predict(events, fits):
    """Reconstruct the entry actions and management instructions without any paths."""
    return _scores(_events(events), fits)


def fit(events, paths):
    """Fit on earlier years only and export the corresponding annual tree records."""
    import sklearn.ensemble  # noqa: F401 -- load OpenMP before limiting threads
    from threadpoolctl import threadpool_limits

    a = _events(events)
    if not a.date.str.startswith("2020-").any():
        raise ValueError("Expected the 2020 seed")
    targets = _targets(a, paths)
    fits = {}
    with threadpool_limits(limits=1):
        for year in a.date.str[:4].unique():
            if year == "2020":
                continue
            earlier = a.date.lt(year).to_numpy()
            days = a.date.to_numpy()[earlier]
            annual = dict(year=year, params=PARAMS.copy())
            for name, features in DESIGNS.items():
                x = a.loc[earlier, features].to_numpy(float)
                annual[name] = {
                    key: m21_learn._train(x, targets[key][earlier], days, features)
                    for key in TARGETS[name]
                }
            fits[year] = annual
    return _scores(a, fits), fits
