"""Fixed-clock paired errors and decision attribution before account routing."""

import numpy as np

from .m2_sim import COST
from .m17_learn import DESIGNS, ID, decision

CONTRASTS = (("breadth", "es"), ("es", "momentum"), ("breadth", "all"))
SCORES = [f"{name}_{k}" for name in DESIGNS for k in ("common", "direction", "side")]
PATHS = [
    f"{p}_{side}_{key}"
    for p in ("n", "z")
    for side in ("long", "short")
    for key in ("reason", "gross")
]


def validate(a):
    cash = a.cash.eq(1)
    if a.duplicated(ID).any() or not a.cash.isin([0, 1]).all() or not a.c_ok.isin([0, 1]).all():
        raise ValueError("Invalid session clock or coverage")
    for name in DESIGNS:
        active = cash if name != "all" else np.ones(len(a), bool)
        c, d, s = (a[name + "_" + k] for k in ("common", "direction", "side"))
        if (
            not np.array_equal(s[active], decision(c[active], d[active]))
            or s[~active].ne(0).any()
            or c[~active].notna().any()
            or d[~active].notna().any()
        ):
            raise ValueError("Invalid score or order outside model hours")
    fallback = cash & a.c_ok.eq(0)
    for term in ("common", "direction", "side"):
        if not np.array_equal(a["es_" + term][fallback], a["breadth_" + term][fallback]):
            raise ValueError("Missing coverage must use the unchanged ES prediction")
    for pre in ("n", "z"):
        for side in ("long", "short"):
            reason, gross = (a[f"{pre}_{side}_{k}"] for k in ("reason", "gross"))
            if (
                not reason.isin(("time", "gap", "stop", "unresolved", "cancel")).all()
                or not reason.eq("unresolved").equals(gross.isna())
                or np.isinf(gross).any()
                or gross[reason.eq("cancel")].ne(0).any()
            ):
                raise ValueError("Inconsistent price or disposition")
        if not a[pre + "_long_reason"].eq("cancel").equals(a[pre + "_short_reason"].eq("cancel")):
            raise ValueError("Different entry eligibility between sides")


def _mse(a, months, names, mask, common, direction):
    terms = {"zero": common**2 + direction**2}
    c_loss, d_loss = {}, {}
    for name in names:
        c_loss[name] = (a[name + "_common"].to_numpy() - common) ** 2
        d_loss[name] = (a[name + "_direction"].to_numpy() - direction) ** 2
        terms[name] = c_loss[name] + d_loss[name]
        terms[name + "_vs_zero"] = terms[name] - terms["zero"]
    for left, right in CONTRASTS:
        if left in names:
            key = left + "_vs_" + right
            terms[key] = terms[left] - terms[right]
            terms[key + "_common"] = c_loss[left] - c_loss[right]
            terms[key + "_direction"] = d_loss[left] - d_loss[right]
    return months.means(mask, **terms)


def _cashflow(side, long, short, cost):
    return np.where(side == 0, 0.0, np.where(side > 0, long, short) - cost)


def _sum(a, mask):
    return round(float(a[mask].sum()), 2)


def _approvals(a, months, name, long, short, cost, canceled, paired, net):
    c, d, side = (a[name + "_" + k].to_numpy() for k in ("common", "direction", "side"))
    active = side != 0
    known = active & np.isfinite(net)
    both = active & paired & ~canceled
    dependent = active & (abs(d) <= COST + 1e-12)
    stats = months.means(
        known, net=net, gross=net + cost, forecast=c + abs(d), forecast_net=c + abs(d) - COST
    )
    momentum = _cashflow(np.sign(a.es_return.to_numpy()), long, short, cost)
    attribution = months.means(
        both,
        common=(long + short) / 2,
        direction=side * (long - short) / 2,
        predicted_common=c,
        predicted_direction=abs(d),
        vs_long=net - long + cost,
        vs_momentum=net - momentum,
    )
    pts = a.pts.to_numpy()
    by_width = {}
    for label, rows in (
        ("minimum", pts == 4),
        ("interior", (pts > 4) & (pts < 20)),
        ("maximum", pts == 20),
    ):
        by_width[label] = dict(
            clocks=int(rows.sum()),
            selected=int((rows & active).sum()),
            **months.means(rows & known, net=net),
        )
    dates, indices = np.unique(a.date.to_numpy()[known], return_inverse=True)
    daily = np.bincount(indices, weights=net[known])
    return dict(
        n=int(active.sum()),
        known=stats.pop("n"),
        long=int((side > 0).sum()),
        canceled=int((active & canceled).sum()),
        unresolved=int((active & ~known).sum()),
        requires_common=int(dependent.sum()),
        dependent=months.means(dependent & both, net=net, common=(long + short) / 2),
        attribution=attribution,
        widths=by_width,
        known_days=len(dates),
        net_sum=_sum(net, known),
        without_best_two_active_dates=round(float(np.sort(daily)[:-2].sum()), 2),
        **stats,
    )


def _changes(a, months, paired, left, right, net):
    """Partition contributions over a single denominator, with a zero for abstention."""
    x, y = a[left + "_side"].to_numpy(), a[right + "_side"].to_numpy()
    delta = net[left] - net[right]
    parts = {
        "idle": (x == 0) & (y == 0),
        "same": (x == y) & (x != 0),
        "opposite": x * y == -1,
        "added": (x != 0) & (y == 0),
        "removed": (x == 0) & (y != 0),
    }
    groups = {}
    for label, rows in parts.items():
        mask = paired & rows
        groups[label] = dict(
            n=int(mask.sum()),
            left_sum=_sum(net[left], mask),
            right_sum=_sum(net[right], mask),
            delta_sum=_sum(delta, mask),
        )
    total = _sum(delta, paired)
    if sum(g["n"] for g in groups.values()) != paired.sum() or not np.isclose(
        sum(g["delta_sum"] for g in groups.values()), total, rtol=0, atol=1e-7
    ):
        raise ArithmeticError("Decision groups do not reconcile")
    return dict(
        groups=groups,
        changed_days=int(a.date[paired & (x != y)].nunique()),
        delta_sum=total,
        **months.means(paired, left=net[left], right=net[right], delta=delta),
    )


def diagnostics(a, months, prefix, fee, *, cash):
    """Run one execution scenario, keeping ordinary decisions unchanged."""
    names = tuple(DESIGNS) if cash else ("all",)
    long, short = (a[f"{prefix}_{k}_gross"].to_numpy(float) for k in ("long", "short"))
    paired = np.isfinite(long) & np.isfinite(short)
    canceled = a[prefix + "_long_reason"].eq("cancel").to_numpy()
    cost = fee * ~canceled
    common, direction = (long + short) / 2, (long - short) / 2
    errors = _mse(a, months, names, paired & ~canceled, common, direction)
    net = {name: _cashflow(a[name + "_side"].to_numpy(), long, short, cost) for name in names}
    approvals = {
        name: _approvals(a, months, name, long, short, cost, canceled, paired, net[name])
        for name in names
    }
    comparisons = {
        left + "_vs_" + right: _changes(a, months, paired, left, right, net)
        for left, right in CONTRASTS
        if left in names
    }
    return dict(
        n=len(a),
        canceled=int(canceled.sum()),
        incomplete=int((~paired).sum()),
        fallback=int(a.c_ok.eq(0).sum()) if cash else None,
        mse=errors,
        approvals=approvals,
        comparison=comparisons,
    )
