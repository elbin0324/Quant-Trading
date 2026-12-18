"""Separate the scale and directional share of a move. No daily order limits in fitting."""

import numpy as np
import pandas as pd

from . import m8_options
from .m6c_engine import boundaries, thresholds
from .m7_account import IDENTITY
from .m7_learn import COST
from .m7_state import PLANS

BASE = ("clock", "trend", "reaction")
EXTRA = ("unsigned", "signed", "changes")
NAMES = BASE + EXTRA
PRIMARY = "reaction"
MASK = {"unsigned": "o_known", "signed": "o_known", "changes": "o_prev"}


def block(a, market=False, reaction=False):
    """Use a whitelist. Signed predictors point up in absolute market coordinates."""
    time = a.trigger
    q = {
        "pre": (time < 55800).astype(float),
        "morning": ((time >= 55800) & (time < 66600)).astype(float),
        "late": a.m_last_hour,
        "opening": a.m_open_hour,
        "distance": np.log(a.z_pts),
        "width": np.log(a.atr),
        "remaining": a.z_minutes,
    }
    for k in ("sin1", "cos1", "sin2", "cos2", "sin3", "cos3"):
        q[k] = a["m_" + k]
    if market:
        for sec in (60, 300, 1800, 5400):
            for name in ("es", "eff", "flow", "gap", "agree", "vwap"):
                q[name + str(sec)] = a["m_" + name + str(sec)]
        q.update(
            prior=a.m_from_prior,
            opening_move=a.m_from_open,
            first_hour_move=a.m_open_hour * a.m_es1800,
            late_drift=a.m_last_hour * a.m_from_prior,
            tech=a.m_nq300,
            small=a.m_rty300,
            surge=a.m_es300 * np.log1p(a.x_market_clock_vol),
        )
    if reaction:
        d = a.d
        follow = a.plan.isin(["break", "retest"])
        direction = np.where(follow, d, -d)
        strength = a.m_es1800
        room = (a.x_room - d * (a.trigger_mark - a.mark)).clip(lower=0)
        for plan in PLANS:
            flag = (a.plan == plan).astype(float)
            q[plan + "_side"] = flag * direction
            q[plan + "_trend"] = flag * strength
        q.update(
            impulse=d * a.r_move,
            final_move=d * a.r_move_15,
            efficiency=d * a.r_efficiency,
            recoil=d * a.r_recoil,
            penetration=d * a.r_through,
            duration=d * a.r_hold_seconds,
            dwell=direction * a.r_band_time,
            retests=direction * np.log1p(a.r_returns),
            wick=d * a.r_candle_wick,
            body=d * a.r_candle_body,
            close=d * a.r_candle_close,
            pressure=d * a.r_pressure,
            fast_pressure=d * a.r_pressure_15,
            absorption=d * a.r_absorption,
            volume=direction * np.log1p(a.x_market_clock_vol),
            churn=direction * a.r_reversals,
            drive=d * a.x_approach_eff,
            compression=direction * a.x_compression,
            ma=direction * a.x_has_ma,
            confluence=direction * a.x_strength,
            competition=direction * a.x_rival_strength,
            forward_space=d * follow * a.x_has_room * np.log1p(room / a.z_pts),
            no_obstacle_seen=d * follow * (1 - a.x_has_room),
            count=direction * np.log1p(a.x_mem_count),
            same=direction * np.log1p(a.x_mem_same),
            previous_volume=direction * a.x_mem_vol_change,
            previous_recovery=direction * a.x_mem_recovery_rate,
            previous_wick=direction * a.x_mem_mean_wick,
            previous_displacement=direction * a.x_mem_decay,
            opposing_trend=direction * np.maximum(-strength * direction, 0),
            aligned_trend=direction * np.maximum(strength * direction, 0),
            breadth=direction * np.sign(a.m_nq1800 * a.m_rty1800),
            fear=a.m_fear300,
            vix_trend=a.m_vix_z * strength,
            skew_pressure=a.m_skew_z * a.m_flow300,
            vvix_trend=a.m_vvix_z * strength,
            gap_risk=a.m_vxn_ratio_z * a.m_gap1800,
            breadth_risk=a.m_rvx_ratio_z * a.m_agree1800,
        )
    return pd.DataFrame(q, index=a.index, dtype=float)


def matrix(x):
    values = x.to_numpy(float)
    if not x.columns.is_unique or not np.isfinite(values).all():
        raise ValueError("Invalid features")
    return values


def transform(spec, x):
    if list(x.columns) != spec["fields"]:
        raise ValueError("Unexpected schema or order")
    return np.clip((matrix(x) - spec["mean"]) / spec["scale"], -4, 4) - spec["center"]


def signal(spec, x):
    return spec["intercept"] + transform(spec, x) @ spec["coef"]


def sigmoid(value):
    return 1 / (1 + np.exp(-np.clip(value, -35, 35)))


def estimate(x, y, w, *, offset=None, size=False):
    """Newton solve for a weighted penalized logit or log-link conditional mean."""
    a = matrix(x)
    if (
        not len(x)
        or not np.isfinite(y).all()
        or not np.isfinite(w).all()
        or w.min() < 0
        or w.sum() <= 0
    ):
        raise ValueError("Invalid sample")
    w = w / w.sum()
    mu = w @ a
    scale = np.sqrt(w @ ((a - mu) ** 2))
    scale = np.where(scale > 1e-8, scale, 1.0)
    z = np.clip((a - mu) / scale, -4, 4)
    center = w @ z
    z -= center
    overlay = offset is not None
    if not overlay:
        offset = np.zeros(len(y))
        z = np.column_stack([np.ones(len(z)), z])
    if not np.isfinite(offset).all():
        raise ValueError("Bad offset")
    penalty = np.full(z.shape[1], 0.10 if overlay else 0.05)
    if not overlay:
        penalty[0] = 0
    beta = np.zeros(len(penalty))
    for _ in range(30):
        eta = offset + z @ beta
        val = np.exp(np.clip(eta, -20, 20)) if size else sigmoid(eta)
        curv = val if size else val * (1 - val)
        grad = z.T @ (w * (val - y)) + penalty * beta
        hess = z.T @ ((w * curv)[:, None] * z) + np.diag(penalty)
        if max(abs(grad)) < 1e-10:
            break
        beta -= np.linalg.solve(hess, grad)
    else:
        raise ValueError("Unconverged fit")
    return dict(
        n=len(y),
        fields=list(x),
        mean=mu.tolist(),
        scale=scale.tolist(),
        center=center.tolist(),
        intercept=0.0 if overlay else float(beta[0]),
        coef=(beta if overlay else beta[1:]).tolist(),
    )


def apply_layer(spec, x, mask):
    result = np.zeros(len(x))
    if spec is not None and mask.any():
        result[mask] = signal(spec, x[mask])
    return result


def fit(a, opt, year):
    cutoff = f"{year - 1}-10-01"
    if (
        not a.index.equals(opt.index)
        or not a.date.is_monotonic_increasing
        or a.date.max() >= cutoff
        or not a.gross.isna().equals(a.reason.eq("unresolved"))
    ):
        raise ValueError("History or outcome alignment")
    valid = a.gross.notna()
    b, o = a[valid], opt[valid]
    age = (np.datetime64(cutoff) - b.date.to_numpy(dtype="datetime64[D]")).astype(int)
    y = (b.gross / (5 * b.z_pts)).to_numpy(float)
    w = np.exp2(-age / 730) / np.sqrt(b.z_recent.to_numpy())
    move = w * abs(y)
    up = (y > 0).astype(float)
    model = dict(
        year=year, cutoff=cutoff, latest=b.date.max(), n=len(b), unresolved=int((~valid).sum())
    )
    model["magnitude"] = estimate(block(b), abs(y), w, size=True)
    for key in BASE:
        x = block(b, key != "clock", key == "reaction")
        model[key] = estimate(x, up, move)
    eta = signal(model[PRIMARY], x)
    # Each option block learns a centered correction to the frozen parent fit.
    for name in EXTRA:
        mask = o[MASK[name]].to_numpy() == 1
        x = getattr(m8_options, name)(o)
        eligible = b.date[mask].nunique() >= 20 and move[mask].sum() > 0
        model[name] = (
            estimate(x[mask], up[mask], move[mask], offset=eta[mask]) if eligible else None
        )
        eta += apply_layer(model[name], x, mask)
    return model


def predict(model, a, opt):
    if (
        not a.index.equals(opt.index)
        or a.date.min() < model["cutoff"]
        or a.date.max() >= str(model["year"] + 1)
        or not a.date.is_monotonic_increasing
        or not a.plan.isin(PLANS).all()
    ):
        raise ValueError("Bad evaluation dates or features")
    out = a[IDENTITY].copy()
    out["pts"] = a.z_pts
    out["window"] = boundaries(a.trigger.to_numpy())
    out["cue"] = np.where(a.plan.isin(["break", "retest"]), a.d, -a.d)
    out["drift"] = np.sign(a.m_es1800)
    out["magnitude"] = np.exp(np.clip(signal(model["magnitude"], block(a)), -4, 1))
    for key in ("o_known", "o_prev", "o_zero", "o_week", "o_term"):
        out[key] = opt[key].astype(int)
    for k in NAMES:
        if k in BASE:
            eta = signal(model[k], block(a, k != "clock", k == PRIMARY))
        else:
            mask = opt[MASK[k]].to_numpy() == 1
            eta += apply_layer(model[k], getattr(m8_options, k)(opt), mask)
        out["q_" + k] = sigmoid(eta)
        out[k] = out.magnitude * (2 * out["q_" + k] - 1) * 5 * out.pts
    return out


def limits(pred, year):
    live = pred.date >= str(year)
    q = pred.copy()
    for name in NAMES:
        q[name + "_limit"] = thresholds(q, q[name].abs().to_numpy() - COST)
    if q[live].isna().any().any():
        raise ValueError("Insufficient history")
    return q[live].reset_index(drop=True)
