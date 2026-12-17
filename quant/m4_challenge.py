"""Model 4 alternative. Estimate gross sign frequencies and conditional payoffs.

The only value used for action selection is expected net USD per attempted MES.
See docs/m4-challenge.md for the fixed partitions, weighting and prior.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .m2_sim import COST, SEGMENTS, USD

VERSION = "mes-conditional-payoffs-1"
_BASE = ("plan", "geometry", "cash")
_BRANCHES = (
    _BASE + ("side", "part"),
    _BASE + ("family", "trend", "volume"),
    _BASE + ("family", "visits", "deep"),
)
_LEVELS = tuple(dict.fromkeys(b[:i] for b in _BRANCHES for i in range(1, len(b) + 1)))
_FIELDS = (
    "s",
    "plan",
    "family",
    "mark",
    "target",
    "risk_pts",
    "horizon",
    "x_atr",
    "x_side",
    "x_move_15",
    "x_vol_relative",
    "x_mem_count",
    "x_penetration",
)
# Conditional mean gains and loss magnitudes are in units of the planned stop.
_STATE = ("p_cancel", "p_flat", "p_gain", "p_loss", "gain", "loss")
_PRIOR = np.array([0.0, 0.0, 0.5, 0.5, 1.0, 1.0])


def _bins(frame):
    """Map each action independently to a small set of signal-time categories."""
    f = frame.loc[:, _FIELDS]
    s, mark, target, risk, horizon, atr, side, trend, vol, visits, depth = (
        f[name].to_numpy(float) for name in _FIELDS if name not in ("plan", "family")
    )
    if (
        not np.isfinite([s, mark, risk, horizon, atr, side, trend, vol, visits, depth]).all()
        or np.isinf(target).any()
        or (risk <= 0).any()
        or (atr <= 0).any()
        or (horizon <= 0).any()
        or (abs(side) != 1).any()
        or f[["plan", "family"]].isna().any().any()
    ):
        raise ValueError("Invalid decision fields in conditional payoff model")

    # A timed exit cannot run past the scheduled cut. The nominal six-second
    # delay is known. The actual fill time must never enter this calculation.
    end = np.where(s < SEGMENTS[0][1], SEGMENTS[0][1], SEGMENTS[1][1])
    seconds = np.clip(end - s - 26, 0, horizon)
    sigma = atr * np.sqrt(np.pi / 8 * seconds / 60)
    geometry = np.where(
        np.isnan(target),
        np.digitize(sigma / risk, [1, 1.25]),
        3 + np.digitize(abs(target - mark) / risk, [1.5, 1.75, 2]),
    )
    return pd.DataFrame(
        dict(
            plan=f["plan"].to_numpy(),
            family=f["family"].to_numpy(),
            geometry=geometry,
            cash=(s >= 55800) & (s < 79200),
            side=side.astype(int),
            part=np.digitize(s, [28800, 52200, 55800, 63000, 72000, 79200]),
            trend=np.digitize(trend, [-1, 1]),
            volume=np.where(vol <= 0, 0, np.where(vol < 1.5, 1, 2)),
            visits=np.digitize(visits, [1, 2]),
            deep=depth >= 1,
        )
    )


def _weights(train, asof):
    """One vote per occupied half-hour within a plan, at most 12 per session."""
    clock = train[["date", "plan", "s"]].copy()
    clock["slot"] = clock.s // 1800
    day = ["date", "plan"]
    copies = clock.groupby(day + ["s"]).s.transform("size")
    times = clock.groupby(day + ["slot"]).s.transform("nunique")
    slots = clock.groupby(day).slot.transform("nunique")
    age = (np.datetime64(asof, "D") - clock.date.to_numpy("datetime64[D]")).astype(int)
    return np.exp2(-age / 365) * (np.minimum(1, 12 / slots) / times / copies).to_numpy()


def _update(totals, parent, fine):
    """Pool outcome frequencies and, separately, each sign's conditional size."""
    n = totals[:, :4]
    prior_n = 64 * parent[:, :4]
    probabilities = (n + prior_n) / (n.sum(axis=1, keepdims=True) + 64)
    # The more granular splits can change direction more readily than payoff
    # sizes. Scale the prior observations by the corresponding sign probability.
    prior_sign = prior_n[:, 2:4] * (2 if fine else 1)
    means = (totals[:, 4:] + prior_sign * parent[:, 4:]) / (n[:, 2:4] + prior_sign)
    return np.column_stack((probabilities, means))


def _pool(groups, key):
    """Use each earlier path once, at its longest matching prefix."""
    index = groups[key].index
    nested = [
        groups[key[:i]].reindex(index.droplevel(list(range(i, len(key))))).to_numpy()
        for i in range(1, len(key))
    ]
    nested.append(groups[key].to_numpy())
    params = _PRIOR[None, :]
    for depth, totals in enumerate(nested, 1):
        if depth < len(key):
            # Remove closer matches before forming this level's prior. Clamp
            # roundoff where two nonnegative sums coincide.
            totals = np.maximum(0, totals - nested[depth])
        params = _update(totals, params, fine=depth > len(_BASE))
    return pd.DataFrame(params, index=index, columns=_STATE)


def _fit(prior, asof):
    labels = ["gross", "cost", "net"]
    train = prior.loc[:, ["date", *_FIELDS, *labels]].dropna(subset=labels)
    model = dict(
        version=VERSION,
        asof=asof,
        trained_through=str(train.date.iloc[-1]) if len(train) else None,
        n_train=len(train),
        tables={},
    )
    if train.empty:
        return model
    gross, cost = train[["gross", "cost"]].to_numpy(float).T
    if (
        not np.isfinite([gross, cost]).all()
        or not np.isin(cost, [0, COST]).all()
        or ((cost == 0) & (gross != 0)).any()
    ):
        raise ValueError("Expected resolved gross payoffs and standard round-trip costs")
    bins = _bins(train)
    unit = gross / (USD * train.risk_pts.to_numpy(float))
    y = np.column_stack(
        (
            cost == 0,
            (cost > 0) & (gross == 0),
            gross > 0,
            gross < 0,
            np.maximum(0, unit),
            np.maximum(0, -unit),
        )
    )
    moments = pd.DataFrame(y * _weights(train, asof)[:, None])
    groups = {}
    for key in _LEVELS:
        groups[key] = moments.groupby([bins[name] for name in key]).sum()
        table = _pool(groups, key)
        model["tables"]["/".join(key)] = table.reset_index().to_numpy().tolist()
    return model


def components(model, panel):
    """Audit the equal mixture. Only pre-entry fields are required for inference."""
    if model["version"] != VERSION:
        raise ValueError("Unknown conditional payoff model")
    bins = _bins(panel)
    states = {(): np.broadcast_to(_PRIOR, (len(panel), len(_PRIOR)))}
    for key in _LEVELS:
        values = states[key] = states[key[:-1]].copy()
        if model["tables"]:
            rows = model["tables"]["/".join(key)]
            table = pd.DataFrame(rows, columns=(*key, *_STATE)).set_index(list(key))
            index = pd.MultiIndex.from_frame(bins[list(key)]) if len(key) > 1 else bins["plan"]
            match = table.index.get_indexer(index)
            found = match >= 0
            values[found] = table.to_numpy()[match[found]]

    # Average the three joint distributions, not the product of separately
    # averaged probabilities and magnitudes. Preserve each branch's association.
    p = np.mean([states[k][:, :4] for k in _BRANCHES], axis=0)
    dollars = USD * panel.risk_pts.to_numpy(float)
    masses = np.mean([states[k][:, 2:4] * states[k][:, 4:] for k in _BRANCHES], axis=0)
    amounts = masses * dollars[:, None]
    result = pd.DataFrame(p, columns=_STATE[:4], index=panel.index)
    result["gain_usd"] = amounts[:, 0] / p[:, 2]
    result["loss_usd"] = amounts[:, 1] / p[:, 3]
    result["score"] = amounts[:, 0] - amounts[:, 1] - COST * (1 - p[:, 0])
    return result


def score_many(model, panel):
    """Score a label-free batch using one frozen JSON model."""
    return components(model, panel)[["score"]]


def predict(panel, asofs, models=None):
    """Expanding walk forward. Ignore unresolved labels in fitting, score all actions."""
    dates = panel.date.to_numpy("datetime64[D]")
    boundaries = np.asarray(list(asofs), dtype="datetime64[D]")
    if (
        np.isnat(dates).any()
        or np.isnat(boundaries).any()
        or (dates[1:] < dates[:-1]).any()
        or (boundaries[1:] <= boundaries[:-1]).any()
    ):
        raise ValueError("Expected sorted session dates and strictly increasing as-of dates")
    starts = dates.searchsorted(boundaries)
    result = np.full(len(panel), np.nan)
    for i, boundary in enumerate(boundaries):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(starts) else len(panel)
        model = _fit(panel.iloc[:start], str(boundary))
        if models is not None:
            models[str(boundary)] = model
        if start < end:
            result[start:end] = score_many(model, panel.iloc[start:end]).score.to_numpy()
    return pd.DataFrame({"score": result}, index=panel.index)
