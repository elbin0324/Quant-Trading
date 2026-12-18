"""Model 9. Score a fixed side and compare exit payoffs on matched earlier signals."""

from math import log, sqrt
from statistics import NormalDist

import numpy as np
import pandas as pd

from .m2_sim import USD
from .m9_events import FAMILIES, PLANS
from .m9_exit import EXITS

Z = NormalDist().inv_cdf(1 - 0.05 / (len(FAMILIES) * (len(EXITS) - 1)))
MIN_DAYS, PRIOR_DAYS = 20, 60
HALF_LIFE, RIDGE = 730, 0.5
FLAGS = ("side", "sweep", "pre", "opening", "afternoon", "capped", *FAMILIES)
SLOPES = ("trend30", "efficiency")
REASONS = ("cancel", "unresolved", "stop", "target", "time", "gap", "trail", "stall")


def _check(a):
    if not a.columns.is_unique or not a.index.is_unique:
        raise ValueError("Duplicate input fields or rows")
    # A reversal within the original short watch retains its old 'reject' key.
    family_matches = (
        a.plan.eq(a.family)
        | (a.family.eq("rejection") & a.plan.isin(["sweep", "reject"]))
        | (a.family.eq("fail_break") & a.plan.eq("reject"))
    )
    if (
        not a.date.is_monotonic_increasing
        or not np.isfinite(a.trigger).all()
        or (a.date.eq(a.date.shift()) & a.trigger.diff().lt(0)).any()
        or not a.plan.isin(PLANS).all()
        or not a.family.isin(FAMILIES).all()
        or not family_matches.all()
        or not a.side.isin([-1, 1]).all()
        or not a.side.eq(np.where(a.family.isin(["rejection", "fail_break"]), -a.d, a.d)).all()
        or not a.struct_capped.isin([0, 1]).all()
        or not (a[["z_pts", "struct_pts", "atr", "z_recent"]] > 0).all().all()
    ):
        raise ValueError("Invalid trigger order, setup, side or scale")


def _fields(a, full):
    """Whitelist observations available by submission. Signed moves favor the chosen side."""
    q = dict(
        side=a.side,
        sweep=a.plan.eq("sweep"),
        pre=a.trigger < 55800,
        opening=a.trigger.between(55800, 59400, inclusive="left"),
        afternoon=a.trigger >= 66600,
        remaining=a.z_minutes,
        distance=np.log(a.z_pts),
        volatility=np.log(a.atr),
    )
    for family in FAMILIES:
        q[family] = a.family.eq(family)
    if full:
        # m_* uses market direction, r_* uses the incoming approach d.
        align = a.side * a.d
        q.update(
            stop_ratio=np.log(a.struct_pts / a.z_pts),
            capped=a.struct_capped,
            trend5=a.side * a.m_es300,
            trend30=a.side * a.m_es1800,
            peer_gap=a.side * a.m_gap1800,
            flow=a.side * a.m_flow300,
            activity=np.log1p(a.x_market_clock_vol),
            strength=a.x_strength,
            visits=np.log1p(a.x_mem_count),
            recovery=a.x_mem_recovery_rate,
            approach=align * a.x_approach_eff,
            move=align * a.r_move,
            recent=align * a.r_move_15,
            efficiency=align * a.r_efficiency,
            close=align * a.r_candle_close,
            pressure=align * a.r_pressure,
            hold=align * np.sign(a.r_hold_seconds) * np.log1p(abs(a.r_hold_seconds)),
            adverse=np.where(align == 1, a.r_recoil, a.r_through),
            elapsed=np.log1p(a.r_seconds),
            occupancy=a.r_band_time,
            returns=np.log1p(a.r_returns),
            parent_age=np.log1p(a.r_parent_age),
            parent_move=np.where(a.family.eq("retest"), 1, -1) * a.r_parent_excursion,
        )
    return pd.DataFrame(q, index=a.index, dtype=float)


def _design(a, full, *, weights=None, spec=None):
    """Scale once per training panel. Do not amplify an indicator for a rare setup."""
    x = _fields(a, full)
    values = x.to_numpy()
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite trigger predictors")
    terms = ["intercept", *x]
    if full:
        terms += [f"{k}_{s}" for k in FAMILIES for s in SLOPES]
    if spec is None:
        w = weights / weights.sum()
        mean = w @ values
        scale = np.sqrt(w @ ((values - mean) ** 2))
        scale[x.columns.isin(FLAGS) | (scale < 1e-8)] = 1
        spec = dict(terms=terms, mean=mean.tolist(), scale=scale.tolist())
    elif spec["terms"] != terms:
        raise ValueError("Different predictors")
    z = np.clip((values - spec["mean"]) / spec["scale"], -4, 4)
    parts = [np.ones(len(x)), z]
    if full:
        slopes = z[:, x.columns.get_indexer(SLOPES)]
        parts.extend(x[[k]].to_numpy() * slopes for k in FAMILIES)
    return spec, np.column_stack(parts)


def _link(eta, binary):
    if binary:
        return 1 / (1 + np.exp(-np.clip(eta, -35, 35)))
    return np.exp(np.clip(eta, -20, 20))


def _estimate(x, y, weights, binary=False):
    """Penalized logit or log-link mean. Leave the intercept unpenalized."""
    beta = np.zeros(x.shape[1])
    if not len(y) or y.max() == y.min():
        return dict(n=len(y), constant=float(y[0]) if len(y) else 0.0, coef=beta.tolist())
    w = weights / weights.sum()
    mean = float(w @ y)
    beta[0] = log(mean / (1 - mean) if binary else mean)
    # Match the relative strength of shrinkage across links and payoff scales.
    penalty = np.full(len(beta), RIDGE * (mean * (1 - mean) if binary else mean))
    penalty[0] = 0
    for _ in range(40):
        fitted = _link(x @ beta, binary)
        grad = x.T @ (w * (fitted - y)) + penalty * beta
        if np.max(abs(grad)) < 1e-10:
            return dict(n=len(y), constant=None, coef=beta.tolist())
        curvature = fitted * (1 - fitted) if binary else fitted
        hess = x.T @ ((w * curvature)[:, None] * x) + np.diag(penalty)
        step = np.linalg.solve(hess, grad)
        beta -= step / max(1.0, np.max(abs(x @ step)) / 2)
    raise ArithmeticError("Unconverged payoff model")


def _payoff(x, y, w):
    good = y > 0
    return dict(
        p=_estimate(x, good.astype(float), w, binary=True),
        win=_estimate(x[good], y[good], w[good]),
        loss=_estimate(x[~good], -y[~good], w[~good]),
    )


def _paired(delta, weights, dates):
    """Cluster normalized paired differences by session and shrink the lower bound."""
    if not len(delta):
        return dict(n=0, days=0, effective_days=0.0, mean=None, se=None, gain=0.0)
    w = weights / weights.sum()
    mean = float(w @ delta)
    ids, days = pd.factorize(dates)
    mass = np.bincount(ids, weights=w)
    residual = np.bincount(ids, weights=w * (delta - mean))
    effective = float(1 / (mass @ mass))
    count = len(days)
    se = sqrt(count / (count - 1) * (residual @ residual)) if count > 1 else None
    gain = 0.0
    if count >= MIN_DAYS:
        gain = effective / (effective + PRIOR_DAYS) * (mean - Z * se)
    return dict(n=len(w), days=count, effective_days=effective, mean=mean, se=se, gain=gain)


def _sample(a, outcomes):
    if set(outcomes) != set(EXITS):
        raise ValueError("Expected the full exit menu")
    base = outcomes["base"]
    cancelled = base.reason.eq("cancel")
    unresolved = np.zeros(len(a), dtype=bool)
    for b in outcomes.values():
        if (
            not b.index.equals(a.index)
            or not b.columns.is_unique
            or not b.reason.isin(REASONS).all()
            or not b.gross.isna().equals(b.reason.eq("unresolved"))
            or not b.reason.eq("cancel").equals(cancelled)
            or b.gross[cancelled].ne(0).any()
            or np.isinf(b.gross).any()
            or any(
                k not in b or not b[k].equals(base[k]) for k in ("entry", "entry_s") if k in base
            )
        ):
            raise ValueError("Unmatched or invalid exit paths")
        unresolved |= b.reason.eq("unresolved").to_numpy()
    keep = ~cancelled & ~unresolved
    if not keep.any():
        raise ValueError("No common resolved fills")
    return keep, int(cancelled.sum()), int(unresolved.sum())


def fit(a, outcomes):
    """Fit through September of the last input year. Q4 belongs to calibration."""
    if a.empty:
        raise ValueError("Empty history")
    _check(a)
    latest = str(a.date.iloc[-1])
    cutoff = latest[:4] + "-10-01"
    if latest >= cutoff:
        raise ValueError("History includes calibration dates")
    keep, cancelled, unresolved = _sample(a, outcomes)
    b = a[keep]
    age = (np.datetime64(cutoff) - b.date.to_numpy("datetime64[D]")).astype(int)
    w = np.exp2(-age / HALF_LIFE) / np.sqrt(b.z_recent.to_numpy(float))
    if not np.isfinite(w).all() or not (w > 0).all():
        raise ValueError("Invalid weights")
    unit = USD * b.z_pts.to_numpy(float)
    y = {k: outcomes[k].gross[keep].to_numpy(float) / unit for k in EXITS}
    simple, x = _design(b, False, weights=w)
    models = {"simple": _payoff(x, y["base"], w)}
    full, x = _design(b, True, weights=w)
    paired = {}
    masks = {family: b.family.eq(family).to_numpy() for family in FAMILIES}
    dates = b.date.to_numpy()
    for name in EXITS:
        models[name] = _payoff(x, y[name], w)
        if name != "base":
            delta = y[name] - y["base"]
            paired[name] = {
                family: _paired(delta[mask], w[mask], dates[mask]) for family, mask in masks.items()
            }
    return dict(
        year=int(latest[:4]) + 1,
        cutoff=cutoff,
        latest=latest,
        n=len(b),
        input_n=len(a),
        cancelled=cancelled,
        unresolved=unresolved,
        exits=list(EXITS),
        simple=simple,
        full=full,
        models=models,
        z=Z,
        paired=paired,
    )


def _value(model, x, binary=False):
    if model["constant"] is not None:
        return np.full(len(x), model["constant"])
    return _link(x @ model["coef"], binary)


def predict(model, a):
    """Return same-index, pre-cost dollars for the fixed side. Never inspect fill labels."""
    _check(a)
    if (
        model["exits"] != list(EXITS)
        or (a.date < model["cutoff"]).any()
        or (a.date >= str(model["year"] + 1)).any()
    ):
        raise ValueError("Unexpected exits or prediction dates")
    _, full = _design(a, True, spec=model["full"])
    _, simple = _design(a, False, spec=model["simple"])
    unit = USD * a.z_pts.to_numpy(float)
    out = {}
    for name in (*EXITS, "simple"):
        x = simple if name == "simple" else full
        fits = model["models"][name]
        p = _value(fits["p"], x, binary=True)
        win = unit * _value(fits["win"], x)
        loss = unit * _value(fits["loss"], x)
        ev = p * win - (1 - p) * loss
        gain = np.zeros(len(a))
        score = ev
        if name not in ("base", "simple"):
            by_family = {k: v["gain"] for k, v in model["paired"][name].items()}
            gain = unit * a.family.map(by_family).to_numpy(float)
            base = out["ev_base"]
            score = base + np.minimum(gain, ev - base)
        out["p_" + name] = p
        out["win_" + name] = win
        out["loss_" + name] = loss
        out["ev_" + name] = ev
        out["gain_" + name] = gain
        out["score_" + name] = score
    result = pd.DataFrame(out, index=a.index)
    if not np.isfinite(result.to_numpy()).all():
        raise ValueError("Nonfinite forecast")
    return result
