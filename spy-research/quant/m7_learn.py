"""Directional forecasts. Train on normalized long outcomes, then compare net dollars."""

import numpy as np
import pandas as pd

from . import m7_ml
from .m6c_engine import thresholds
from .m7_state import PLANS

NAMES = ("blend", "linear", "trees")
COST = 3.72
PENALTY = 0.20


def linear_features(x):
    """Absolute price orientation, with prespecified interactions for the active setup."""
    use = [
        c
        for c in x
        if c.startswith("m_") and not c.startswith(("m_valid", "m_nqok", "m_rtyok", "m_flowok"))
    ]
    d = x.z_d.to_numpy()
    z = {c: x[c].to_numpy() for c in sorted(use)}
    z["approach"] = d
    z["week"] = d * x.x_market_prior_week_move
    z["yesterday"] = d * x.x_market_prior_move
    z["first_half_hour"] = d * x.x_market_opening_move
    z["signed_push"] = d * x.r_move
    z["pressure"] = d * x.r_pressure
    z["clock_volume"] = np.log1p(x.x_market_clock_vol)
    z["surge"] = x.m_es60 * np.log1p(x.x_market_clock_vol)
    z["late_move"] = x.m_last_hour * x.m_from_prior
    z["late_risk"] = z["late_move"] * x.m_vix_z
    z["europe_flow"] = x.m_europe * x.m_from_prior
    z["open_trend"] = x.m_open_hour * x.m_es1800
    z["fear_reversal"] = x.m_from_prior * x.m_vix_z
    z["skew_trend"] = x.m_es1800 * x.m_skew_z
    z["vol_trend"] = x.m_es1800 * x.m_vvix_z
    z["breadth_trend"] = x.m_agree1800 * x.m_rvx_ratio_z
    z["tech_trend"] = x.m_gap1800 * x.m_vxn_ratio_z
    z["option_move"] = d * x.r_new_ctx_opt_dimbalance * x.r_move
    z["pace"] = d * x.r_efficiency * x.r_pressure_15
    for plan in PLANS:
        indicator = x["z_plan_" + plan]
        z[plan + "_side"] = indicator * d
        z[plan + "_trend"] = indicator * x.m_es1800
        z[plan + "_flow"] = indicator * x.m_flow300
        z[plan + "_volume"] = indicator * d * z["clock_volume"]
        z[plan + "_history"] = indicator * d * np.log1p(x.x_mem_count)
        z[plan + "_wick"] = indicator * d * x.r_candle_wick
        z[plan + "_test"] = indicator * d * x.r_returns
    return pd.DataFrame(z, index=x.index)


def linear_fit(x, y, w):
    columns = linear_features(x)
    values = columns.to_numpy(float)
    mass = w.sum()
    mean = w @ values / mass
    spread = np.maximum(np.sqrt(w @ (values - mean) ** 2 / mass), 1e-6)
    u = np.clip((values - mean) / spread, -4, 4)
    center = w @ u / mass
    u -= center
    intercept = w @ y / mass
    gram = u.T @ (w[:, None] * u)
    beta = np.linalg.solve(gram + np.eye(len(gram)) * mass * PENALTY, u.T @ (w * (y - intercept)))
    return dict(
        columns=list(columns),
        mean=mean.tolist(),
        scale=spread.tolist(),
        intercept=float(intercept - center @ beta),
        coef=beta.tolist(),
    )


def linear_predict(model, x):
    a = linear_features(x)[model["columns"]].to_numpy(float)
    a = np.clip((a - model["mean"]) / model["scale"], -4, 4)
    return model["intercept"] + a @ model["coef"]


def fields(frame):
    cols = sorted(c for c in frame if c.startswith(("x_", "r_", "m_", "z_")))
    if len(cols) == 0 or not frame.columns.is_unique:
        raise ValueError("Invalid schema")
    values = frame[cols]
    if not np.isfinite(values.to_numpy(float)).all():
        raise ValueError("Nonfinite predictors")
    return values


def fit(history, year):
    cutoff = f"{year - 1}-10-01"
    if history.empty or history.date.max() >= cutoff or not history.date.is_monotonic_increasing:
        raise ValueError("History contains calibration, evaluation or out-of-order dates")
    if not history.gross.isna().equals(history.reason.eq("unresolved")):
        raise ValueError("Unknown label")
    b = history[history.gross.notna()]
    x = fields(b)
    dates = b.date.to_numpy()
    duration = (np.datetime64(cutoff) - dates.astype("datetime64[D]")).astype(int)
    weights = np.exp2(-duration / 730) / np.sqrt(b.z_recent.to_numpy())
    y = (b.gross / (5 * b.z_pts)).to_numpy()
    if not (weights > 0).all() or not np.isfinite(y).all():
        raise ValueError("Invalid targets or weights")
    return dict(
        year=year,
        cutoff=cutoff,
        latest=b.date.max(),
        n=len(x),
        fields=list(x),
        trees=m7_ml.fit(x, y, weights, dates),
        linear=linear_fit(x, y, weights),
    )


def predict(model, signals):
    """Output signed LONG gross forecasts. No path outcomes are read."""
    if signals.date.min() < model["cutoff"] or signals.date.max() >= str(model["year"] + 1):
        raise ValueError("Prediction outside calibration and test dates")
    x = fields(signals)
    if model["fields"] != list(x):
        raise ValueError("Different predictors")
    size = 5 * x.z_pts.to_numpy()
    linear = linear_predict(model["linear"], x) * size
    trees = m7_ml.predict(model["trees"], x) * size
    out = signals[["date", "s", "trigger", "plan"]].copy()
    out["blend"] = (linear + trees) * 0.5
    out["linear"] = linear
    out["trees"] = trees
    return out


def apply_limits(scores, year):
    """Each candidate gets its own lagged dollar threshold, initialized on held-out months."""
    b = scores.copy()
    for name in NAMES:
        margin = b[name].abs().to_numpy() - COST
        b[name + "_limit"] = thresholds(b, margin)
    live = b[b.date >= str(year)].reset_index(drop=True)
    if live.isna().any().any():
        raise ValueError("Insufficient calibration")
    return live
