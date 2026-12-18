"""Half-yearly directional forecasts with strictly prior out-of-fold stacking."""

import argparse
import json
from time import monotonic

import numpy as np
import pandas as pd
from scipy.optimize import nnls

from . import m5_market, m5_revision, m5_structure
from .m4_learner import _boost, _tree_scores
from .m5_panel import FILLED, META, OUT, dump, read_table, write_table

LEARNERS = ("structure", "market", "trees")
GRID = ["date", "s", "minutes", "pts", *m5_market.FEATURES]
OUTCOMES = ["long", "short"]
FIRST = "2020-07-01"


def periods(through):
    return [
        f"{year}-{month}-01"
        for year in range(2020, through + 1)
        for month in ("01", "07")
        if year > 2020 or month == "07"
    ]


def before(frame, day):
    return frame.iloc[: frame.date.searchsorted(day)]


def between(frame, day, until):
    return frame.iloc[frame.date.searchsorted(day) : frame.date.searchsorted(until)]


def predictors(frame):
    # Avoid any future path or fill field in all three learners.
    return frame[META + [k for k in frame if k.startswith(("x_", "g_"))]]


def paired(frame):
    return frame.long_reason.isin(FILLED) & frame.short_reason.isin(FILLED)


def target(frame):
    return frame[["long_gross", "short_gross"]].set_axis(OUTCOMES, axis=1)


def contrast(y):
    return (y.long.to_numpy(float) - y.short.to_numpy(float)) / 2


def weight(x):
    # One vote per occupied half-hour before the exponential discount.
    days = x.date.to_numpy("datetime64[D]").astype(int)
    slots = 48 * days + x.s.to_numpy(int) // 1800
    _, ix, n = np.unique(slots, return_inverse=True, return_counts=True)
    return np.exp2((days - days.max()) / 730) / n[ix]


def tree_fit(x, y, revised=False):
    # A reflection of the index negates the target and detector side together.
    # Learn agreement with the reaction, then rotate back to dollars.
    z = x.side.to_numpy() * contrast(y) / (5 * x.pts.to_numpy())
    cols = ["minutes", "pts"] + sorted(
        k for k in x if k.startswith("x_") and k not in ("x_side", "x_direction")
    )
    features = x[cols].to_numpy(float)
    if not np.isfinite(features).all() or not np.isfinite(z).all():
        raise ValueError("Nonfinite tree fit")
    return dict(
        features=cols,
        boost=_boost(
            features, np.clip(z, -3.0, 3.0), m5_revision.weights(x, 730) if revised else weight(x)
        ),
        n_train=len(x),
        trained_through=str(x.date.max()),
    )


def raw(model, x):
    st = m5_structure.predict(model["structure"], x)
    market = m5_market.predict(model["market"], x[GRID])
    spec = model["trees"]
    tree = _tree_scores(spec["boost"], x[spec["features"]].to_numpy(float))
    a = pd.DataFrame(
        dict(
            structure=st[:, 0],
            market=market[:, 0],
            trees=tree * 5 * x.pts.to_numpy() * x.side.to_numpy(),
            common=st[:, 1],
        ),
        index=x.index,
    )
    if not np.isfinite(a.to_numpy()).all() or (a.common > 0).any():
        raise ArithmeticError("Invalid model scores")
    return a


def calibrate(block, revised=False):
    """Use earlier held-out predictions. No in-sample training estimates are admissible."""
    if block.empty:
        return None
    fit = block.loc[block.resolved]
    scale = 5 * fit.pts.to_numpy(float)
    x = fit[list(LEARNERS)].to_numpy() / scale[:, None]
    y = fit.contrast.to_numpy() / scale
    w = m5_revision.weights(fit, 730) if revised else weight(fit)
    # Four units of information at unit exposure, no intercept, no sign reversal.
    z = x * np.sqrt(w[:, None])
    target = y * np.sqrt(w)
    beta, _ = nnls(np.vstack([z, 2 * np.eye(3)]), np.r_[target, np.zeros(3)])
    single = np.clip((z.T @ target) / ((z**2).sum(axis=0) + 4), 0, 1)
    if beta.sum() > 1:
        beta = beta / beta.sum()
    confidence = block[list(LEARNERS)].mean(axis=1).abs()
    per_signal = confidence.groupby([block.date, block.s]).max()
    k = min(len(per_signal), block.date.nunique() * 2)
    cutoff = float(per_signal.nlargest(k).iloc[-1])
    return dict(
        beta=beta.tolist(),
        single=single.tolist(),
        cutoff=cutoff,
        prior=len(fit),
        through=str(block.date.max()),
    )


def combine(model, values):
    params = model["calibration"]
    if not params or params["through"] >= model["asof"]:
        raise ValueError("Missing or nonhistorical calibration")
    z = values[list(LEARNERS)].to_numpy()
    out = values.copy()
    out["stack"] = z @ params["beta"]
    for j, key in enumerate(LEARNERS):
        out["scaled_" + key] = z[:, j] * params["single"][j]
    out["average"] = z.mean(axis=1)
    out["cutoff"] = params["cutoff"]
    return out


def fit_window(q, history, grid, past, revised=False):
    if not all(len(z) > 0 and z.date.max() < q for z in (history, grid)) or (
        len(past) and past.date.max() >= q
    ):
        raise ValueError("Future data at fit boundary")
    subset = history.loc[paired(history)]
    x = predictors(subset)
    y = target(subset)
    return dict(
        asof=q,
        structure=m5_structure.fit(x, y, weights=m5_revision.weights(x, 365) if revised else None),
        market=m5_market.fit(
            grid[GRID],
            grid[OUTCOMES],
            weights=m5_revision.weights(grid, 365, grid=True) if revised else None,
        ),
        trees=tree_fit(x, y, revised),
        calibration=calibrate(past, revised),
    )


def branch(through, folder, revised):
    start = monotonic()
    events = read_table("events", through)
    grid = read_table("grid", through)
    print("Training rows", events.shape, grid.shape, flush=True)
    backing = []
    panels = []
    dates = periods(through) + [f"{through + 1}-01-01"]
    for q, until in zip(dates, dates[1:]):
        current = between(events, q, until)
        path = folder / ("revised" if revised else "fits") / (q + ".json")
        past = pd.concat(backing, ignore_index=True) if backing else pd.DataFrame()
        historical = before(events, q)
        earlier = before(grid, q)
        if through == 2026 and q < "2025":
            model = json.loads(path.read_bytes())
        else:
            model = fit_window(q, historical, earlier, past, revised)
        if path.exists():
            if json.loads(path.read_bytes()) != model:
                raise ValueError("Historical parameter drift on " + q)
        else:
            dump(path, model)
        # Re-read serialized parameters before making any forecasts.
        model = json.loads(path.read_bytes())
        x = predictors(current)
        a = raw(model, x)
        if q != FIRST:
            scores = combine(model, a)
            keep = current[[k for k in current if not k.startswith(("x_", "g_"))]]
            if revised:
                panels.append(scores[[*LEARNERS, "stack", "common"]].add_prefix("rev_"))
            else:
                panels.append(pd.concat([keep, scores], axis=1))
        # Store the just-completed fold for use only after its end.
        block = pd.concat([current[["date", "s", "minutes", "pts", "x_atr"]], a], axis=1)
        block["resolved"] = paired(current)
        block["contrast"] = contrast(target(current))
        backing.append(block)
        print(
            "revision" if revised else "original",
            q,
            len(current),
            round(monotonic() - start, 1),
            flush=True,
        )
    table = pd.concat(panels, ignore_index=True)
    return table


def train(through, folder=OUT):
    from concurrent.futures import ProcessPoolExecutor

    if through == 2023:
        table = branch(through, folder, False)
    else:
        with ProcessPoolExecutor(2) as pool:
            futures = [pool.submit(branch, through, folder, revised) for revised in (False, True)]
            original, revised = [f.result() for f in futures]
        if len(original) != len(revised):
            raise ValueError("Mismatched forecasts")
        table = pd.concat([original, revised], axis=1)
    write_table(folder / f"predictions-{through}.parquet", table)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--through", type=int, choices=(2023, 2024, 2026), default=2023)
    args = cli.parse_args()
    if args.through == 2026:
        from .m5_study import verify

        verify()
    train(args.through)
