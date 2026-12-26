"""Measure time and volume spent beyond a previously fixed price distribution."""

from dataclasses import replace

import numpy as np

N_REF, N_OBSERVE = 30, 10


def tails(price, weight):
    """Weighted lower and upper tail prices with symmetric tie handling."""
    ix = price.argsort(axis=-1)
    sorted_price = np.take_along_axis(price, ix, -1)
    sorted_weight = np.take_along_axis(weight, ix, -1)
    total = sorted_weight.sum(axis=-1, keepdims=True)

    def edge(p, w):
        clock = np.cumsum(w, axis=-1)
        j = np.argmax(clock >= 0.2 * total, axis=-1)
        return np.take_along_axis(p, j[..., None], -1)

    return edge(sorted_price, sorted_weight), edge(
        sorted_price[..., ::-1], sorted_weight[..., ::-1]
    )


def record(data, panel):
    """Compute a signed acceptance measure and an opposite failed-attempt measure.

    Minute log is never scanned past its decision bar. All comparisons share the
    same frozen 30-minute range, and include ten subsequent completed bars.
    """
    size = panel.risk.shape
    out = {
        k: np.zeros(size, dtype=np.float32)
        for k in ("accepted", "failed", "time_accepted", "time_failed", "floor", "ceiling")
    }
    t = panel.times
    clocks = np.flatnonzero(t >= N_REF + N_OBSERVE - 1)
    ref = t[clocks, None] - np.arange(N_OBSERVE + N_REF - 1, N_OBSERVE - 1, -1)
    window = t[clocks, None] - np.arange(N_OBSERVE - 1, -1, -1)
    for start in range(0, len(panel.dates), 128):
        rows = slice(start, start + 128)
        b = data["bars"][rows]
        p = (b[:, :, 0] + b[:, :, 3]) * 0.5
        sample = p[:, ref]
        mid = p[:, window]
        close = b[:, window, 3]
        risk = panel.risk[rows][:, clocks]
        ok = panel.valid[rows][:, clocks]
        for mode in ("", "time_"):
            weight = np.ones_like(sample) if mode else b[:, ref, 4]
            volume = np.ones_like(mid) if mode else b[:, window, 4]
            low, high = tails(sample, weight)

            def participation(mask, sl):
                shares = volume[..., sl]
                eligible = mask[..., sl]
                size = shares.sum(axis=-1).clip(1.0)
                traded = (eligible * shares).sum(axis=-1) / size
                return np.minimum(traded, eligible.mean(axis=-1))

            latter = slice(5, None)
            earlier = slice(0, 5)
            last = close[:, :, -1]
            inside = (mid >= low) & (mid <= high) & (close >= low) & (close <= high)
            ending_inside = (last >= low[..., 0]) & (last <= high[..., 0])
            returned = participation(inside, latter)
            accepted = np.zeros_like(risk)
            failed = np.zeros_like(risk)
            for direction, edge in ((1, high), (-1, low)):
                outside = (direction * (mid - edge) > 0.0) & (direction * (close - edge) > 0.0)
                first = participation(outside, earlier)
                second = participation(outside, latter)
                clearance = direction * (last - edge[..., 0]) / (0.40 * risk)
                accepted += direction * np.minimum(first, second) * np.clip(clearance, 0.0, 1.0)
                failed -= (
                    direction
                    * np.minimum(first, returned)
                    * np.clip(-clearance, 0.0, 1.0)
                    * ending_inside
                )
            out[mode + "accepted"][rows, clocks] = np.where(ok, accepted, 0.0)
            out[mode + "failed"][rows, clocks] = np.where(ok, failed, 0.0)
            if not mode:
                out["floor"][rows, clocks] = np.where(ok, low[..., 0], 0.0)
                out["ceiling"][rows, clocks] = np.where(ok, high[..., 0], 0.0)
    return out


def augment(panel, auction, *, time_only=False):
    groups = {k: v.copy() for k, v in panel.groups.items()}
    features = panel.features.copy()
    for key in ("accepted", "failed"):
        name = "z_" + key
        x = auction[("time_" if time_only else "") + key]
        new = {name: x, name + "_alignment": x * np.tanh(x * features["vwap_dist"])}
        if not time_only:
            new[name + "_volume"] = x - auction["time_" + key]
        features.update(new)
        groups["zones"].extend(new)
    return replace(panel, features=features, groups=groups)
