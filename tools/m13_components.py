"""Check the three Model 13 forecasts and their signed product on ordinary outcomes."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD
from tools.m13_challenge import DRAWS, ID, SEED, Months

PREDICTORS = ["p_follow", "mag_r", "common_r"]
OUTCOMES = ["n_long_net", "n_short_net"]
FIELDS = [*ID, "pts", "v13_side", *PREDICTORS, *OUTCOMES]


def _period(panel, days):
    months = Months(days, panel.date)
    p, mag, common = panel[PREDICTORS].to_numpy(float).T
    long, short = panel[OUTCOMES].to_numpy(float).T
    risk = USD * panel.pts.to_numpy(float)
    diff = panel.d.to_numpy() * (long - short) / (2 * risk)
    scale = np.abs(diff)
    shared = ((long + short) / 2 + COST) / risk
    known = np.isfinite(diff)
    # Evaluate probabilities on the same weighted population as the classifier.
    true_probability = np.where(diff > 0, p, 1 - p)
    log_loss = -np.log(np.maximum(true_probability, 1e-15))

    def sample(mask):
        paired = known & mask
        direction = months.means(
            paired & (scale > 0),
            weights=scale,
            model=scale * log_loss,
            constant=scale * np.log(2),
            difference=scale * (log_loss - np.log(2)),
        )

        def mse(actual, predicted, constant=0):
            base = (actual - constant) ** 2
            model = (actual - predicted) ** 2
            return months.means(paired, model=model, constant=base, difference=model - base)

        return dict(
            n=int(mask.sum()),
            unresolved=int((mask & ~known).sum()),
            direction_log_loss=direction,
            magnitude_mse=mse(scale, mag, panel.training_magnitude.to_numpy()),
            common_mse=mse(shared, common),
            signed_mse=mse(diff, (2 * p - 1) * mag),
        )

    return dict(
        all=sample(np.ones(len(panel), bool)),
        active=sample(panel.v13_side.ne(0).to_numpy()),
    )


def components(offers, fits, days):
    """Paired losses on the same opportunities. Never rerank or change a decision."""
    days = list(days)
    if (
        not days
        or sorted(set(days)) != days
        or not set(offers.date).issubset(days)
        or offers.duplicated(ID).any()
        or not np.isfinite(offers[[*PREDICTORS, "pts"]].to_numpy(float)).all()
        or not offers.p_follow.between(0, 1).all()
        or (offers.mag_r < 0).any()
        or (offers.pts <= 0).any()
        or not offers.d.isin([-1, 1]).all()
        or not offers.v13_side.isin([-1, 0, 1]).all()
        or np.isinf(offers[OUTCOMES].to_numpy(float)).any()
    ):
        raise ValueError("Invalid opportunity or calendar")
    years = sorted({day[:4] for day in days})
    reference = {}
    for year in years:
        fit = fits[year]
        if (
            fit["cutoff"] != f"{int(year) - 1}-10-01"
            or fit["latest"] >= fit["cutoff"]
            or fit["n"] <= 0
            or not np.isfinite(fit["contrast_mass_r"])
            or fit["contrast_mass_r"] < 0
        ):
            raise ValueError("Invalid historical magnitude baseline")
        reference[year] = fit["contrast_mass_r"] / fit["n"]
    panel = offers[FIELDS].assign(training_magnitude=offers.date.str[:4].map(reference))
    periods = dict(all=days, recent=[d for d in days if d[:4] in ("2025", "2026")])
    periods.update({y: [d for d in days if d.startswith(y)] for y in years})
    return dict(
        draws=DRAWS,
        seed=SEED,
        training_magnitude=reference,
        periods={
            label: _period(panel.loc[panel.date.isin(dates)], dates)
            for label, dates in periods.items()
            if dates
        },
    )


def published(root):
    offers = pd.read_csv(root / "offers.csv.gz", usecols=FIELDS, float_precision="round_trip")
    fits = json.loads((root / "fits.json").read_text())
    days = json.loads((root / "summary.json").read_text())["days"]
    return components(offers, fits, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model13"))
    root = parser.parse_args().root
    data = json.dumps(published(root), allow_nan=False, separators=(",", ":"))
    (root / "components.json").write_text(data + "\n", encoding="utf-8")
