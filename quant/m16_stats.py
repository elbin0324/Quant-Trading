"""Paired predictive and policy comparisons on V16 first visits before routing."""

import numpy as np

from .m2_sim import COST
from .m15_account import CASES

ARMS = ("geometry", "structure", "full")
HORIZONS = ("early", "wide")
FORECASTS = [
    f"{path}_{arm}_{key}"
    for path in HORIZONS
    for arm in ARMS
    for key in ("common", "direction", "side")
] + [arm + "_reject" for arm in ARMS]
WIDE = [
    f"wide_{p}_{side}_{k}"
    for p in ("n", "z")
    for side in ("follow", "fade")
    for k in ("gross", "reason")
]


def validate(a):
    if (
        not a.d.isin((-1, 1)).all()
        or not (a.hit_side.eq(0) | a.hit_side.eq(a.d)).all()
        or not a.q_result.isin(("reject", "break", "expiry", "unknown")).all()
        or not np.isfinite(a[FORECASTS + ["hit_gross", "direct_gross"]].to_numpy(float)).all()
    ):
        raise ValueError("Expected finite forecasts and the original incoming approvals")
    for arm in ARMS:
        if not a[arm + "_reject"].between(0, 1).all():
            raise ValueError("Invalid rejection probability")
        for path in HORIZONS:
            name = f"{path}_{arm}_"
            c, d = a[name + "common"], a[name + "direction"]
            if path == "early" and c.ne(0).any():
                raise ValueError("Early side payoffs must be opposites")
            expected = np.where(c + abs(d) > COST + 1e-12, a.d * np.sign(d), 0)
            if not np.array_equal(expected, a[name + "side"]):
                raise ValueError("Inconsistent cost gate or market direction")


def _comparisons(errors):
    """Score differences on identical events before sampling calendar months."""
    result = dict(errors)
    for arm, baseline in (("structure", "geometry"), ("full", "geometry"), ("full", "structure")):
        result[arm + "_vs_" + baseline] = errors[arm] - errors[baseline]
    for name in ("zero", "v15_direct", "v15_hit"):
        if name in errors:
            for arm in ("full", "geometry"):
                result[arm + "_vs_" + name] = errors[arm] - errors[name]
    return result


def _rejection(a, months, subset):
    known = subset & a.q_result.ne("unknown").to_numpy()
    y = a.q_result.eq("reject").to_numpy(float)
    forecast = {arm: a[arm + "_reject"].to_numpy() for arm in ARMS}
    errors = {arm: (x - y) ** 2 for arm, x in forecast.items()}
    return dict(
        unknown=int((subset & ~known).sum()),
        expiries=int((known & a.q_result.eq("expiry").to_numpy()).sum()),
        **months.means(
            known,
            rate=y,
            **{"p_" + k: v for k, v in forecast.items()},
            **_comparisons(errors),
        ),
    )


def _paths(a, path, prefix):
    if path == "early":
        follow = a[prefix + "_gross"].to_numpy(float)
        fade = -follow
        reasons = [a[prefix + "_split_reason"]] * 2
    else:
        sides = [f"wide_{prefix}_{s}_" for s in ("follow", "fade")]
        follow, fade = (a[s + "gross"].to_numpy(float) for s in sides)
        reasons = [a[s + "reason"] for s in sides]
    for gross, reason in zip((follow, fade), reasons, strict=True):
        if (
            np.isinf(gross).any()
            or not reason.isin(("cancel", "unresolved", "gap", "time", "stop", "target")).all()
            or not np.array_equal(np.isnan(gross), reason.eq("unresolved"))
            or np.any(gross[reason.eq("cancel")] != 0)
        ):
            raise ValueError("Inconsistent payoff or disposition")
    canceled = reasons[0].eq("cancel")
    if not canceled.equals(reasons[1].eq("cancel")):
        raise ValueError("Different entry states on the same visit")
    return follow, fade, canceled.to_numpy()


def _execution(a, months, path, prefix, fee):
    follow, fade, cancel = _paths(a, path, prefix)
    cost = fee * ~cancel
    paired = np.isfinite(follow) & np.isfinite(fade)
    common, direction = (follow + fade) / 2, (follow - fade) / 2
    # Half the sum of the two side-specific squared errors equals the sum of
    # squared errors for the common and directional components. Both matter.
    errors = {"zero": common**2 + direction**2}
    proposals = {}
    net = dict(follow=follow - cost, fade=fade - cost, long=common + a.d * direction - cost)
    if path == "early":
        for key in ("direct", "hit"):
            old = a[key + "_gross"].to_numpy()
            errors["v15_" + key] = (old - direction) ** 2
            net["v15_" + key] = np.sign(old) * direction - cost
    for arm in ARMS:
        name = f"{path}_{arm}_"
        c, d = (a[name + k].to_numpy(float) for k in ("common", "direction"))
        errors[arm] = (c - common) ** 2 + (d - direction) ** 2
        # Isolate direction by taking every forecast side. Exact ties have
        # the expected value of a paid coin toss on these same observations.
        net[arm] = common + np.sign(d) * direction - cost
        side = a[name + "side"].to_numpy()
        selected = side != 0
        # An unpriced opposite exit does not invalidate the chosen outcome.
        gross = np.where(d > 0, follow, fade)
        known = selected & np.isfinite(gross)
        values = months.means(known, gross=gross, forecast=c + abs(d), net=gross - cost)
        proposals[arm] = dict(
            n=int(selected.sum()),
            known=values.pop("n"),
            days=int(a.date[selected].nunique()),
            buy=int((side == 1).sum()),
            follow=int((selected & (d > 0)).sum()),
            canceled=int((selected & cancel).sum()),
            unresolved=int((selected & ~known).sum()),
            **values,
        )
    net.update(full_vs_follow=net["full"] - follow + cost)
    return dict(
        canceled=int(cancel.sum()),
        incomplete=int((~paired).sum()),
        mse=months.means(paired & ~cancel, **_comparisons(errors)),
        preferred=months.means(paired, **_comparisons(net)),
        approvals=proposals,
    )


def _veto(a, months, approved, prefix, fee):
    """Apply exactly one rejection comparison to frozen V15 incoming approvals."""
    gross, _, cancel = _paths(a, "early", prefix)
    net = gross - fee * ~cancel
    known = approved & np.isfinite(net)
    skip = (a.full_reject > a.geometry_reject + 1e-12).to_numpy()
    suppressed = known & skip
    keep = np.where(skip, 0.0, net)
    above = (a.early_full_common + a.early_full_direction > COST + 1e-12).to_numpy()
    avoided = float(-net[suppressed & (net < 0)].sum())
    lost = float(net[suppressed & (net > 0)].sum())

    def group(mask):
        # Later outcomes describe what was skipped. They never select a row.
        result = {}
        for label in ("reject", "break", "expiry", "unknown"):
            use = mask & a.q_result.eq(label).to_numpy()
            result[label] = dict(
                n=int(use.sum()),
                unresolved=int((use & ~known).sum()),
                net_sum=round(float(net[known & use].sum()), 2),
            )
        return dict(
            days=int(a.date[mask].nunique()),
            incoming_above_cost=int((mask & above).sum()),
            by_outcome=result,
            **months.means(mask & known, net=net),
        )

    means = months.means(known, baseline=net, retained=keep, delta=keep - net)
    if not np.isclose(avoided - lost, (keep - net)[known].sum(), atol=1e-7, rtol=0):
        raise ArithmeticError("Veto contributions do not reconcile")
    return dict(
        n=int(approved.sum()),
        known=means.pop("n"),
        unresolved=int((approved & ~known).sum()),
        canceled=int((approved & cancel).sum()),
        kept=int((approved & ~skip).sum()),
        vetoed=int((approved & skip).sum()),
        avoided_losses=round(avoided, 2),
        foregone_gains=round(lost, 2),
        delta_sum=round(avoided - lost, 2),
        keep=group(approved & ~skip),
        skip=group(approved & skip),
        **means,
    )


def diagnostics(a, months):
    """One calendar block, one common matrix of whole-month resamples."""
    approved = a.hit_side.ne(0).to_numpy()
    result = dict(
        n=len(a),
        rejection=dict(
            all=_rejection(a, months, np.ones(len(a), bool)),
            approved=_rejection(a, months, approved),
        ),
        veto={},
        early={},
        wide={},
    )
    for scenario, (prefix, cents, _) in CASES.items():
        for path in HORIZONS:
            result[path][scenario] = _execution(a, months, path, prefix, cents / 100)
        result["veto"][scenario] = _veto(a, months, approved, prefix, cents / 100)
    return result
