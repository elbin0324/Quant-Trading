"""Exact additive attribution of model forecasts at recorded decision closes."""

from __future__ import annotations

import numpy as np

from . import SOURCE, STATUS

GROUPS = ("baseline", "flow", "price", "context", "geometry", "response", "memory", "joint")
ZONE_GROUPS = ("geometry", "response", "memory", "joint")
_MEMORY = {"z_memory", "z_fatigue", "z_repeat", "z_interaction", "z_trend_repeat"}
_GEOMETRY = {"z_room", "z_defense", "z_contact", "z_cluster", "z_trend_contact"}


def _group(feature, mapping):
    family = mapping[feature]
    if family != "zones":
        return family
    if feature in _MEMORY:
        return "memory"
    if feature in _GEOMETRY:
        return "geometry"
    return "response"


def explain(panel, models, orders, zones, *, horizon=90, calibrated=False):
    """Attribute every order score in USD/share. No future trade outcome is read.

    Group totals include both directional and common-path coefficients. The
    signed score is reconstructed using only prior-year training statistics.
    """
    import pandas as pd

    from ..learning import HORIZONS

    h = HORIZONS.index(horizon)
    years = panel.dates // 10000
    d = orders["day"].to_numpy(dtype=int)
    t = orders["t"].to_numpy(dtype=int)
    side = orders["side"].to_numpy(dtype=int)
    col = np.searchsorted(panel.times, t)
    if (
        (d < 0).any()
        or (d >= len(years)).any()
        or (col >= len(panel.times)).any()
        or (panel.times[col] != t).any()
        or (np.abs(side) != 1).any()
    ):
        raise ValueError("Orders do not match market states")
    # Use panel risk, even when the execution policy subsequently changes the stop.
    scale = panel.risk[d, col]
    if not panel.valid[d, col].all():
        raise ValueError("An order was made on an invalid minute")
    mapping = {f: group for group, names in panel.groups.items() for f in names}
    scores = {k: np.zeros(len(d)) for k in GROUPS}
    detail = {"z_defense": np.zeros(len(d)), "z_room": np.zeros(len(d))}
    largest = np.empty(len(d), dtype=object)
    largest_value = np.zeros(len(d))
    for yr in np.unique(years[d]):
        m = models[str(yr)]
        ids = np.flatnonzero(years[d] == yr)
        if m["training_last"] >= panel.dates[d[ids]].min():
            raise ValueError("Model uses non-prior data")
        features = m["columns"]
        raw = np.column_stack([panel.features[k][d[ids], col[ids]] for k in features])
        x = np.clip((raw - m["mean"]) / m["scale"], -4.0, 4.0)
        coefs = np.asarray(m["coef"])
        bias = np.asarray(m["intercept"])
        directional, common = m["slope"] if calibrated else (1.0, 1.0)
        signed = directional * side[ids]
        scores["baseline"][ids] = scale[ids] * (signed * bias[h] + common * bias[h + len(HORIZONS)])
        effect = x * (signed[:, None] * coefs[:, h] + common * coefs[:, h + len(HORIZONS)])
        effect *= scale[ids, None]
        for j, name in enumerate(features):
            scores[_group(name, mapping)][ids] += effect[:, j]
            if name in detail:
                detail[name][ids] = effect[:, j]
        strongest = np.abs(effect).argmax(axis=1)
        largest[ids] = np.take(features, strongest)
        largest_value[ids] = effect[np.arange(len(ids)), strongest]
    total = sum(scores.values())
    if "forecast" in orders:
        np.testing.assert_allclose(
            orders["forecast"],
            total,
            atol=1.0e-9,
            rtol=1.0e-8,
            err_msg="Recorded score differs from attribution",
        )
    info = dict(
        order_id=np.arange(len(d)),
        day=d,
        date=panel.dates[d],
        t=t,
        side=side,
        spot=panel.spot[d, col],
        risk=scale,
        score=total,
        cost=orders["cost_est"].to_numpy(),
        top_feature=largest,
        top_effect=largest_value,
    )
    info.update({"score_" + k: v for k, v in scores.items()})
    info.update({"score_" + k: v for k, v in detail.items()})
    info["score_zones"] = sum(scores[k] for k in ZONE_GROUPS)
    for key in (
        "anchor_id",
        "pivot",
        "width",
        "support",
        "resistance",
        "direction",
        "approach",
        "event_age",
        "duration",
        "adverse",
        "push",
        "activity",
        "tests",
        "prior_quality",
        "prior_duration",
        "prior_activity",
        "prior_shape",
        "prior_body",
        "prior_move",
        "prior_trend",
        "defense",
        "room",
        "memory",
        "fatigue",
        "families",
    ):
        info[key] = zones[key][d, t]
    info["level"] = np.take(SOURCE, zones["source"][d, t].astype(int))
    info["reaction"] = np.take(STATUS, zones["status"][d, t].astype(int))
    info["prior_reaction"] = np.take(STATUS, zones["prior_status"][d, t].astype(int))
    return pd.DataFrame(info)
