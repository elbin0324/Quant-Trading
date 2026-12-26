"""Prior-year regressions for V21 entry and the first actionable +R decision.

The entry features never depend on fills. Management gets the path prefix to
the touch, on the clock where the instruction would actually be issued.
"""

import numpy as np
import pandas as pd

from . import m16_learn
from .m12_execution import HOLD
from .m21_events import BASE, MEMORY
from .m21_paths import KEY, MANAGEMENT

ID = ["date", "s"]
DESIGNS = {"base": list(BASE), "full": [*BASE, *MEMORY]}
MANAGER = [*BASE, "approach_side", *MANAGEMENT]
INPUTS = [*ID, "d", "r", *DESIGNS["full"]]
PREFIX = [*KEY, "touch_s", *MANAGEMENT]
ROUTES = (("n_long", 1, 6), ("n_short", -1, 6), ("z_long", 1, 12), ("z_short", -1, 12))
PARAMS = dict(
    loss="squared_error",
    max_iter=32,
    learning_rate=0.05,
    max_depth=2,
    max_leaf_nodes=4,
    min_samples_leaf=200,
    max_bins=63,
    l2_regularization=100.0,
    early_stopping=False,
    random_state=21026,
)


def _events(events):
    if not events.columns.is_unique or events.duplicated(ID).any():
        raise ValueError("Duplicate visit clock or field")
    a = events[INPUTS].sort_values(ID, ignore_index=True)
    dates = pd.to_datetime(a.date, format="%Y-%m-%d", errors="raise")
    if (
        not dates.dt.strftime("%Y-%m-%d").eq(a.date).all()
        or a.date.lt("2020-01-01").any()
        or not np.isfinite(a[INPUTS[1:]].to_numpy(float)).all()
        or (abs(a[DESIGNS["full"]].to_numpy(float)) > 4).any()
        or not a.s.between(0, 82799).all()
        or (a.s % 1).any()
        or (a.r % 1).any()
        or a.r.lt(12).any()
        or not a.d.isin([-1, 1]).all()
    ):
        raise ValueError("Expected dated finite features, signed approaches and whole tick risk")
    return a


def _align(a, paths, *, labels):
    """One quartet per visit. Missing outcomes still need explicit path rows."""
    fields = PREFIX + (["static_gross", "static_net", "trail_net"] if labels else [])
    if not paths.columns.is_unique or len(paths) != len(ROUTES) * len(a):
        raise ValueError("Expected complete ordinary and stress path keys")
    routes = pd.DataFrame([(side, delay) for _, side, delay in ROUTES], columns=["side", "delay"])
    keys = a[ID].merge(routes, how="cross")
    matched = keys.merge(paths[fields], on=KEY, validate="one_to_one", how="left", indicator=True)
    if not matched._merge.eq("both").all():
        raise ValueError("Path does not correspond to an entry decision")
    return matched


def _responses(a, paths):
    """Ordinary observed pairs only. Each missing outcome censors its pair."""
    gross = paths.static_gross.to_numpy(float).reshape(-1, len(ROUTES))[:, :2]
    if np.isinf(gross).any():
        raise ValueError("Infinite static payout")
    # R is fixed at the signal, in ticks. All raw payoff columns are cents.
    long, short = gross.T / (2 * 125 * a.r.to_numpy(float))
    return {"common": long + short, "direction": (long - short) * a.d.to_numpy()}


def _states(a, paths):
    """Keep all and only actionable touches on each side and each delay."""
    active = paths.touch_s.notna()
    rows = paths.loc[active]
    if (
        (rows.touch_s % 1).any()
        or (rows.touch_s <= rows.s + rows.delay).any()
        or (rows.touch_s + rows.delay >= rows.s + HOLD).any()
        or not np.isfinite(rows[MANAGEMENT].to_numpy(float)).all()
        or paths.loc[~active, MANAGEMENT].notna().any().any()
    ):
        raise ValueError("Expected an observed management prefix only at an actionable touch")
    event = a.iloc[rows.index // len(ROUTES)]
    x = np.column_stack(
        (
            event[list(BASE)].to_numpy(float),
            rows.side.to_numpy() * event.d.to_numpy(),
            rows[MANAGEMENT].to_numpy(float),
        )
    )
    return rows, x


def _train(x, y, days, features, *, optional=False):
    """Fit the supplied response and export numeric trees with training support."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    known = np.isfinite(y)
    if np.isinf(y).any() or (not optional and not known.any()):
        raise ValueError("Missing or invalid earlier outcomes")
    record = dict(
        features=features.copy(),
        n=int(known.sum()),
        omitted=int((~known).sum()),
        first=str(days[known].min()) if known.any() else None,
        latest=str(days[known].max()) if known.any() else None,
    )
    if known.any():
        model = HistGradientBoostingRegressor(**PARAMS).fit(x[known], y[known])
        record.update(m16_learn._export(model))
        np.testing.assert_allclose(
            m16_learn.predict(record, x[known]), model.predict(x[known]), rtol=0, atol=1e-12
        )
    return record


def _apply(record, year, features, x):
    if (
        record["features"] != features
        or not record["n"]
        or not "2020-01-01" <= record["first"] <= record["latest"] < year
    ):
        raise ValueError("Incompatible features, empty model or training past the annual cutoff")
    return m16_learn.predict(record, x)


def _entries(a, fits):
    output = []
    for year, rows in a.groupby(a.date.str[:4]):
        if year == "2020":
            continue
        annual = fits[year]
        if annual["year"] != year or annual["params"] != PARAMS:
            raise ValueError("Unexpected forecast year or learner specification")
        result = rows[ID].copy()
        scale = 1.25 * rows.r.to_numpy(float)
        for name, features in DESIGNS.items():
            x = rows[features].to_numpy(float)
            common, direction = (
                scale * _apply(annual[name][key], year, features, x)
                for key in ("common", "direction")
            )
            result[name + "_common"] = common
            result[name + "_direction"] = direction
            result[name + "_side"] = m16_learn.decision(rows.d, common, direction)
        output.append(result)
    if not output:
        raise ValueError("Missing evaluation year")
    return pd.concat(output)


def predict_entry(events, fits):
    """Reconstruct the two entry recommendations without seeing any path."""
    return _entries(_events(events), fits).reset_index(drop=True)


def _scores(a, states, x, fits):
    result = _entries(a, fits)
    uplift = np.full(len(a) * len(ROUTES), np.nan)
    for year, indexes in states.groupby(states.date.str[:4]).indices.items():
        if year == "2020":
            continue
        model = fits[year]["manager"]
        if model["n"]:
            ix = states.index.to_numpy()[indexes]
            scale = 1.25 * a.r.to_numpy(float)[ix // len(ROUTES)]
            uplift[ix] = scale * _apply(model, year, MANAGER, x[indexes])
    live = uplift.reshape(-1, len(ROUTES))[result.index]
    for (prefix, _, _), values in zip(ROUTES, live.T, strict=True):
        result[prefix + "_uplift"] = values
        result[prefix + "_trail"] = (values > 0).astype(int)
    return result.reset_index(drop=True)


def predict(events, paths, fits):
    """Apply the exported models to visits and touch prefixes without outcome fields."""
    a = _events(events)
    states, x = _states(a, _align(a, paths, labels=False))
    return _scores(a, states, x, fits)


def fit(events, paths):
    """Return annual out-of-year scores and portable models, with 2020 as seed."""
    import sklearn.ensemble  # noqa: F401 -- load OpenMP before limiting threads
    from threadpoolctl import threadpool_limits

    a = _events(events)
    if not a.date.str.startswith("2020-").any():
        raise ValueError("Expected the 2020 seed")
    paths = _align(a, paths, labels=True)
    targets = _responses(a, paths)
    states, x = _states(a, paths)
    ordinary = states.delay.eq(6).to_numpy()
    active = states.loc[ordinary]
    risk = 125 * a.r.to_numpy(float)[active.index // len(ROUTES)]
    delta = (active.trail_net.to_numpy(float) - active.static_net.to_numpy(float)) / risk
    fits = {}
    with threadpool_limits(limits=1):
        for year in a.date.str[:4].unique():
            if year == "2020":
                continue
            train = a.date.lt(year).to_numpy()
            days = a.date.to_numpy()[train]
            annual = dict(year=year, params=PARAMS.copy())
            for name, features in DESIGNS.items():
                design = a.loc[train, features].to_numpy(float)
                annual[name] = {
                    key: _train(design, y[train], days, features) for key, y in targets.items()
                }
            earlier = active.date.lt(year).to_numpy()
            annual["manager"] = _train(
                x[ordinary][earlier],
                delta[earlier],
                active.date.to_numpy()[earlier],
                MANAGER,
                optional=True,
            )
            fits[year] = annual
    return _scores(a, states, x, fits), fits
