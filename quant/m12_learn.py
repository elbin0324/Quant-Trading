"""Forward-only pricing of immediate trades and one contingent recheck."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m9_adapt import MIN_MONTHS, _ridge, _tree

SEED, TREES = 12026, 48
CAP = 4.0
SEED_START = np.datetime64("2020-07-01")
KEY = ["date", "s", "d"]
OUTCOMES = ["n_long_net", "n_short_net"]


def _forest(x, y, w, ids, test, workers):
    """Separate split discovery and leaf estimation by whole historical months."""
    rng = np.random.default_rng(SEED)
    months = ids.max() + 1
    x = np.ascontiguousarray(x, dtype=np.float32)
    test = np.ascontiguousarray(test, dtype=np.float32)
    # Assign seeds and accumulate predictions in tree order for reproducible sums.
    jobs = [
        (rng.permutation(months)[: months // 2], int(rng.integers(2**31))) for _ in range(TREES)
    ]

    def predict(job):
        split, seed = job
        return _tree(x, y, w, np.isin(ids, split), seed, test)

    total = np.zeros((len(test), y.shape[1]))
    if workers == 1 or len(x) < 1000:
        for job in jobs:
            total += predict(job)
    else:
        with ThreadPoolExecutor(workers) as pool:
            for pred in pool.map(predict, jobs):
                total += pred
    return total / TREES


def _forward(task, x, y, dates, extra, fits, workers):
    """Predict held-out blocks. Missing labels still get predictions."""
    score = np.full(y.shape, np.nan)
    counts = np.zeros(len(x), dtype=int)
    complete = np.isfinite(y).all(axis=1)
    years = dates.astype("datetime64[Y]")
    cutoffs = np.unique(years[years >= np.datetime64("2021")]).astype("datetime64[D]")
    if task == "later":
        cutoffs = np.insert(cutoffs, 0, SEED_START)
    for cutoff in cutoffs:
        live = (dates >= cutoff) & (years == cutoff.astype("datetime64[Y]"))
        if not live.any():
            continue
        train = np.flatnonzero(complete & (dates < cutoff))
        counts[live] = len(train)
        prior = dates[train]
        days = len(np.unique(prior))
        months, ids = np.unique(prior.astype("datetime64[M]"), return_inverse=True)
        ready = len(months) >= MIN_MONTHS
        fits.append(
            dict(
                task=task,
                cutoff=str(cutoff),
                first=str(prior.min()) if days else None,
                latest=str(prior.max()) if days else None,
                n=len(train),
                days=days,
                months=len(months),
                trained=ready,
                scored=int(live.sum()),
                extra_scored=int((live & extra).sum()),
            )
        )
        if not ready:
            continue
        # Each pair gets the same weight. Normalize the penalty scale in session units
        # without letting a later burst of events downweight earlier signals on its day.
        w = np.full(len(train), days / len(train))
        inputs, labels, test = x[train], y[train], x[live]
        ridge = _ridge(inputs, labels, w, test)
        trees = _forest(inputs, labels, w, ids, test, workers)
        score[live] = (ridge + trees) / 2
        if not np.isfinite(score[live]).all():
            raise ArithmeticError("Nonfinite decision forecast")
    return score, counts


def _sides(score, direction):
    """Forecast columns are long and short in dollars, net of ordinary fees."""
    long, short = score.T
    best = np.where(long == short, direction, np.sign(long - short))
    best = np.where(np.isfinite(long), best, 0).astype(np.int8)
    return best, np.where(np.maximum(long, short) > 0, best, 0)


def _stages(frame, main_n):
    """Link rechecks to parents, keeping secondary tape keys separate."""
    if frame[KEY].isna().any().any() or not frame.stage.isin([0, 1]).all():
        raise ValueError("Invalid event keys or stages")
    now, later = (np.flatnonzero(frame.stage.to_numpy() == k) for k in (0, 1))
    keys = pd.MultiIndex.from_frame(frame[KEY].assign(extra=np.arange(len(frame)) >= main_n))
    if not keys[now].is_unique or not keys[later].is_unique:
        raise ValueError("Duplicate parent or recheck")
    linked = keys[now].get_indexer(keys[later])
    if (linked < 0).any():
        raise ValueError("Recheck without parent")
    return now, later, linked


def fit_predict(panel, extra=None, *, workers=3):
    """Return row-aligned forecasts and a JSON audit of each training window.

    Supply the joined event, feature and execution panel. Optional secondary tape
    rows are scored after the main rows and never supply labels, even for waiting.
    Both panels must be in date, s, d, stage order within their own tape.
    """
    if workers not in (1, 2, 3):
        raise ValueError("Expected one to three tree workers")
    if not panel.columns.is_unique or (extra is not None and not extra.columns.is_unique):
        raise ValueError("Duplicate feature or outcome columns")
    geometry = ["d", "atr"] + sorted(c for c in panel if c.startswith(("g_", "x_clock_")))
    full = geometry + sorted(c for c in panel if c.startswith("x_") and c not in geometry)
    needed = ["date", "s", "stage", "pts", *full]
    frame = panel
    if extra is not None:
        frame = pd.concat([panel[needed], extra[needed]])
    now, later, linked = _stages(frame, len(panel))
    dates = pd.to_datetime(frame.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    x = frame[full].to_numpy(float, na_value=np.nan)
    risk = frame.pts.to_numpy(float, na_value=np.nan) * USD
    d = frame.d.to_numpy()
    secondary = np.arange(len(frame)) >= len(panel)
    net = np.full((len(frame), 2), np.nan)
    net[: len(panel)] = panel[OUTCOMES].to_numpy(float, na_value=np.nan)
    if (
        np.isnat(dates).any()
        or (dates < np.datetime64("2020-01-01")).any()
        or not np.isfinite(x).all()
        or not np.isin(d, [-1, 1]).all()
        or (x[:, 1] <= 0).any()
        or not np.isfinite(risk).all()
        or (risk <= 0).any()
        or not np.array_equal(risk[now[linked]], risk[later])
        or np.isinf(net).any()
    ):
        raise ValueError("Invalid predictors, stop distances or ordinary outcomes")

    # Adding back the standard fee puts the zero-signal prior at -COST net.
    # A cancellation has net zero, so its training response includes the offset.
    bound = CAP * risk[:, None]
    adjusted = np.clip(net + COST, -bound, bound)
    # Learn follow and fade in the same orientation for highs and lows.
    relative = np.where(d[:, None] == 1, adjusted, adjusted[:, ::-1]) / risk[:, None]
    fits = []

    def directions(task, ids, features):
        pred, n = _forward(
            task, features[ids], relative[ids], dates[ids], secondary[ids], fits, workers
        )
        actual = np.where(d[ids, None] == 1, pred, pred[:, ::-1])
        return actual * risk[ids, None] - COST, n

    price = np.full_like(net, np.nan)
    train_n = np.zeros(len(frame), dtype=int)
    price[later], train_n[later] = directions("later", later, x)
    price[now], train_n[now] = directions("now", now, x)
    best, trade = _sides(price, d)
    geom = np.full_like(net, np.nan)
    geom[now], _ = directions("geometry", now, x[:, : len(geometry)])
    geom_side, geom_trade = _sides(geom, d)

    # Each historical parent receives the net of the action actually selected by
    # its out-of-sample recheck model. Missing rechecks and abstentions earn zero.
    # An unresolved chosen action stays unknown, even if its opposite resolved.
    delayed = np.zeros(len(now))
    take = trade[later] != 0
    chosen = later[take]
    delayed[linked[take]] = adjusted[chosen, (trade[chosen] == -1).astype(int)] - COST
    delayed[(dates[now] < SEED_START) | secondary[now]] = np.nan
    wait_price = np.full(len(frame), np.nan)
    wait_n = np.zeros(len(frame), dtype=int)
    hold, wait_n[now] = _forward(
        "wait", x[now], (delayed / risk[now])[:, None], dates[now], secondary[now], fits, workers
    )
    wait_price[now] = hold[:, 0] * risk[now]
    wait = wait_price > np.maximum(0, price.max(axis=1))
    action = np.zeros(len(frame), dtype=np.int8)
    action[now] = np.where(wait[now], 0, trade[now])
    action[later] = np.where(wait[now[linked]], trade[later], 0)
    predictions = pd.DataFrame(
        dict(
            p_long=price[:, 0],
            p_short=price[:, 1],
            best_side=best,
            trade_side=trade,
            train_n=train_n,
            p_wait=wait_price,
            wait_n=wait_n,
            wait=wait,
            v12_side=action,
            geom_long=geom[:, 0],
            geom_short=geom[:, 1],
            geom_side=geom_side,
            geom_trade=geom_trade,
        ),
        index=frame.index,
    )
    audit = dict(
        seed=SEED,
        trees=TREES,
        cap=CAP,
        min_months=MIN_MONTHS,
        features=dict(full=full, geometry=geometry),
        fits=fits,
    )
    return predictions, audit
