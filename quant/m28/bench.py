"""Causal structural trading benchmarks. Prices are references, not executable quotes."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .context import past, prices


def vwap(data):
    # Use closing trade as a robust minute proxy. Avoid labeling an isolated wick executable.
    c, v = data["bars"][:, :, 3:].transpose(2, 0, 1)
    cumv = np.cumsum(v, axis=1)
    return np.where(cumv > 0, np.cumsum(v * c, axis=1) / np.maximum(1.0, cumv), c)


def base_state(data):
    c = data["bars"][:, :, 3]
    o = data["bars"][:, 0, 0]
    v = data["bars"][:, :, 4]
    prev = data["prev"]
    hi, lo, width, sig = prices(data)
    avg = vwap(data)
    # Robust price differences, vol-scaled geometric distances.
    vol = np.cumsum(v, axis=1)
    past_vol = past(vol, 20, "median", minobs=15)
    activity = np.divide(vol, past_vol, out=np.ones_like(vol), where=past_vol > 0)
    ready = np.minimum.accumulate(data["valid"], axis=1)
    ready[:20] = False
    ready &= np.isfinite(prev)[:, None]
    return dict(
        c=c,
        o=o,
        prev=prev,
        upper=hi,
        lower=lo,
        width=width,
        sig=sig,
        vwap=avg,
        volume=activity,
        ready=ready,
    )


def bands(
    data,
    state=None,
    *,
    clock=30,
    option="channel",
    width=1.0,
    exit_policy="vwap",
    protective=0.55,
    direction=1.0,
    horizon=390,
    parts=1,
    extra=None,
):
    """Intraday volatility envelope. Check after each full grid interval.
    A channel trade requires escaping the larger of today's opening range references
    plus the trailing mean absolute move at the same minute. The two edges incorporate
    the overnight gap. Protect against reversals by checking VWAP at the same clock.
    """
    st = base_state(data) if state is None else state
    c = st["c"]
    avg = st["vwap"]
    hi = st["upper"] + (width - 1.0) * st["width"]
    lo = st["lower"] - (width - 1.0) * st["width"]
    ix = np.arange(390)
    grid = (ix + 1) % clock == 0
    times = (ix >= 29) & grid & (ix < 375)
    pos = (c > hi) & (c > avg)
    neg = (c < lo) & (c < avg)
    if option == "surge":
        pos &= st["volume"] >= 1
        neg &= st["volume"] >= 1
    elif option == "align":
        pos &= c[:, 29:30] > st["prev"][:, None]
        neg &= c[:, 29:30] < st["prev"][:, None]
    elif option == "return":
        pos = (c > avg) & (c > st["o"][:, None])
        neg = (c < avg) & (c < st["o"][:, None])
    elif option == "gap":
        pos = (c > avg) & (c > st["prev"][:, None])
        neg = (c < avg) & (c < st["prev"][:, None])
    elif option == "open":
        pos = c > st["o"][:, None]
        neg = c < st["o"][:, None]
        times &= ix == 29
    elif (
        option == "close"
        or option == "closeam"
        or option == "closealign"
        or option == "closeactive"
    ):
        # Use the 15:28 bar (available at 15:29) to wait a full minute before 15:30.
        times = ix == 358
        if option == "close":
            pos = c > st["prev"][:, None]
            neg = c < st["prev"][:, None]
        elif option == "closeam":
            pos = np.broadcast_to(c[:, 29:30] > st["prev"][:, None], c.shape)
            neg = np.broadcast_to(c[:, 29:30] < st["prev"][:, None], c.shape)
        else:
            pos &= c[:, 29:30] > st["prev"][:, None]
            neg &= c[:, 29:30] < st["prev"][:, None]
            if option == "closeactive":
                pos &= st["volume"] >= 1
                neg &= st["volume"] >= 1
    elif option == "rth":
        # Decision at 09:30:59. Benchmark fill 09:32, protected, flat at 15:59.
        pos = np.ones_like(c, dtype=bool)
        neg = np.zeros_like(c, dtype=bool)
        times = ix == 0
    elif option != "channel":
        raise ValueError(option)
    side = (pos.astype(int) - neg.astype(int)) * direction
    ok = st["ready"] & times & (side != 0.0)
    if extra is not None:
        ok &= extra
    d, t = np.where(ok)
    risk = (c[d, t] * np.maximum(0.001, protective * st["sig"][d])).clip(0.02, None)
    orders = pd.DataFrame(
        dict(day=d, t=t, side=side[d, t].astype(int), risk=risk, hold=horizon, parts=parts)
    )
    if parts > 1:
        orders["first"] = 0.75 * risk
        if parts == 3:
            orders["second"] = 1.5 * risk
    controls = {}
    if exit_policy in ("vwap", "trail", "ratchet", "touch"):
        threshold_long = np.maximum(avg, lo)
        threshold_short = np.minimum(avg, hi)
        controls.update(
            exit_long=(c < threshold_long) & grid, exit_short=(c > threshold_short) & grid
        )
        if exit_policy == "ratchet":
            controls.update(
                stop_long=np.where(grid, threshold_long, 0.0),
                stop_short=np.where(grid, threshold_short, 0.0),
            )
        if exit_policy == "trail":
            orders["trail"] = 0.9 * risk
            orders["activate"] = risk
        if exit_policy == "touch":
            controls.update(exit_long=(c < threshold_long), exit_short=(c > threshold_short))
    elif exit_policy == "inside":
        controls.update(exit_long=(c < hi) & grid, exit_short=(c > lo) & grid)
    elif exit_policy == "hold":
        pass
    else:
        raise ValueError(exit_policy)
    return orders, controls


# Explore through 2021, then freeze the restricted research family separately.
BENCH = {
    "band": {},
    "band_15": dict(clock=15),
    "band_stop": dict(exit_policy="ratchet"),
    "band_partial": dict(parts=3, exit_policy="trail"),
    "band_trail": dict(exit_policy="trail"),
    "band_touch": dict(exit_policy="touch"),
    "band_hold": dict(exit_policy="hold"),
    "band_reset": dict(exit_policy="inside"),
    "band_quiet": dict(width=1.5),
    "band_active": dict(option="surge"),
    "band_align": dict(option="align"),
    "intraday": dict(option="return"),
    "open_trend": dict(option="open", exit_policy="hold"),
    "close": dict(option="close", exit_policy="hold"),
    "closeam": dict(option="closeam", exit_policy="hold"),
    "closealign": dict(option="closealign", exit_policy="hold"),
    "closeactive": dict(option="closeactive", exit_policy="hold"),
    "market": dict(option="rth", exit_policy="hold"),
}
