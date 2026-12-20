"""First-touch forecasts for bounded price progress and delayed dollars.

All predictors stop at the first visit. See docs/m15-learn-plan.md.
"""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m5_exits import TICK
from .m12_execution import HOLD
from .m13_signal import KEY

ID = [*KEY, "visit_s"]
INPUT = [
    *ID,
    "visit",
    "level",
    "excursion",
    "atr",
    "current_atr",
    "pivot_s",
    "g_pullback_size",
    "g_return_speed",
    "g_return_eff",
    "g_speed_change",
    "g_eff_change",
]
TERMS = [
    "const",
    "position",
    "width",
    "vol_change",
    "age",
    "pullback",
    "speed",
    "efficiency",
    "speed_change",
    "eff_change",
    "sin",
    "cos",
]
PENALTY = 1600.0
LOGIT_PENALTY = PENALTY / 4


def _geometry(rows):
    h, visit, pivot, d = rows[["excursion", "visit", "level", "d"]].to_numpy(float).T
    prices = np.asarray([h, visit, pivot])
    if (
        not np.isfinite(prices).all()
        or (prices <= 0).any()
        or (prices % TICK).any()
        or not np.isin(d, [-1, 1]).all()
    ):
        raise ValueError("Invalid direction, price or excursion")
    b = TICK * np.ceil(h / (2 * TICK))
    return b, d * (visit - pivot)


def initial_visits(timing):
    """Exclude retests and already-completed crossings using only current marks."""
    if not timing.columns.is_unique or not timing.stage.isin([1, 2]).all():
        raise ValueError("Invalid visit panel")
    first = timing.loc[timing.stage.eq(1)]
    if first.duplicated(list(KEY)).any() or not first.s.eq(first.visit_s).all():
        raise ValueError("Invalid initial visit")
    b, x = _geometry(first)
    return first.loc[abs(x) < b].sort_values(list(KEY), ignore_index=True)


def _design(rows, start, stop):
    """Make the same design for reflected high and low approaches."""
    if not rows.columns.is_unique or rows.duplicated(list(KEY)).any():
        raise ValueError("Duplicate column or visit")
    days = pd.to_datetime(rows.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    if np.isnat(days).any() or (days < start).any() or (days >= stop).any():
        raise ValueError("Visit outside the designated calendar window")
    b, x = _geometry(rows)
    s = rows.s.to_numpy(float)
    age = s - rows.pivot_s.to_numpy(float)
    if (
        not np.isfinite(rows[INPUT[1:]].to_numpy(float)).all()
        or not (rows.stage.eq(1) & rows.visit_s.eq(s)).all()
        or (abs(x) >= b).any()
        or (s >= 82800).any()
        or (s % 1).any()
        or (age % 1).any()
        or (age <= 0).any()
        or (age > s).any()
        or (rows[["atr", "current_atr", "g_pullback_size", "g_return_speed"]] <= 0).any().any()
        or not rows.g_return_eff.between(0, 1).all()
        or (rows[["g_speed_change", "g_eff_change"]].abs() > 1).any().any()
    ):
        raise ValueError("Expected an open stage 1 visit and valid approach measurements")
    phase = 2 * np.pi * s / 86400
    design = np.column_stack(
        (
            np.ones(len(rows)),
            x / b,
            np.log2(b / 2),
            np.log2(rows.current_atr / rows.atr),
            np.log2(age / 600),
            np.log2(rows.g_pullback_size / 4),
            np.log2(rows.g_return_speed),
            2 * rows.g_return_eff - 1,
            rows.g_speed_change,
            rows.g_eff_change,
            np.sin(phase),
            np.cos(phase),
        )
    )
    return days, np.clip(design, -4, 4), b, (b + x) / (2 * b)


def outcomes(rows):
    """Keep first passage, expiry and unobserved paths distinct.

    A known first hit can precede an interrupted entry or exit. A gap
    settlement can be priced even when bounded progress is unknown.
    """
    b, x = _geometry(rows)
    hit = rows.trigger.le(rows.s + HOLD)
    expiry = ~hit & rows.n_split_reason.eq("time")
    price = rows.mark.where(hit, rows.n_split.where(expiry))
    distance = rows.d * (price - rows.level)
    if (
        (abs(x) >= b).any()
        or not rows.stage.eq(1).all()
        or rows.trigger.le(rows.s).any()
        or not rows.trigger.isna().equals(rows.mark.isna())
        or (distance[hit].abs() < b[hit]).any()
    ):
        raise ValueError("Invalid initial visit or first crossing")
    q = ((b + distance) / (2 * b)).clip(0, 1)
    result = np.select(
        [hit & distance.gt(0), hit, expiry], ["break", "reject", "expiry"], default="unknown"
    )
    out = pd.DataFrame(
        dict(q_result=result, q=q, bound_gross=USD * (2 * b * q - b - x)), index=rows.index
    )
    for prefix in ("n", "z"):
        reason = rows[prefix + "_split_reason"]
        entry, split = rows[prefix + "_entry"], rows[prefix + "_split"]
        cancel = reason.eq("cancel")
        if (
            not reason.isin(["time", "gap", "cancel", "unresolved"]).all()
            or not cancel.equals(entry.isna())
            or not (cancel | reason.eq("unresolved")).equals(split.isna())
            or np.isinf(entry).any()
            or np.isinf(split).any()
        ):
            raise ValueError("Inconsistent early order outcome")
        out[prefix + "_gross"] = (USD * rows.d * (split - entry)).where(~cancel, 0.0)
    return out


def _fraction(p0, shift):
    """Logit offset with a stable inverse for both positive and negative shifts."""
    a = np.log(p0) + shift
    # A zero coefficient vector should produce an exact gross tie.
    return np.where(shift == 0, p0, np.exp(a - np.logaddexp(a, np.log1p(-p0))))


def _logistic(x, p0, y):
    """Newton steps on convex fractional cross-entropy plus a ridge penalty."""
    beta = np.zeros(x.shape[1])
    for _ in range(50):
        p = _fraction(p0, x @ beta)
        gradient = x.T @ (p - y) + LOGIT_PENALTY * beta
        if np.max(abs(gradient)) < 1e-8:
            return beta
        hessian = x.T @ ((p * (1 - p))[:, None] * x)
        beta -= np.linalg.solve(hessian + LOGIT_PENALTY * np.eye(len(beta)), gradient)
    raise ArithmeticError("Fractional logistic regression failed to converge")


def _ridge(x, y):
    return np.linalg.solve(x.T @ x + PENALTY * np.eye(x.shape[1]), x.T @ y)


def decision(d, gross):
    """Convert incoming-relative dollars to market side. Insufficient edge passes."""
    d = np.asarray(d)
    gross = np.asarray(gross, float)
    if gross.shape != d.shape or not np.isin(d, [-1, 1]).all() or not np.isfinite(gross).all():
        raise ValueError("Invalid direction or gross estimate")
    return np.where(abs(gross) > COST + 1e-12, d * np.sign(gross), 0).astype(int)


def fit_predict(train, test, *, year):
    """Fit on prior years. The current year's rows need only INPUT, no outcomes."""
    year = int(year)
    cutoff = np.datetime64(f"{year}-01-01")
    days, x, _, p0 = _design(train, np.datetime64("2020-01-01"), cutoff)
    _, live, b, ref = _design(test, cutoff, np.datetime64(f"{year + 1}-01-01"))
    q, bounded, gross = train[["q", "bound_gross", "n_gross"]].to_numpy(float).T
    known = np.isfinite(q)
    priced = train.n_split_reason.isin(["time", "gap"]).to_numpy()
    paired = known & priced
    if (
        not paired.any()
        or np.isinf(q).any()
        or (abs(q[known] - 0.5) > 0.5).any()
        or not np.isfinite(bounded[known]).all()
        or not np.isfinite(gross[priced]).all()
    ):
        raise ValueError("Expected valid earlier outcomes with at least one matched pair")

    # Only the response changes between these two diagnostic fits.
    pair = _ridge(x[paired], np.column_stack((bounded[paired], gross[paired])))
    coef = dict(
        hit=_logistic(x[known], p0[known], q[known]),
        direct=_ridge(x[priced], gross[priced]),
        paired_bound=pair[:, 0],
        paired_direct=pair[:, 1],
    )
    p = _fraction(ref, live @ coef["hit"])
    hit = 2 * USD * b * (p - ref)
    direct = live @ coef["direct"]
    scores = test[ID].assign(
        b=b,
        p0=ref,
        p_hit=p,
        hit_gross=hit,
        direct_gross=direct,
        hit_side=decision(test.d, hit),
        direct_side=decision(test.d, direct),
        paired_bound=live @ pair[:, 0],
        paired_direct=live @ pair[:, 1],
    )
    audit = dict(
        year=year,
        first=str(days.min()),
        latest=str(days.max()),
        n=len(train),
        n_bounded=int(known.sum()),
        n_direct=int(priced.sum()),
        n_paired=int(paired.sum()),
        terms=TERMS,
        penalty=PENALTY,
        logit_penalty=LOGIT_PENALTY,
        coef={k: v.tolist() for k, v in coef.items()},
        scored=len(scores),
        hit_approved=int(scores.hit_side.ne(0).sum()),
        direct_approved=int(scores.direct_side.ne(0).sum()),
    )
    return scores, audit


def forecasts(timing):
    """Score every interior first visit after the seed year in chronological order."""
    rows = initial_visits(timing)
    dated = rows.join(outcomes(rows))
    if not dated.date.str.startswith("2020-").any() or dated.date.lt("2020-01-01").any():
        raise ValueError("Expected a 2020 seed")
    evaluation = dated.loc[dated.date.ge("2021-01-01")]
    scores, fits = [], {}
    for year, test in evaluation.groupby(evaluation.date.str[:4]):
        train = dated.loc[dated.date.lt(year)]
        prediction, fits[year] = fit_predict(train, test[INPUT], year=year)
        scores.append(prediction)
    output = pd.concat(scores).loc[evaluation.index]
    return output.join(evaluation[["q_result", "q", "bound_gross", "n_gross", "z_gross"]]), fits
