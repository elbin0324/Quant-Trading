"""Dollar attribution on V21's preferred sides before capital and occupancy limits."""

import numpy as np
import pandas as pd

from .m2_sim import COST
from .m21_paths import DELAYS, FEES, KEY

ID = ["date", "s"]
FIELDS = [
    "entry",
    "entry_gap",
    "static_gap",
    "trail_gap",
    "static_gross",
    "static_net",
    "trail_net",
]


def _aligned(events, paths, scores):
    flags = [f"{tag}_{side}_trail" for tag in ("n", "z") for side in ("long", "short")]
    a = (
        events[[*ID, "d", "mark", "r"]]
        .merge(
            scores[[*ID, "full_common", "full_direction", "full_side", *flags]],
            on=ID,
            validate="1:1",
        )
        .sort_values(ID, ignore_index=True)
    )
    if (
        a.empty
        or len(a) != len(events)
        or len(a) != len(scores)
        or len(paths) != 4 * len(a)
        or a.date.lt("2021-01-01").any()
        or not a.d.isin([-1, 1]).all()
        or not a[flags].isin([0, 1]).all().all()
        or not np.isfinite(a[["full_common", "full_direction", "mark", "r"]]).all().all()
    ):
        raise ValueError("Expected matching evaluation visits, forecasts and four path keys")
    a["q"] = a.d * np.sign(a.full_direction)
    a["forecast"] = a.full_common + abs(a.full_direction)
    if not a.full_side.eq(a.q.where(a.forecast > COST + 1e-12, 0)).all():
        raise ValueError("Preferred side or entry hurdle does not reconcile")
    p = paths[[*KEY, *FIELDS]].set_index(KEY, verify_integrity=True)
    return a, p


def _scenario(a, p, delay):
    """Compute shared payoff and side advantage on the two static exits."""

    def leg(side):
        keys = pd.MultiIndex.from_frame(a[ID].assign(side=side, delay=delay))
        if not keys.isin(p.index).all():
            raise ValueError("Path key does not match a visit")
        view = p.reindex(keys).reset_index(drop=True)
        if (
            not view[["entry_gap", "static_gap", "trail_gap"]].isin([False, True]).all().all()
            or not np.array_equal(view.static_gross - FEES[delay], view.static_net, equal_nan=True)
            or np.isinf(view[["entry", "static_gross", "trail_net"]].to_numpy(float)).any()
        ):
            raise ValueError("Invalid interruption flag, price or cost")
        return view

    long, short = leg(1), leg(-1)
    if not long.entry.equals(short.entry):
        raise ValueError("Ordinary and opposite sides must share a fill mark")
    tag = "n" if delay == 6 else "z"
    trail = np.where(a.q > 0, a[tag + "_long_trail"], a[tag + "_short_trail"]).astype(bool)
    preferred = long.where(a.q > 0, short)
    common = (long.static_gross + short.static_gross) / 200
    signed = (long.static_gross - short.static_gross) / 200
    gain = (preferred.trail_net - preferred.static_net).where(trail, 0) / 100
    gap = (
        long.entry_gap
        | short.entry_gap
        | long.static_gap
        | short.static_gap
        | (trail & preferred.trail_gap)
    )
    observed = long.entry.notna() & common.notna() & gain.notna()
    return pd.DataFrame(
        dict(
            paired=observed,
            gap=gap.astype(bool),
            lag=a.q * (long.entry - a.mark) * 1.25,
            common=common,
            signed=signed,
            switched=trail,
            uplift=gain,
            net=preferred.trail_net.where(trail, preferred.static_net) / 100,
        )
    )


def _summary(a, rows, use, delay):
    """Drift is the contribution of the observed long/short mix held constant."""
    q, b = a.q[use], rows[use]
    cost = FEES[delay] / 100
    fields = ["lag", "common", "direction", "drift", "timing", "gross", "uplift", "net"]
    out = dict(n=len(b), switches=int(b.switched.sum()), cost=cost)
    if b.empty:
        return {**out, **dict.fromkeys(fields)}
    direction = q * b.signed
    drift = q.mean() * b.signed.mean()
    gross = direction + b.common
    np.testing.assert_allclose(gross + b.uplift - cost, b.net, rtol=0, atol=1e-9)
    out.update(
        lag=float(b.lag.mean()),
        common=float(b.common.mean()),
        direction=float(direction.mean()),
        drift=float(drift),
        timing=float(direction.mean() - drift),
        gross=float(gross.mean()),
        uplift=float(b.uplift.mean()),
        net=float(b.net.mean()),
    )
    return out


def explain(events, paths, scores):
    """Compare identical clocks under both delays without approving any extra trades."""
    a, p = _aligned(events, paths, scores)
    rows = {delay: _scenario(a, p, delay) for delay in DELAYS}
    paired = rows[6].paired & rows[12].paired
    gap = rows[6].gap | rows[12].gap
    tie = a.q.eq(0)
    groups = dict(
        tie=tie,
        nonpositive=~tie & a.forecast.le(0),
        positive=~tie & a.forecast.gt(0) & a.full_side.eq(0),
        approved=a.full_side.ne(0),
    )
    bands = {}
    for name, group in groups.items():
        mask = group & paired
        clean = mask & ~gap
        band = dict(
            n=int(group.sum()),
            dates=int(a.date[group].nunique()),
            predicted_gross=float(a.forecast[group].mean()) if group.any() else None,
            mean_ticks=float(a.r[group].mean()) if group.any() else None,
        )
        if name != "tie":
            band.update(
                paired=int(mask.sum()),
                missing=int((group & ~paired).sum()),
                gaps=int((mask & gap).sum()),
                clean=int(clean.sum()),
                long=int((mask & a.q.gt(0)).sum()),
                follow=int((mask & a.full_direction.gt(0)).sum()),
                continuous={},
            )
            for delay, state in rows.items():
                band[str(delay)] = _summary(a, state, mask, delay)
                band["continuous"][str(delay)] = _summary(a, state, clean, delay)
        bands[name] = band
    return dict(n=len(a), bands=bands)
