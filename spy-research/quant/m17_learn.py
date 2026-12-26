"""Annual mirrored regressions on fixed ES clocks, with paired sector comparisons."""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m17_clock import CASH, GRID
from .m17_clock import FEATURES as ES
from .m17_context import FEATURES as ETF

ID = ["date", "s"]
CLOCK = [*ID, "cash", "pts", *ES]
BREADTH = [*ID, "c_ok", *ETF]
OUTCOMES = [f"n_{side}_{key}" for side in ("long", "short") for key in ("reason", "gross")]
DESIGNS = {"momentum": ("es_return",), "es": ES, "breadth": (*ES, *ETF), "all": ES}
PENALTY = 1600.0


def inputs(clock, breadth):
    """Retain every valid ES clock, including cash clocks with missing ETF coverage."""
    for table in (clock, breadth):
        if not table.columns.is_unique or table.duplicated(ID).any():
            raise ValueError("Duplicate input fields or anchor")
    a = clock[CLOCK].merge(breadth[BREADTH], on=ID, how="left", validate="one_to_one")
    cash = a.s.isin(CASH)
    if (
        not a.s.isin(GRID).all()
        or not a.cash.eq(cash).all()
        or not a.pts.between(4, 20).all()
        or (a.pts % 0.25).any()
        or not a.loc[cash, "c_ok"].isin([0, 1]).all()
        or a.loc[cash, list(ETF)].isna().any().any()
    ):
        raise ValueError("Invalid ES grid, stop distance or missing cash clock")
    a.loc[~cash, ["c_ok", *ETF]] = 0
    x = a[[*ES, *ETF]].to_numpy(float)
    if (
        not np.isfinite(x).all()
        or (abs(x) > 4).any()
        or a.loc[a.c_ok.eq(0), list(ETF)].ne(0).any().any()
    ):
        raise ValueError("Expected bounded directional inputs and neutral unavailable data")
    dates = pd.to_datetime(a.date, format="%Y-%m-%d", errors="raise")
    if not dates.dt.strftime("%Y-%m-%d").eq(a.date).all() or a.date.lt("2020-01-01").any():
        raise ValueError("Invalid session date")
    return a


def _labeled(features, paths):
    if len(features) != len(paths) or paths.duplicated(ID).any():
        raise ValueError("Execution panel has missing or duplicate rows")
    a = features.merge(paths[ID + OUTCOMES], on=ID, how="left", validate="one_to_one")
    priced = np.ones(len(a), bool)
    for side in ("long", "short"):
        reason = a["n_" + side + "_reason"]
        gross = a["n_" + side + "_gross"]
        if (
            not reason.isin(["time", "stop", "gap", "cancel", "unresolved"]).all()
            or not gross.isna().equals(reason.eq("unresolved"))
            or np.isinf(gross).any()
            or (reason.eq("cancel") & gross.ne(0)).any()
        ):
            raise ValueError("Expected matched ordinary paths and valid outcomes")
        priced &= reason.isin(["time", "stop", "gap"]).to_numpy()
    risk = USD * a.pts
    a["c_target"] = ((a.n_long_gross + a.n_short_gross) / (2 * risk)).where(priced)
    a["d_target"] = ((a.n_long_gross - a.n_short_gross) / (2 * risk)).where(priced)
    return a


def _ridge(x, y):
    gram = x.T @ x
    system = gram + PENALTY * np.eye(x.shape[1])
    return np.linalg.solve(system, x.T @ y).tolist(), float(np.trace(np.linalg.solve(system, gram)))


def fit(history, *, year):
    """X is signed for D. C uses folded and centered inputs and a penalized intercept."""
    year = int(year)
    if history.date.ge(f"{year}-01-01").any() or history.date.lt("2020-01-01").any():
        raise ValueError("Only completed earlier years may enter a fit")
    records = {}
    for name, terms in DESIGNS.items():
        use = history if name == "all" else history.loc[history.cash.eq(1)]
        train = use.dropna(subset=["c_target", "d_target"])
        if train.empty:
            raise ValueError("No eligible paired observations")
        x = train[list(terms)].to_numpy(float)
        center = abs(x).mean(axis=0)
        folded = np.column_stack((np.ones(len(x)), abs(x) - center))
        common, c_df = _ridge(folded, train.c_target.to_numpy(float))
        direction, d_df = _ridge(x, train.d_target.to_numpy(float))
        records[name] = dict(
            year=year,
            terms=list(terms),
            penalty=PENALTY,
            n=len(train),
            omitted=len(use) - len(train),
            first=train.date.min(),
            latest=train.date.max(),
            days=int(train.date.nunique()),
            common_center=center.tolist(),
            common_coef=common,
            direction_coef=direction,
            common_df=c_df,
            direction_df=d_df,
            rms=np.sqrt(np.mean(x**2, axis=0)).tolist(),
        )
    return records


def decision(common, direction):
    """Take the better side with positive predicted net. A directional tie passes."""
    common, direction = np.asarray(common, float), np.asarray(direction, float)
    if common.shape != direction.shape or not np.isfinite([common, direction]).all():
        raise ValueError("Expected two finite dollar predictions per decision")
    return np.where(common + abs(direction) > COST + 1e-12, np.sign(direction), 0).astype(int)


def _score(a, records):
    result = a[ID].copy()
    cash = a.cash.eq(1).to_numpy()
    for name, terms in DESIGNS.items():
        record = records[name]
        yr = str(record["year"])
        if (
            record["terms"] != list(terms)
            or record["penalty"] != PENALTY
            or record["latest"] >= yr
            or not a.date.str.startswith(yr + "-").all()
        ):
            raise ValueError("Fit does not cover this year or feature set")
        use = cash if name != "all" else np.ones(len(a), bool)
        x = a.loc[use, list(terms)].to_numpy(float)
        risk = USD * a.pts.to_numpy(float)[use]
        c, d = np.full(len(a), np.nan), np.full(len(a), np.nan)
        c_beta = np.asarray(record["common_coef"])
        folded = abs(x) - record["common_center"]
        c[use] = risk * (c_beta[0] + (folded * c_beta[1:]).sum(axis=1))
        d[use] = risk * (x * record["direction_coef"]).sum(axis=1)
        if name == "breadth":
            # A refitted model with zeros would still alter the ES coefficients.
            fallback = use & a.c_ok.eq(0).to_numpy()
            c[fallback] = result.es_common.to_numpy()[fallback]
            d[fallback] = result.es_direction.to_numpy()[fallback]
        side = np.zeros(len(a), int)
        side[use] = decision(c[use], d[use])
        result[name + "_common"] = c
        result[name + "_direction"] = d
        result[name + "_side"] = side
    return result


def predict(clock, breadth, fit):
    """Apply a saved year's coefficients to any of that year's decision clocks."""
    return _score(inputs(clock, breadth), fit)


def forecasts(clock, breadth, paths):
    a = _labeled(inputs(clock, breadth), paths).sort_values(ID, ignore_index=True)
    if not a.date.str.startswith("2020-").any():
        raise ValueError("Missing 2020 seed")
    reports, results = {}, []
    live = a.loc[a.date.ge("2021-01-01")]
    for year, rows in live.groupby(live.date.str[:4]):
        reports[year] = fit(a.loc[a.date.lt(year)], year=year)
        results.append(_score(rows[CLOCK + ["c_ok", *ETF]], reports[year]))
    return pd.concat(results, ignore_index=True), reports
