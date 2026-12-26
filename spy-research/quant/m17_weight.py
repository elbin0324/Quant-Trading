"""One predeclared sensitivity for the V17 cash models, with dollar squared loss."""

import numpy as np
import pandas as pd

from . import m17_learn as base

MODELS = ("es", "breadth")
FIELDS = [name + "_" + key for name in MODELS for key in ("common", "direction", "side")]


def fit(history, original, year):
    """Keep the original features, means, training folds, and coefficient penalties."""
    if history.date.ge(str(year)).any() or history.date.lt("2020").any():
        raise ValueError("Training requires completed earlier years")
    cash = history.loc[history.cash.eq(1)]
    train = cash.dropna(subset=["c_target", "d_target"])
    if train.empty:
        raise ValueError("No paired training prices")
    pts = train.pts.to_numpy(float)
    mean_pts2 = float(np.mean(pts**2))
    w = pts**2 / mean_pts2
    root = np.sqrt(w)
    years = train.date.str[:4].to_numpy()
    diagnostics = dict(
        mean_pts2=mean_pts2,
        effective_n=float(w.sum() ** 2 / (w @ w)),
        cap_n=int((pts == 20).sum()),
        cap_share=float((pts == 20).mean()),
        cap_weight_share=float(w[pts == 20].sum() / w.sum()),
        year_weight_share={y: float(w[years == y].sum() / w.sum()) for y in sorted(set(years))},
    )
    records = {}
    for name in MODELS:
        reference = original[name]
        terms = list(base.DESIGNS[name])
        x = train[terms].to_numpy(float)
        center = np.asarray(reference["common_center"])
        if (
            reference["year"] != int(year)
            or reference["penalty"] != base.PENALTY
            or reference["terms"] != terms
            or reference["n"] != len(train)
            or reference["omitted"] != len(cash) - len(train)
            or reference["first"] != train.date.min()
            or reference["latest"] != train.date.max()
            or reference["days"] != train.date.nunique()
            or not np.allclose(abs(x).mean(axis=0), center, rtol=0, atol=1e-12)
        ):
            raise ValueError("Original training population or design changed")
        folded = np.column_stack((np.ones(len(x)), abs(x) - center))
        c, c_df = base._ridge(folded * root[:, None], train.c_target.to_numpy() * root)
        d, d_df = base._ridge(x * root[:, None], train.d_target.to_numpy() * root)
        records[name] = dict(
            reference,
            common_coef=c,
            direction_coef=d,
            common_df=c_df,
            direction_df=d_df,
            **diagnostics,
        )
    return records


def forecasts(clock, breadth, paths, original):
    labeled = base._labeled(base.inputs(clock, breadth), paths).sort_values(
        base.ID, ignore_index=True
    )
    if not labeled.date.str.startswith("2020-").any():
        raise ValueError("Missing seed")
    live = labeled.loc[labeled.cash.eq(1) & labeled.date.ge("2021")]
    results, records = [], {}
    for year, rows in live.groupby(live.date.str[:4]):
        records[year] = fit(labeled.loc[labeled.date.lt(year)], original[year], year)
        # Reuse the original sign, fallback, and dollar gate implementation.
        models = {**original[year], **records[year]}
        scores = base._score(rows[base.CLOCK + ["c_ok", *base.ETF]], models)
        results.append(scores[base.ID + FIELDS])
    return pd.concat(results, ignore_index=True), records


def compare(old, new, months, model, prefix):
    """On paired complete fills, average of two side errors equals C error plus D error."""
    if not old[base.ID].equals(new[base.ID]):
        raise ValueError("Cash clocks are not paired")
    long, short = (old[f"{prefix}_{side}_gross"].to_numpy() for side in ("long", "short"))
    paired = np.isfinite(long) & np.isfinite(short)
    canceled = old[prefix + "_long_reason"].eq("cancel").to_numpy()
    common, direction = (long + short) / 2, (long - short) / 2
    c0, c1 = ((panel[model + "_common"].to_numpy() - common) ** 2 for panel in (old, new))
    d0, d1 = ((panel[model + "_direction"].to_numpy() - direction) ** 2 for panel in (old, new))
    errors = months.means(
        paired & ~canceled,
        original=c0 + d0,
        weighted=c1 + d1,
        delta=c1 + d1 - (c0 + d0),
        delta_common=c1 - c0,
        delta_direction=d1 - d0,
    )
    x, y = (panel[model + "_side"].to_numpy() for panel in (old, new))
    cap = old.pts.eq(20).to_numpy()
    approvals = dict(
        original=int((x != 0).sum()),
        weighted=int((y != 0).sum()),
        original_cap=int(((x != 0) & cap).sum()),
        weighted_cap=int(((y != 0) & cap).sum()),
        added=int(((x == 0) & (y != 0)).sum()),
        removed=int(((x != 0) & (y == 0)).sum()),
        reversed=int((x * y == -1).sum()),
        weighted_by_year={k: int(v) for k, v in new.date[y != 0].str[:4].value_counts().items()},
    )
    return dict(
        clocks=len(old),
        canceled=int(canceled.sum()),
        incomplete=int((~paired).sum()),
        approvals=approvals,
        errors=errors,
    )
