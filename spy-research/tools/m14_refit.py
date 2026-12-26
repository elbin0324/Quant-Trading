"""Reconstruct V14 from private observations using augmented least squares."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m14_features import CLOCK, EVENTS, FEATURES
from tools.m14_features import load

OUT = Path("artifacts/model14")
ID = ["date", "trigger", "s", "d", "stage"]
NET = ["n_long_net", "n_short_net"]
DATA = [*ID, "pts", *NET, *FEATURES, *EVENTS]
SCORES = ["signed_r", "market_r", "clock_r", "v14_side"]


def _align(raw, name, *, scored):
    """Verify private/public predictors and net labels before comparing scores."""
    fields = DATA + (SCORES if scored else [])
    published = pd.read_csv(
        OUT / f"{name}.csv.gz", usecols=fields, float_precision="round_trip"
    ).sort_values(ID, ignore_index=True)
    observations = raw.sort_values(ID, ignore_index=True)
    if observations.duplicated(ID).any():
        raise ValueError(f"Duplicate {name} observation")
    pd.testing.assert_frame_equal(
        observations[DATA], published[DATA], check_dtype=False, check_exact=True
    )
    return pd.concat([observations, published[SCORES]], axis=1) if scored else observations


def _verify(pool, live, audit, year):
    prior = pool[pool.date < f"{year}-01-01"].dropna(subset=NET).assign(const=1.0)
    test = live[live.date.str.startswith(year)].assign(const=1.0)
    bins = prior.groupby(["date", prior.trigger // 1800])
    root_weight = 0.5 / np.sqrt(bins.trigger.transform("size").to_numpy())
    y = root_weight * ((prior.n_long_net - prior.n_short_net) / (10 * prior.pts)).to_numpy()
    if (
        (prior.date < "2020-01-01").any()
        or len(prior) != audit["n"]
        or len(test) != audit["scored"]
        or bins.ngroups != audit["slots"]
        or audit["penalty"] != 1600
        or audit["cutoff"] != f"{year}-01-01"
    ):
        raise ValueError(f"Unexpected fit metadata for {year}")
    np.testing.assert_allclose(root_weight @ root_weight, audit["weight"], rtol=1e-12)
    report = dict(training=len(prior), scored=len(test))
    for name, key, inputs in (
        ("signed_r", "", FEATURES + EVENTS),
        ("market_r", "market_", FEATURES),
        ("clock_r", "clock_", CLOCK),
    ):
        terms = ["const", *inputs]
        if terms != audit[key + "features"]:
            raise ValueError(f"Wrong feature order in {year} {name}")
        x = root_weight[:, None] * prior[terms].to_numpy(float)
        # Appending 40 I makes the squared residual penalty 1,600 times the
        # coefficient norm squared. No training cross-products enter this solve.
        a = np.vstack((x, 40 * np.eye(len(terms))))
        b = np.r_[y, np.zeros(len(terms))]
        coef, _, rank, singular = np.linalg.lstsq(a, b, rcond=None)
        if rank != len(terms):
            raise ArithmeticError("Unexpected rank after ridge augmentation")
        df = float(np.sum(1 - (40 / singular) ** 2))
        prediction = test[terms].to_numpy(float) @ coef
        np.testing.assert_allclose(df, audit[key + "effective_df"], atol=1e-10, rtol=0)
        np.testing.assert_allclose(coef, audit[key + "coef"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(prediction, test[name], atol=1e-12, rtol=0)
        report[name] = dict(
            max_error=float(np.max(np.abs(test[name] - prediction))),
            effective_df=df,
        )
        if name == "signed_r":
            net = abs(prediction) * test.pts.to_numpy() * 5 - 3.72
            side = np.where(net > 1e-12, np.sign(prediction), 0)
            np.testing.assert_array_equal(side, test.v14_side)
            report["main_approvals"] = int(np.count_nonzero(side[test.main]))
            report["seconds_approvals"] = int(np.count_nonzero(side[~test.main]))
    return report


def refit():
    fits = json.loads((OUT / "fits.json").read_text())
    main = load("main")[DATA]
    grid = load("grid").reindex(columns=DATA)
    seed = pd.concat([grid, main[main.date < "2021"]], ignore_index=True)
    _align(seed, "seed", scored=False)
    pool = pd.concat([grid, main], ignore_index=True)
    events = _align(main[main.date >= "2021"], "offers", scored=True).assign(main=True)
    seconds = _align(load("seconds")[DATA], "seconds", scored=True).assign(main=False)
    live = pd.concat([events, seconds], ignore_index=True)
    years = [str(i) for i in range(2021, 2027)]
    if sorted(fits) != years or sorted(live.date.str[:4].unique()) != years:
        raise ValueError("Missing or unexpected forecast year")
    return {year: _verify(pool, live, fits[year], year) for year in years}


if __name__ == "__main__":
    print(json.dumps(refit(), indent=2, allow_nan=False))
