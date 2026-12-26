"""Learn the gross directional difference between following and fading an ES reaction."""

import numpy as np

from .m2_sim import USD

VERSION = "m5-structure-1"
HORIZONS = (10, 30)
FEATURES = (
    "atr",
    "sweep",
    "failed_break",
    "strength",
    "prior_level",
    "opening_level",
    "value_level",
    "wall_level",
    "mem_count",
    "mem_latest_same",
    "mem_final",
    "mem_recovery_rate",
    "in_rival",
    "has_room",
    "room",
    "band",
    "extension",
    "approach_age",
    "approach_speed",
    "approach_eff",
    "approach_vol_known",
    "approach_vol",
    "reaction_eff",
    "reaction_vol_known",
    "reaction_vol",
    "reaction_pace",
    "touch_age",
    "dwell",
    "compression",
    "ctx_es_move_900",
    "ctx_nq_residual_60",
    "ctx_rty_residual_60",
    "flow_net5",
    "market_opening_rel",
    "ctx_es_rv_300",
    "ctx_es_rv_ratio",
    "market_clock_range",
)


def _inputs(x):
    """Generate a fixed, reflection-symmetric basis in the detector's direction."""
    s, side, minutes, pts = (x[name].to_numpy(float) for name in ("s", "side", "minutes", "pts"))
    a = {name: x["x_" + name].to_numpy(float) for name in FEATURES}
    if (
        not np.isfinite([s, side, minutes, pts, *a.values()]).all()
        or not np.isin(side, (-1, 1)).all()
        or not np.isin(minutes, HORIZONS).all()
        or not x.family.isin(("break", "retest", "reject")).all()
        or np.any((pts <= 0) | (a["atr"] <= 0) | (s < 0) | (s >= 82800) | (s % 1 != 0))
    ):
        raise ValueError("Invalid Model 5 reaction or risk geometry")

    # Recover the detector-aligned move from 15 minutes ago to the *start*
    # of the approach by subtracting both the approach and the subsequent move.
    accepted = (x.family.to_numpy() != "reject").astype(float)
    attack = 2 * accepted - 1
    before = 900 - a["touch_age"] - a["approach_age"]
    approach = attack * a["approach_speed"] * a["approach_age"] / 60
    after = a["extension"] + accepted * a["band"]
    move = a["ctx_es_move_900"] - approach - after
    trend = (before >= 60) * np.tanh(move / np.sqrt(np.maximum(1, before / 60)))

    # Past outcomes are signed by the old approach. Rotate them to today's
    # confirmed side, including visits from the other direction.
    seen = a["mem_count"] > 0
    previous = seen * attack * (2 * a["mem_latest_same"] - 1) * np.tanh(a["mem_final"] / 2)
    defended = seen * a["mem_recovery_rate"]
    anchored = np.maximum.reduce(
        [a[k] for k in ("prior_level", "opening_level", "value_level", "wall_level")]
    )
    crowded = np.maximum(a["in_rival"], a["has_room"] * np.exp(-a["room"] / pts))
    incoming = a["approach_eff"]
    response = a["reaction_eff"]
    effort = a["approach_vol_known"] * (a["approach_vol"] - incoming)
    impact = a["reaction_vol_known"] * (response - a["reaction_vol"])
    pace = a["reaction_pace"]
    activity = np.where(pace > 0, (pace - 1) / (1 + pace), 0)
    compression = np.tanh(1 - a["compression"])
    peers = -np.tanh((a["ctx_nq_residual_60"] + a["ctx_rty_residual_60"]) / 2)
    opening = a["market_opening_rel"]
    cash = ((s >= 55800) & (s < 79200)).astype(float)
    early, late = cash * (s < 59400), cash * (s >= 75600)

    direction = dict(
        acceptance=attack,
        retest=(x.family.to_numpy() == "retest"),
        sweep=a["sweep"],
        failed_break=a["failed_break"],
        anchored=anchored,
        strength=np.tanh((a["strength"] - 4) / 3),
        tests=np.tanh(a["mem_count"] / 2),
        previous=previous,
        defended=defended,
        crowded=crowded,
        incoming=incoming,
        speed=np.tanh(a["approach_speed"] / 3),
        response=response,
        effort=effort,
        impact=impact,
        activity=activity,
        dwell=a["dwell"] / np.maximum(1, a["touch_age"]),
        extension=np.tanh(a["extension"] - 1),
        compression=compression,
        trend=trend,
        opening=opening,
        peers=peers,
        flow=np.tanh(5 * a["flow_net5"]),
        cash=cash,
        early=early,
        late=late,
        acceptance_anchor=attack * anchored,
        acceptance_defense=attack * defended,
        acceptance_incoming=attack * incoming,
        acceptance_effort=attack * effort,
        acceptance_compression=attack * compression,
        acceptance_trend=attack * trend,
        acceptance_opening=attack * opening,
        response_crowding=response * crowded,
        impact_activity=impact * activity,
        response_previous=response * previous,
    )
    # The movement model cannot set the sign. Its inputs describe scale alone.
    magnitude = dict(
        sigma_over_stop=a["atr"] * np.sqrt(np.pi * minutes / 8) / pts,
        rv=np.tanh(a["ctx_es_rv_300"] / 2),
        acceleration=np.tanh(a["ctx_es_rv_ratio"] - 1),
        clock_range=np.tanh(a["market_clock_range"] / 2),
        cash=cash,
        early=early,
        late=late,
        longer=minutes == 30,
    )
    return side, minutes, USD * pts, direction, magnitude


def _weights(x):
    """One unit per occupied half-hour divided across times, then horizons."""
    dates = x.date.to_numpy("datetime64[D]")
    if np.isnat(dates).any():
        raise ValueError("Missing training date")
    age = (dates.max() - dates).astype(int)
    copies = x.groupby(["date", "s"]).s.transform("size").to_numpy()
    times = x.groupby(["date", x.s // 1800]).s.transform("nunique").to_numpy()
    return np.exp2(-age / 365) / (copies * times)


def _design(columns, params, *, weight=None, contrast=None):
    """Freeze preprocessing in the fit. All rows are scored independently."""
    raw = np.column_stack(list(columns.values()))
    if weight is not None:
        mean = np.average(raw, weights=weight, axis=0)
        sd = np.sqrt(np.average((raw - mean) ** 2, weights=weight, axis=0))
        params.update(names=list(columns), mean=mean.tolist(), sd=np.maximum(0.2, sd).tolist())
    if params["names"] != list(columns):
        raise ValueError("Unexpected Model 5 structure features")
    z = np.clip((raw - params["mean"]) / params["sd"], -3, 3)
    shared = np.column_stack((np.ones(len(z)), z))
    if contrast is None:
        return shared
    return np.column_stack((shared, contrast[:, None] * shared))


def _solve(design, target, weight, *, logistic):
    """L2-penalized logistic or quasi-Poisson fit via damped Newton steps."""
    penalty = 400.0 if logistic else 64.0
    coef = np.zeros(design.shape[1])
    ridge = penalty * np.eye(len(coef))
    for _ in range(40):
        eta = design @ coef
        if logistic:
            mu = 0.5 + 0.5 * np.tanh(eta / 2)
            curvature = mu * (1 - mu)
        else:
            mu = 0.75 * np.exp(eta)
            curvature = mu
        gradient = design.T @ (weight * (mu - target)) + penalty * coef
        hessian = design.T @ ((weight * curvature)[:, None] * design) + ridge
        step = np.linalg.solve(hessian, gradient)
        largest = np.max(np.abs(design @ step))
        coef -= step / max(1.0, largest)
        if largest < 1e-9:
            return coef.tolist()
    raise ArithmeticError("Model 5 structure regression did not converge")


def fit(x, y, *, weights=None):
    """Fit resolved gross USD pairs, optionally replacing the entire base weight vector."""
    if x.empty or not x.index.equals(y.index):
        raise ValueError("Expected aligned nonempty feature and payoff rows")
    long, short = y["long"].to_numpy(float), y["short"].to_numpy(float)
    if not np.isfinite([long, short]).all():
        raise ValueError("Both sides must have resolved gross payoffs")
    side, minutes, risk, direction, magnitude = _inputs(x)
    if weights is None:
        weight = _weights(x)
    elif (
        not isinstance(weights, np.ndarray)
        or weights.shape != (len(x),)
        or weights.dtype.kind not in "iuf"
        or not np.isfinite(weights).all()
        or np.any(weights <= 0)
    ):
        raise ValueError("Expected one finite positive weight per training row")
    else:
        weight = weights.astype(float, copy=False)
    follow = side * (long - short) / (2 * risk)
    common = (long + short) / 2
    joint = bool(np.any(minutes == 10) and np.any(minutes == 30))
    contrast = np.where(minutes == 30, 0.5, -0.5) if joint else None
    sign, size = {}, {}
    z = _design(direction, sign, weight=weight, contrast=contrast)
    sign["coef"] = _solve(z, follow > 0, weight * np.abs(follow), logistic=True)
    z = _design(magnitude, size, weight=weight)
    size["coef"] = _solve(z, np.abs(follow), weight, logistic=False)
    offsets = {}
    for horizon in HORIZONS:
        w = weight * (minutes == horizon)
        offsets[str(horizon)] = min(0.0, float(w @ common / (2500 + w.sum())))
    return dict(
        version=VERSION,
        trained_through=str(x.date.max()),
        n_train=len(x),
        joint=joint,
        sign=sign,
        size=size,
        common=offsets,
    )


def predict(model, x):
    """Return gross USD columns D, C. Long is C + D and short is C - D."""
    if model["version"] != VERSION:
        raise ValueError("Unknown Model 5 structure version")
    side, minutes, risk, direction, magnitude = _inputs(x)
    contrast = np.where(minutes == 30, 0.5, -0.5) if model["joint"] else None
    sign, size = model["sign"], model["size"]
    log_odds = _design(direction, sign, contrast=contrast) @ sign["coef"]
    absolute = 0.75 * np.exp(_design(magnitude, size) @ size["coef"])
    difference = side * risk * absolute * np.tanh(log_odds / 2)
    offsets = model["common"]
    common = np.where(minutes == 30, offsets["30"], offsets["10"])
    return np.column_stack((difference, common))
