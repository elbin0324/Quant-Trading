"""Compare saved net forecasts on every resolved final-period action before portfolio selection."""

import json

import numpy as np
import pandas as pd

from quant.m4_replay import DEST, SPLIT

COLUMNS = ["date", "s", "plan", "reason", "net", "raw", "chart", "learned"]
MODELS = ["base", "chart", "learned"]


def attach_baselines(rows, folder):
    """Read the training mean and shrinkage used at each forecast origin."""
    fits = {}
    rows["base"] = np.nan
    period = rows.date.str[:4] + np.where(rows.date.str[5:7] < "07", "-01-01", "-07-01")
    for q, block in rows.groupby(period):
        fits[q] = {}
        for model in ["chart", "learned"]:
            spec = json.loads((folder / "fits" / f"{q}-{model}.json").read_text())
            if spec["asof"] != q or spec["trained_through"] >= q:
                raise ValueError("Model dates disagree with the evaluation window")
            for plan, part in block.groupby("plan"):
                parameters = spec["plans"][plan]
                mean = parameters["base"]
                multiplier = parameters["calibration"]["multiplier"]
                entry = fits[q].setdefault(plan, {"base": mean})
                if mean != entry["base"]:
                    raise ValueError("Models disagree on the training mean")
                entry[model] = multiplier
                if model == "learned":
                    rows.loc[part.index, "base"] = mean
                    expected = mean + multiplier * (part.raw - mean)
                    np.testing.assert_allclose(part.learned, expected, rtol=0, atol=1e-10)
                elif multiplier == 0:
                    np.testing.assert_allclose(part.chart, mean, rtol=0, atol=1e-10)
    return fits


def errors(part, draws):
    """Pair models within each action, then resample whole months for loss differences."""
    month = pd.to_datetime(part.date).dt
    index = ((month.year - 2025) * 12 + month.month - 1).to_numpy()
    counts = np.bincount(index, minlength=24)
    sample_size = counts[draws].sum(axis=1)

    def difference(values):
        totals = np.bincount(index, weights=values, minlength=24)
        samples = totals[draws].sum(axis=1) / sample_size
        return dict(mean=values.mean(), ci95=np.quantile(samples, [0.025, 0.975]).tolist())

    error = part[MODELS].to_numpy() - part.net.to_numpy()[:, None]
    result = dict(
        actions=len(part), observed_mean=part.net.mean(), forecasts=part[MODELS].mean().to_dict()
    )
    for name, losses in [("mse", error**2), ("mae", abs(error))]:
        result[name] = dict(
            averages=dict(zip(MODELS, losses.mean(axis=0))),
            full_minus_chart=difference(losses[:, 2] - losses[:, 1]),
            full_minus_base=difference(losses[:, 2] - losses[:, 0]),
            chart_minus_base=difference(losses[:, 1] - losses[:, 0]),
        )
    return result


def study(folder=DEST):
    actions = pd.read_csv(
        folder / "actions-2026.csv.gz", usecols=COLUMNS, float_precision="round_trip"
    )
    rows = actions.loc[actions.date.between(SPLIT, "2026-12-11")].copy()
    if rows.duplicated(["date", "s", "plan"]).any():
        raise ValueError("Duplicated actions")
    fits = attach_baselines(rows, folder)
    resolved = rows.loc[rows.reason != "unresolved"]
    if not np.isfinite(resolved[["net", *MODELS]].to_numpy()).all():
        raise ValueError("Nonfinite payoff or forecast")
    if (resolved.loc[resolved.reason == "cancel", "net"] != 0).any():
        raise ValueError("Cancellations should have zero net")
    if resolved.date.str[:7].nunique() != 24:
        raise ValueError("Expected all 24 test months")
    draws = np.random.default_rng(412).integers(24, size=(5000, 24))
    return dict(
        candidates=len(rows),
        decisions=len(rows.drop_duplicates(["date", "s"])),
        outcomes=rows.reason.value_counts().to_dict(),
        overall=errors(resolved, draws),
        plans={plan: errors(part, draws) for plan, part in resolved.groupby("plan")},
        fits=fits,
    )


if __name__ == "__main__":
    print(json.dumps(study(), indent=2, allow_nan=False))
