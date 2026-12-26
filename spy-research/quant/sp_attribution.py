"""Diagnostic SPY landmark regressions. See docs/sp-attribution.md."""

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

_PENALTY = 0.01
_SEED = 37517
_MONTHS = 36
_BLOCK = 3
_DRAWS = 5000
_FLAGS = ["reclaim", "push", "high_volume", "retest"]
_NUMERIC = ["minute", "side", "volatility", "approach", "penetration", "volume_rank", "return_bps"]
_STAGES = [
    (
        "Controls",
        ["opening", "side", "minute", "minute_squared", "volatility", "approach", "penetration"],
    ),
    ("+ Reclaim", ["reclaim"]),
    ("+ Push", ["push"]),
    ("+ Volume", ["volume_rank", "high_volume"]),
    ("+ Retest", ["retest"]),
    ("+ Volume × retest", ["high_volume_retest"]),
]


def _panel(rows):
    data = pd.DataFrame.from_records(rows)
    missing = set(["date", "level", *_FLAGS, *_NUMERIC]).difference(data)
    if missing:
        raise ValueError(f"Missing attribution fields: {sorted(missing)}")
    dates = pd.to_datetime(data["date"], format="%Y-%m-%d", errors="raise")
    if dates.isna().any():
        raise ValueError("Missing event date")
    data["date"] = dates
    data = data.loc[dates.dt.year.between(2010, 2025)].copy()
    if not data["level"].isin(["prior", "opening"]).all():
        raise ValueError("Expected prior or opening level")
    if not all(pd.api.types.is_bool_dtype(data[key]) for key in _FLAGS):
        raise ValueError("Event flags must be boolean")
    if not np.isfinite(data[_NUMERIC].to_numpy(dtype=float)).all():
        raise ValueError("Expected finite attribution inputs and outcomes")
    minute = data["minute"]
    if not (minute.between(0, 376) & (minute % 1 == 0)).all():
        raise ValueError("Breach minute must allow an exit at t+13 in regular hours")
    if not data["side"].isin([-1, 1]).all():
        raise ValueError("Expected trade side +1 or -1")
    if (
        not data["volume_rank"].between(0, 1).all()
        or (data.loc[~data["push"], "volume_rank"] != 0).any()
    ):
        raise ValueError("Volume rank must be in [0, 1] and zero without a push")
    if data.duplicated(["date", "minute", "level", "side"]).any():
        raise ValueError("Duplicate breach event")
    data["opening"] = data["level"] == "opening"
    data["minute_squared"] = (minute - 195) ** 2
    data["high_volume_retest"] = data["high_volume"] & data["retest"]
    return data.sort_values(["date", "minute", "level", "side"])


def _paired_draws(month, differences):
    """Resample the same calendar blocks for every model, weighting by event count."""
    counts = np.bincount(month, minlength=_MONTHS)
    totals = np.zeros((_MONTHS, differences.shape[1]))
    np.add.at(totals, month, differences)
    rng = np.random.default_rng(_SEED)
    starts = rng.integers(_MONTHS, size=(_DRAWS, _MONTHS // _BLOCK))
    blocks = (starts[:, :, None] + np.arange(_BLOCK)) % _MONTHS
    indices = blocks.reshape(_DRAWS, _MONTHS)
    n = counts[indices].sum(axis=1)
    # Calendar months with no events stay in the draw. A draw with zero
    # events in all 36 months has no defined per-event mean.
    valid = n > 0
    return totals[indices[valid]].sum(axis=1) / n[valid, None]


def analyze(rows: list[dict]) -> dict:
    """Measure predictive information on the same first breaches at every stage."""
    data = _panel(rows)
    dates = data["date"].dt
    year = dates.year.to_numpy()
    train, valid, test = year < 2020, (year >= 2020) & (year < 2023), year >= 2023
    counts = dict(train=int(train.sum()), validation=int(valid.sum()), test=int(test.sum()))
    if not all(counts.values()):
        raise ValueError("Need events in training, validation and test periods")

    columns = [key for _, group in _STAGES for key in group]
    x = data[columns].to_numpy(dtype=float)
    y = data["return_bps"].to_numpy(dtype=float)
    models, losses = [], []
    with threadpool_limits(limits=1):
        # Columnwise scaling on train only. Each nested model sees an expanding
        # prefix of the same matrix. Ridge uses a sum of squared errors.
        x = StandardScaler().fit(x[train]).transform(x)
        width = 0
        for name, group in _STAGES:
            width += len(group)
            model = Ridge(alpha=_PENALTY * counts["train"], solver="cholesky")
            model.fit(x[train, :width], y[train])
            validation_loss = (model.predict(x[valid, :width]) - y[valid]) ** 2
            test_loss = (model.predict(x[test, :width]) - y[test]) ** 2
            models.append(
                dict(
                    name=name,
                    validation_rmse=float(np.sqrt(validation_loss.mean())),
                    test_rmse=float(np.sqrt(test_loss.mean())),
                )
            )
            losses.append(test_loss)

    # Positive means lower squared error than the control on the same row.
    improvements = losses[0][:, None] - np.column_stack(losses)
    months = (year[test] - 2023) * 12 + dates.month.to_numpy()[test] - 1
    draws = _paired_draws(months, improvements)
    for i, result in enumerate(models):
        previous = max(0, i - 1)
        result.update(
            improvement=float(improvements[:, i].mean()),
            interval=np.quantile(draws[:, i], [0.025, 0.975]).tolist(),
            step_improvement=float((improvements[:, i] - improvements[:, previous]).mean()),
            step_interval=np.quantile(draws[:, i] - draws[:, previous], [0.025, 0.975]).tolist(),
        )
    return dict(
        event_counts=counts,
        models=models,
        ridge_penalty=_PENALTY,
        bootstrap=dict(
            seed=_SEED,
            block_months=_BLOCK,
            calendar_months=_MONTHS,
            active_months=int(np.unique(months).size),
            draws=_DRAWS,
            valid_draws=len(draws),
        ),
    )
