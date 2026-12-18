"""Check whether the Model 5 pilot's calibration depends on later signal arrivals."""

import argparse
import json
from pathlib import Path

import numpy as np

from quant.m2_sim import USD
from quant.m5_panel import FILLED, KEYS, OUT

MODELS = ("structure", "market", "trees", "stack")


def slope(x, y, weights, day):
    """Through-origin WLS slope and session-clustered SE without a size correction."""
    den = np.sum(weights * x**2)
    if den <= 0:
        return {"slope": None, "session_se": None}
    beta = np.sum(weights * x * y) / den
    scores = np.bincount(day, weights=weights * x * (y - beta * x))
    return {"slope": float(beta), "session_se": float(np.linalg.norm(scores) / den)}


def diagnose(rows):
    if rows.empty or not rows.date.between("2021-01-01", "2023-12-31").all():
        raise ValueError("Expected only 2021–23 development forecasts")
    if rows.duplicated(KEYS).any():
        raise ValueError("Duplicate event and horizon")
    # Counts known at the instant refer to eligible proposals, before fill checks.
    copies = rows.groupby(["date", "s"]).s.transform("size")
    slots = rows.groupby([rows.date, rows.s // 1800]).s
    rank = slots.rank(method="dense")
    later = slots.transform("nunique") - rank
    valid = rows.long_reason.isin(FILLED) & rows.short_reason.isin(FILLED)
    frame = rows.loc[valid]
    if not len(frame):
        raise ValueError("No paired resolved fills")
    dates = frame.date.to_numpy("datetime64[D]").astype(int)
    _, day = np.unique(dates, return_inverse=True)
    _, slot, counts = np.unique(
        48 * dates + frame.s.to_numpy(int) // 1800, return_inverse=True, return_counts=True
    )
    decay = np.exp2((dates - dates.max()) / 730)
    instant = decay / copies.loc[valid].to_numpy()
    weights = {
        "pilot": decay / counts[slot],
        "unweighted": np.ones(len(frame)),
        "instant": instant,
        "causal_count": instant / rank.loc[valid].to_numpy(),
        "future_only_count": instant / (1 + later.loc[valid].to_numpy()),
    }
    risk = USD * frame.pts.to_numpy(float)
    contrast = (frame.long_gross.to_numpy(float) - frame.short_gross.to_numpy(float)) / 2
    result = {}
    for name in MODELS:
        x = frame[name].to_numpy(float)
        if not np.isfinite([risk, contrast, x]).all() or (risk <= 0).any():
            raise ValueError("Invalid development forecast or payoff")
        result[name] = {k: slope(x / risk, contrast / risk, w, day) for k, w in weights.items()}
        result[name]["unweighted_usd"] = slope(x, contrast, weights["unweighted"], day)
    return dict(
        pairs=len(frame),
        timestamps=len(frame.drop_duplicates(["date", "s"])),
        half_hours=len(counts),
        models=result,
    )


def main():
    import duckdb

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=OUT / "predictions-2023.parquet")
    args = parser.parse_args()
    with duckdb.connect(config={"threads": 1}) as db:
        rows = db.read_parquet(str(args.path)).df()
    print(json.dumps(diagnose(rows), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
