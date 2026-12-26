"""Exploratory Model 12 challenger. Keep the original labels and decisions separate."""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m12_learn import KEY, MIN_MONTHS, OUTCOMES, SEED, SEED_START, _sides, _stages

PARAMS = dict(
    loss="squared_error",
    max_iter=64,
    learning_rate=0.06,
    max_leaf_nodes=7,
    min_samples_leaf=200,
    max_bins=63,
    l2_regularization=100.0,
    random_state=SEED,
    early_stopping=False,
)


def seed_record(panel, forecast, cap):
    """Describe support for initial wait learning on primary-tape 2020 H2 only."""
    if not panel.index.equals(forecast.index):
        raise ValueError("Seed observations and predictions are misaligned")
    h2 = (panel.date >= "2020-07-01") & (panel.date < "2021-01-01")
    recheck = h2 & panel.stage.eq(1)
    chosen = recheck & forecast.trade_side.ne(0)
    rows = panel.loc[chosen]
    side = forecast.trade_side[chosen].to_numpy()
    net = np.where(side == 1, rows.n_long_net, rows.n_short_net).astype(float)
    known = np.isfinite(net)
    nonzero = known & (net != 0)
    target = net.copy()
    if cap is not None:
        limit = cap * USD * rows.pts.to_numpy(float)
        target = np.clip(net + COST, -limit, limit) - COST
    return dict(
        parents=int((h2 & ~recheck).sum()),
        rechecks=int(recheck.sum()),
        selected=int(chosen.sum()),
        selected_dates=int(rows.date.nunique()),
        resolved=int(known.sum()),
        cancelled=int((net == 0).sum()),
        unresolved=int((~known).sum()),
        net=round(float(net[known].sum()), 2),
        training_net=round(float(target[known].sum()), 2),
        nonzero=int(nonzero.sum()),
        nonzero_dates=int(rows.date[nonzero].nunique()),
    )


def _annual(task, x, y, dates, secondary, fits):
    """Score each calendar year and the 2020 H2 seed from strictly earlier labels."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    live_year = dates.astype("datetime64[Y]")
    cuts = np.unique(live_year[live_year >= np.datetime64("2021")]).astype("datetime64[D]")
    if task == "later":
        cuts = np.insert(cuts, 0, SEED_START)
    score, count = np.full(y.shape, np.nan), np.zeros(len(x), dtype=int)
    available = ~secondary & np.isfinite(y).all(axis=1)
    for cutoff in cuts:
        live = (dates >= cutoff) & (live_year == cutoff.astype("datetime64[Y]"))
        if not live.any():
            continue
        train = available & (dates < cutoff)
        prior = dates[train]
        count[live] = len(prior)
        months = len(np.unique(prior.astype("datetime64[M]")))
        ready = months >= MIN_MONTHS
        fits.append(
            dict(
                task=task,
                cutoff=str(cutoff),
                first=str(prior.min()) if len(prior) else None,
                latest=str(prior.max()) if len(prior) else None,
                n=len(prior),
                days=len(np.unique(prior)),
                months=months,
                trained=ready,
                scored=int(live.sum()),
                extra_scored=int((live & secondary).sum()),
            )
        )
        if not ready:
            continue
        history, test = x[train], x[live]
        for j in range(y.shape[1]):
            model = HistGradientBoostingRegressor(**PARAMS).fit(history, y[train, j])
            score[live, j] = model.predict(test)
        if not np.isfinite(score[live]).all():
            raise ArithmeticError("Invalid boosted prediction")
    return score, count


def fit_predict(panel, extra=None):
    """Return primary rows followed by optional score-only rows, in input order."""
    if not panel.columns.is_unique or (extra is not None and not extra.columns.is_unique):
        raise ValueError("Duplicate input columns")
    geometry = ["d", "atr"] + sorted(c for c in panel if c.startswith(("g_", "x_clock_")))
    features = geometry + sorted(c for c in panel if c.startswith("x_") and c not in geometry)
    fields = [*KEY[:2], "stage", "pts", *features]
    frame = panel if extra is None else pd.concat([panel[fields], extra[fields]])
    dates = pd.to_datetime(frame.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    secondary = np.arange(len(frame)) >= len(panel)
    now, later, parent = _stages(frame, len(panel))
    x = frame[features].to_numpy(float, na_value=np.nan)
    d = frame.d.to_numpy()
    risk = USD * frame.pts.to_numpy(float, na_value=np.nan)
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
        or not np.array_equal(risk[now[parent]], risk[later])
        or np.isinf(net).any()
    ):
        raise ValueError("Invalid predictors, stop distances or ordinary outcomes")

    # The common component includes the effect of different stop times on the
    # same price path. The contrast changes sign with the approach direction.
    common = (net[:, 0] + net[:, 1]) / 2 + COST
    contrast = d * (net[:, 0] - net[:, 1]) / 2
    target = np.column_stack((common, contrast)) / risk[:, None]
    fits = []
    price, train_n = np.full_like(net, np.nan), np.zeros(len(frame), dtype=int)
    for name, ids in (("later", later), ("now", now)):
        pred, train_n[ids] = _annual(name, x[ids], target[ids], dates[ids], secondary[ids], fits)
        c = pred[:, 0] * risk[ids] - COST
        diff = pred[:, 1] * d[ids] * risk[ids]
        price[ids, 0], price[ids, 1] = c + diff, c - diff
    best, trade = _sides(price, d)

    # Expired watches, skipped rechecks and cancellations all pay zero. Never
    # select the better realized side or use an earlier year's in-sample fit.
    value = np.zeros(len(now))
    take = trade[later] != 0
    chosen = later[take]
    value[parent[take]] = net[chosen, (trade[chosen] == -1).astype(int)]
    value[dates[now] < SEED_START] = np.nan
    wait_price = np.full(len(frame), np.nan)
    wait_n = np.zeros(len(frame), dtype=int)
    prediction, wait_n[now] = _annual(
        "wait", x[now], (value / risk[now])[:, None], dates[now], secondary[now], fits
    )
    wait_price[now] = prediction[:, 0] * risk[now]
    wait = wait_price > np.maximum(0, price.max(axis=1))
    action = np.zeros(len(frame), dtype=np.int8)
    action[now] = np.where(wait[now], 0, trade[now])
    action[later] = np.where(wait[now[parent]], trade[later], 0)
    out = pd.DataFrame(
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
        ),
        index=frame.index,
    )
    audit = dict(
        seed=SEED,
        params=PARAMS.copy(),
        min_months=MIN_MONTHS,
        features=dict(full=features),
        fits=fits,
        seed_record=seed_record(panel, out.iloc[: len(panel)], cap=None),
    )
    return out, audit
