"""Post-freeze comparison of directional forecasts on identical Model 5 opportunities."""

import json

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD
from quant.m5_exits import TICK
from quant.m5_panel import FILLED, KEYS, OUT

DRAWS, SEED = 5_000, 512
START, STOP = "2025-01-01", "2026-12-11"
MODELS = ("zero", "stack", "rev_stack")
PAIRS = (("stack", "zero"), ("rev_stack", "zero"), ("rev_stack", "stack"))


def _interval(v):
    """Element zero is the full sample. Ratios can be undefined in some resamples."""
    valid = v[1:][np.isfinite(v[1:])]
    return dict(
        value=float(v[0]) if np.isfinite(v[0]) else None,
        ci95=np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None,
        valid_draws=len(valid),
    )


def _ratio(a, b):
    return np.divide(a, b, out=np.full_like(a, np.nan, dtype=float), where=b > 0)


def _scores(x, d, common, month, draws):
    """One vector of monthly sufficient statistics per forecast, including ties."""
    sign = np.sign(x)
    signed = sign * d
    values = (
        np.ones(len(x)),
        (x - d) ** 2,
        0.5 + 0.5 * sign * np.sign(d),
        signed,
        common + signed,
        x * d,
        x**2,
    )
    monthly = np.column_stack(
        [np.bincount(month, weights=v, minlength=draws.shape[1]) for v in values]
    )
    sample = monthly[draws].sum(axis=1)
    n, loss, hit, direction, gross, cross, square = np.vstack([monthly.sum(axis=0), sample]).T
    return dict(
        mse_usd2=_ratio(loss, n),
        accuracy=_ratio(hit, n),
        signed_d_usd=_ratio(direction, n),
        gross_usd=_ratio(gross, n),
        slope=_ratio(cross, square),
    )


def _part(rows, draws):
    long, short = rows.long_gross.to_numpy(float), rows.short_gross.to_numpy(float)
    d, common = (long - short) / 2, (long + short) / 2
    forecasts = {k: rows[k].to_numpy(float) for k in MODELS[1:]}
    forecasts["zero"] = np.zeros(len(rows))
    scores = {k: _scores(forecasts[k], d, common, rows.month.to_numpy(int), draws) for k in MODELS}
    return dict(
        pairs=len(rows),
        decisions=len(rows.drop_duplicates(["date", "s"])),
        equal_payoffs=int(np.count_nonzero(d == 0)),
        zero_forecasts={k: int(np.count_nonzero(x == 0)) for k, x in forecasts.items()},
        scores={k: {name: _interval(v) for name, v in scores[k].items()} for k in MODELS},
        paired={
            f"{a}_minus_{b}": {
                name: _interval(v - scores[b][name])
                for name, v in scores[a].items()
                if name != "slope"
            }
            for a, b in PAIRS
        },
    )


def compare(rows):
    """Unweighted comparisons before entry gates, ranking or portfolio constraints."""
    if (
        rows.empty
        or rows.duplicated(KEYS).any()
        or not rows.family.isin(("break", "reject", "retest")).all()
        or not rows.minutes.isin((10, 30)).all()
        or not np.isfinite(rows[list(MODELS[1:])].to_numpy(float)).all()
    ):
        raise ValueError("Invalid or duplicate Model 5 forecast")
    valid = rows.long_reason.isin(FILLED) & rows.short_reason.isin(FILLED)
    frame = rows.loc[valid].copy()
    if frame.empty or not np.isfinite(frame[["long_gross", "short_gross"]].to_numpy(float)).all():
        raise ValueError("Missing paired gross payoffs")
    months = sorted(rows.date.str[:7].unique())
    frame["month"] = pd.Categorical(frame.date.str[:7], categories=months).codes
    draws = np.random.default_rng(SEED).integers(len(months), size=(DRAWS, len(months)))
    return dict(
        candidates=len(rows),
        excluded=int((~valid).sum()),
        months=months,
        draws=DRAWS,
        seed=SEED,
        overall=_part(frame, draws),
        family={k: _part(v, draws) for k, v in frame.groupby("family")},
        minutes={str(k): _part(v, draws) for k, v in frame.groupby("minutes")},
        by_family_minutes={
            f"{k}_{m}": _part(v, draws) for (k, m), v in frame.groupby(["family", "minutes"])
        },
    )


def _entry_room(frame, name, common):
    """Compare the best gross forecast with cost before any knowledge of fills."""
    if not np.isfinite(frame[common]).all() or (frame[common] > 0).any():
        raise ValueError("Expected finite nonpositive common forecast")
    gross = frame[name].abs() + frame[common]
    by_decision = gross.groupby([frame.date, frame.s]).max()

    def summarize(v):
        near = (v - COST).abs() <= TICK * USD
        return dict(
            n=len(v),
            max_gross=float(v.max()),
            above_cost=int((v > COST).sum()),
            within_tick=int(near.sum()),
            fraction_within_tick=float(near.mean()),
        )

    return dict(horizons=summarize(gross), decisions=summarize(by_decision))


def study(folder=OUT):
    import duckdb

    columns = [
        *KEYS,
        "family",
        "long_gross",
        "short_gross",
        "long_reason",
        "short_reason",
        "common",
        "rev_common",
        *MODELS[1:],
    ]
    with duckdb.connect(config={"threads": 1}) as db:
        data = db.read_parquet(str(folder / "predictions-2026.parquet"))
        rows = data.project(",".join(columns)).df()
    test = rows.loc[rows.date.between(START, STOP)]
    if test.date.str[:7].nunique() != 24:
        raise ValueError("Expected all 24 final-period months")
    result = compare(test)
    result["room"] = dict(
        stack=_entry_room(test, "stack", "common"),
        rev_stack=_entry_room(test, "rev_stack", "rev_common"),
    )
    # Keep account activity separate. These are the stored normal-case trades.
    ledger = pd.read_csv(folder / "final.csv")
    if not ledger.date.between(START, STOP).all():
        raise ValueError("Unexpected final ledger date")
    result["accounts"] = {}
    for policy in ("stack", "revision"):
        trades = ledger.loc[(ledger.policy == policy) & ledger.reason.isin(FILLED)]
        result["accounts"][policy] = dict(
            closed=len(trades),
            gross=round(float(trades.gross.sum()), 2),
            costs=round(float(trades.cost.sum()), 2),
            net=round(float(trades.net.sum()), 2),
        )
    return result


if __name__ == "__main__":
    print(json.dumps(study(), allow_nan=False, indent=2))
