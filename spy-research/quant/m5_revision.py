"""Ex-ante example weights. Do not condition the weight on later event arrivals."""

import numpy as np


def weights(frame, half_life, *, grid=False):
    if not len(frame) or half_life <= 0:
        raise ValueError("Nonempty examples and positive half-life required")
    dates = frame.date.to_numpy("datetime64[D]")
    s = frame.s.to_numpy(int)
    atr = frame["g_atr" if grid else "x_atr"].to_numpy(float)
    limit = np.where((dates < np.datetime64("2021-06-28")) & (s < 80100), 80100, 82800)
    long_ok = (3.5 * atr <= 20) & (limit - s >= 1845)
    if (
        np.isnat(dates).any()
        or not np.isfinite(atr).all()
        or (atr <= 0).any()
        or not frame.minutes.isin([10, 30]).all()
        or (2 * atr > 20).any()
        or ((s >= 80100) & (s < 81000) & (dates < np.datetime64("2021-06-28"))).any()
        or (limit - s < 645).any()
        or ((frame.minutes.to_numpy() == 30) & ~long_ok).any()
    ):
        raise ValueError("Ineligible or nonfinite geometry")
    width = np.where((s >= 55800) & (s < 79200), 1 / 6, 1 / 2) if grid else 0.5
    return (
        np.exp2((dates - dates.max()).astype(int) / half_life) * width / (1 + long_ok.astype(int))
    )
