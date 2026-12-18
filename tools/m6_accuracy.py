"""Compare saved Model 6 forecasts on all contacts before portfolio limits."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m6_learn import PLANS

METHODS = ("mean", "ridge", "trees", "ev")
COLUMNS = ["date", "s", *(f"{k}_{p}" for k in (*METHODS, "y") for p in PLANS)]
DRAWS, SEED = 5_000, 6606


def _paired(values, month, draws):
    """Resample the same months for every comparison, preserving contact counts."""
    valid = np.isfinite(values)
    size = draws.shape[1]
    n = np.bincount(month[valid], minlength=size)
    total = np.bincount(month[valid], weights=values[valid], minlength=size)
    sampled_n = n[draws].sum(axis=1)
    use = sampled_n > 0
    samples = total[draws[use]].sum(axis=1) / sampled_n[use]
    return dict(
        estimate=float(values[valid].mean()) if valid.any() else None,
        ci95=np.quantile(samples, [0.025, 0.975]).tolist() if len(samples) and size > 1 else None,
        valid_draws=len(samples),
    )


def _plan(scores, y, month, draws):
    valid = np.isfinite(y)
    if not valid.any():
        raise ValueError("Plan with no resolved outcomes")
    losses = {k: (v - y) ** 2 for k, v in scores.items()}
    # Slope for the forecast adjustment to the prior plan mean, through the origin.
    delta = (scores["ev"] - scores["mean"])[valid]
    target = (y - scores["mean"])[valid]
    square = delta @ delta
    return dict(
        resolved=int(valid.sum()),
        unresolved=int((~valid).sum()),
        zero_net=int((y == 0).sum()),
        positive_forecasts=int((scores["ev"] > 0).sum()),
        avg_ev_usd=float(scores["ev"][valid].mean()),
        avg_net_usd=float(y[valid].mean()),
        adjustment_slope=float((delta @ target) / square) if square > 0 else None,
        mse_usd2={k: float(v[valid].mean()) for k, v in losses.items()},
        mse_gain_vs_mean_usd2={
            k: _paired(losses["mean"] - losses[k], month, draws) for k in METHODS[1:]
        },
    )


def _choice(scores, y, month, draws, allow_cash):
    """Rank first. A missing selected payoff cannot justify choosing a different plan."""
    picked, attempts = {}, {}
    for k in ("mean", "ev"):
        x = scores[k]
        best = x.argmax(axis=1)
        active = x.max(axis=1) > 0 if allow_cash else np.ones(len(x), dtype=bool)
        attempts[k] = int(active.sum())
        picked[k] = np.where(active, y[np.arange(len(x)), best], 0.0)
    diff = picked["ev"] - picked["mean"]
    valid = np.isfinite(diff)
    return dict(
        selected=attempts,
        paired=int(valid.sum()),
        avg_net_usd={k: float(v[valid].mean()) if valid.any() else None for k, v in picked.items()},
        ev_minus_mean_usd=_paired(diff, month, draws),
    )


def compare(rows):
    """Use identical opportunities for each forecast of a given plan."""
    if rows.empty or rows.duplicated(["date", "s"]).any() or not rows.columns.is_unique:
        raise ValueError("Expected unique contacts")
    dates = pd.to_datetime(rows.date, format="%Y-%m-%d")
    s = rows.s.to_numpy(float)
    if dates.isna().any() or not ((s >= 0) & (s < 82800) & (s % 1 == 0)).all():
        raise ValueError("Invalid session or contact second")
    months, month = np.unique(dates.dt.strftime("%Y-%m"), return_inverse=True)
    draws = np.random.default_rng(SEED).integers(len(months), size=(DRAWS, len(months)))
    scores = {k: rows[[f"{k}_{p}" for p in PLANS]].to_numpy(float) for k in (*METHODS, "y")}
    y = scores.pop("y")
    if np.isinf(y).any() or any(not np.isfinite(a).all() for a in scores.values()):
        raise ValueError("Expected finite forecasts and finite or unresolved net outcomes")
    return dict(
        contacts=len(rows),
        months=len(months),
        draws=DRAWS,
        seed=SEED,
        plans={
            p: _plan({k: v[:, j] for k, v in scores.items()}, y[:, j], month, draws)
            for j, p in enumerate(PLANS)
        },
        forced=_choice(scores, y, month, draws, False),
        with_cash=_choice(scores, y, month, draws, True),
    )


def study(folder=Path("artifacts/m6panels"), *, final=False):
    """Read only explicitly requested years, never a wildcard over the archive."""
    import duckdb

    periods = (
        {"final": (2025, 2026)}
        if final
        else {"development": (2021, 2022, 2023), "validation": (2024,)}
    )
    results = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for period, years in periods.items():
            blocks = []
            for year in years:
                path = folder / f"{year}-pred.parquet"
                rows = db.read_parquet(str(path)).project(",".join(COLUMNS)).df()
                if (
                    not rows.date.str.startswith(f"{year}-").all()
                    or rows.date.str[:7].nunique() != 12
                    or (rows.date > "2026-12-11").any()
                ):
                    raise ValueError(f"Incomplete or invalid prediction year {year}")
                blocks.append(rows)
            results[period] = compare(pd.concat(blocks, ignore_index=True))
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--final", action="store_true", help="Use the 2025–26 comparison only")
    cli.add_argument("--folder", type=Path, default=Path("artifacts/m6panels"))
    args = cli.parse_args()
    print(json.dumps(study(args.folder, final=args.final), indent=2, allow_nan=False))
