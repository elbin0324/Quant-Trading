"""Development-only Model 6 diagnostic of simulated entry versus realized gross."""

import json

import numpy as np
import pandas as pd

from quant import m6_learn as ml
from quant.m6_panel import read
from quant.m6_train import EV, FEE, KEY, PLANS, inputs, outcomes

YEARS = (2021, 2022, 2023)
FOLDS = [f"{year}-{month}-01" for year in YEARS for month in ("01", "07")]
DRAWS, SEED = 5_000, 6607


def _matrix(frame, prefix):
    return frame[[prefix + p for p in PLANS]].to_numpy(float)


def _entries(events):
    """A position can enter and still have an unresolved exit."""
    flags = {}
    for plan in PLANS:
        entered = events[plan + "_entry_s"].notna()
        empty = events[plan + "_reason"].isin(["skip", "cancel"])
        if (entered == empty).any() or (events.loc[empty, plan + "_gross"] != 0).any():
            raise ValueError("Inconsistent entry or payoff")
        flags[plan] = entered.astype(float)
    return pd.DataFrame(flags)


def _priors(x, entered, net, q):
    """Dollar forecasts were fitted only on resolved outcomes in each plan."""
    age = (np.datetime64(q) - x.date.to_numpy("datetime64[D]")).astype(int)
    w = np.exp2(-age / ml.HALF_LIFE)
    valid = np.isfinite(net)
    filled = valid * entered.to_numpy(float)
    counts = w @ filled
    if (counts == 0).any():
        raise ValueError("Missing historical completed fills")
    return counts / (w @ valid), (w @ np.nan_to_num(net)) / counts + FEE


def walk(x, entered, net, saved):
    """Predict binary entry from prior sessions. Check archived scores independently."""
    start = x.date.searchsorted(FOLDS[0])
    if (
        not x.date.between("2020-01-01", "2023-12-31").all()
        or not x.index.equals(entered.index)
        or not x.iloc[start:][KEY].reset_index(drop=True).equals(saved[KEY].reset_index(drop=True))
        or not np.array_equal(net[start:], _matrix(saved, "y_"), equal_nan=True)
        or not np.isfinite(saved[EV].to_numpy(float)).all()
    ):
        raise ValueError("Expected matching 2020–23 development inputs and 2021–23 forecasts")
    results = []
    for q, end in zip(FOLDS, FOLDS[1:] + ["2024-01-01"], strict=True):
        i, j = x.date.searchsorted([q, end])
        prior, test = x.iloc[:i], x.iloc[i:j]
        past = entered.iloc[:i]
        original = saved.iloc[i - start : j - start]
        if not i or i == j or not original["asof"].eq(q).all():
            raise ValueError("Missing or misaligned forecast fold")
        p, g = _priors(prior, past, net[:i], q)
        if not np.allclose(_matrix(original, "mean_"), p * (g - FEE), atol=1e-9, rtol=0):
            raise ValueError("Historical net mean mismatch")
        raw = ml.raw(ml.fit(prior, past, q), test)
        rate = _matrix(raw, "mean_")
        estimate = sum(np.clip(_matrix(raw, k), 0, 1) for k in ("ridge_", "trees_")) / 2
        results.append(
            np.stack(
                [rate, estimate, np.broadcast_to(p, rate.shape), np.broadcast_to(g, rate.shape)]
            )
        )
    return np.concatenate(results, axis=1)


def _ranks(values, folds):
    """Midranks and exact quartile masses, split evenly across any boundary ties."""
    groups = pd.Series(values).groupby(np.asarray(folds))
    n = groups.transform("size").to_numpy()
    left = groups.rank(method="min").to_numpy() - 1
    right = groups.rank(method="max").to_numpy()
    mid = (left + right) / (2 * n) - 0.5
    bottom = np.clip((n / 4 - left) / (right - left), 0, 1)
    top = np.clip((right - 0.75 * n) / (right - left), 0, 1)
    return mid, bottom, top


def _components(d, p, g, entered, net):
    """Decompose the original forecast's MSE gain over its own historical mean."""
    valid = np.isfinite(net)
    baseline = p * (g - FEE)
    gain = (net - baseline) ** 2 - (net - baseline - d) ** 2
    parts = dict(
        fill=np.where(valid, 2 * d * (entered - p) * (g - FEE), np.nan),
        gross=2 * d * (net - entered * (g - FEE)),
        penalty=np.where(valid, -(d**2), np.nan),
    )
    if not np.allclose(sum(parts.values()), gain, atol=1e-8, equal_nan=True):
        raise ArithmeticError("Invalid dollar error decomposition")
    return dict(**parts, gain=gain)


def _resampler(dates):
    months, codes = np.unique(dates.str[:7], return_inverse=True)
    n = len(months)
    sample = np.random.default_rng(SEED).multinomial(n, np.full(n, 1 / n), size=DRAWS)
    weights = np.vstack([np.ones(n), sample])

    def mean(v, w=None):
        valid = np.isfinite(v)
        mass = valid.astype(float) if w is None else w * valid
        numer = weights @ np.bincount(codes, weights=np.nan_to_num(v) * mass)
        denom = weights @ np.bincount(codes, weights=mass)
        return np.divide(numer, denom, out=np.full_like(numer, np.nan), where=denom > 0)

    return mean


def _interval(samples):
    valid = samples[1:][np.isfinite(samples[1:])]
    return dict(
        value=float(samples[0]) if np.isfinite(samples[0]) else None,
        ci95=np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None,
        valid_draws=len(valid),
    )


def _simultaneous(samples):
    full, draws = samples[0], samples[1:]
    sd = draws.std(axis=0, ddof=1)
    z = np.abs(draws - full) / np.where(sd > 0, sd, 1.0)
    radius = np.quantile(z.max(axis=1), 0.95) * sd
    return np.column_stack([full - radius, full + radius])


def _ranking(ev, prob, fill, net, folds, mean):
    rank, low, high = _ranks(ev, folds)
    fill_rank, _, _ = _ranks(prob, folds)
    scale = np.linalg.norm(rank) * np.linalg.norm(fill_rank)
    measures = dict(
        ev_usd=ev,
        predicted_fill=prob,
        fill=fill,
        gross_per_fill_usd=np.where(fill == 1, net + FEE, np.nan),
        net_per_contact_usd=net,
    )
    result = dict(
        tied_folds=int(pd.Series(ev).groupby(folds).nunique().eq(1).sum()),
        rank_correlation=float(rank @ fill_rank / scale) if scale else None,
    )
    for name, value in measures.items():
        lo, hi = mean(value, low), mean(value, high)
        result[name] = dict(
            bottom=float(lo[0]) if np.isfinite(lo[0]) else None,
            top=float(hi[0]) if np.isfinite(hi[0]) else None,
            top_minus_bottom=_interval(hi - lo),
        )
    return result


def _highest(ev, prob, fill, net):
    winner = ev.argmax(axis=1)
    i = np.arange(len(ev))
    selected = fill[i, winner]
    y = net[i, winner]
    return dict(
        counts={p: int((winner == j).sum()) for j, p in enumerate(PLANS)},
        positive=int((ev.max(axis=1) > 0).sum()),
        predicted_fill=float(prob[i, winner].mean()),
        observed_fill=float(selected.mean()),
        gross_per_fill_usd=float(np.nanmean(y[selected == 1]) + FEE)
        if np.any((selected == 1) & np.isfinite(y))
        else None,
        net_per_contact_usd=float(np.nanmean(y)) if np.isfinite(y).any() else None,
    )


def compare(events, saved):
    x, entered = inputs(events), _entries(events)
    y = outcomes(events).to_numpy(float)
    rate, prob, p, g = walk(x, entered, y, saved)
    fill, net = entered.to_numpy(float)[-len(saved) :], y[-len(saved) :]
    ev = saved[EV].to_numpy(float)
    parts = _components(ev - _matrix(saved, "mean_"), p, g, fill, net)
    mean = _resampler(saved.date)
    old, new = (rate - fill) ** 2, (prob - fill) ** 2
    gains = np.column_stack([mean(v) for v in (old - new).T])
    bounds = _simultaneous(gains)
    plans = {}
    for j, plan in enumerate(PLANS):
        plans[plan] = dict(
            fills=int(fill[:, j].sum()),
            unresolved=int(np.isnan(net[:, j]).sum()),
            historical_brier=float(old[:, j].mean()),
            fitted_brier=float(new[:, j].mean()),
            brier_gain=dict(**_interval(gains[:, j]), simultaneous95=bounds[j].tolist()),
            ranking=_ranking(
                ev[:, j], prob[:, j], fill[:, j], net[:, j], saved["asof"].to_numpy(), mean
            ),
            mse_gain_usd2={k: _interval(mean(v[:, j])) for k, v in parts.items()},
        )
    return dict(
        contacts=len(saved),
        months=saved.date.str[:7].nunique(),
        folds=FOLDS,
        seed=SEED,
        draws=DRAWS,
        plans=plans,
        highest=_highest(ev, prob, fill, net),
    )


def study():
    events = read("events", (2020, *YEARS))
    saved = read("pred", YEARS)
    if saved.date.str[:7].nunique() != 36:
        raise ValueError("Expected all development months")
    return compare(events, saved)


if __name__ == "__main__":
    print(json.dumps(study(), allow_nan=False, indent=2))
