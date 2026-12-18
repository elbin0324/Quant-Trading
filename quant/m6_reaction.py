"""Model 6B reaction measurements, from the first contact through submission only."""

from math import isfinite, log1p, sqrt

import numpy as np

FEATURES = tuple(
    "r_" + k
    for k in (
        "seconds extension move efficiency rv move_15 change_rate reversals peak_age "
        "candle_body candle_range candle_close candle_wick "
        "band_time far_time returns through recoil hold_seconds "
        "volume_known volume_coverage activity_log pressure pressure_15 flat_volume band_volume "
        "absorption nq_known nq_move rty_known rty_move vix_known vix_move"
    ).split()
)
_EMPTY = dict.fromkeys(FEATURES, 0.0)


def features(window, lo, hi, price, d, atr):
    """Summarize [second, ES, NQ, RTY, VIX, ES activity] observations in approach orientation.

    Pass the uninterrupted raw slice including both contact and trigger. No
    post-trigger fill information enters. Positive movement follows the incoming
    direction d. The latest candle begins no earlier than this contact.
    """
    if window.ndim != 2 or window.shape[1] != 6 or not len(window):
        raise ValueError("Expected a nonempty six-column observation window")
    if (
        d not in (-1, 1)
        or not 0 < lo <= price <= hi
        or not lo <= window[0, 1] <= hi
        or not (isfinite(hi) and isfinite(atr) and atr > 0)
    ):
        raise ValueError("Invalid contact, band, direction or scale")
    t, es, nq, rty, vix, volume = window.T
    if not np.isfinite(t).all() or not np.isfinite(es).all():
        raise ValueError("Expected finite times and ES prices")
    out = _EMPTY.copy()
    out["r_extension"] = float(d * (es[-1] - price) / atr)
    if len(t) == 1:
        return out
    dt = t[1:] - t[:-1]
    if dt.min() <= 0 or es.min() <= 0:
        raise ValueError("Expected increasing timestamps and positive ES prices")
    age = float(t[-1] - t[0])
    x = d * (es - price)
    near, far = (lo - price, hi - price) if d == 1 else (price - hi, price - lo)
    first, last = float(x[0]), float(x[-1])
    steps = x[1:] - x[:-1]
    sign = np.sign(steps)
    changed = sign[sign != 0]
    j = max(0, int(t.searchsorted(t[-1] - 15, side="right")) - 1)
    out.update(
        r_seconds=age,
        r_move=float((last - first) / atr),
        r_efficiency=(last - first) / max(0.25, float(abs(steps).sum())),
        r_rv=float(sqrt(steps @ steps) / atr),
        r_move_15=float((last - x[j]) / atr),
        r_change_rate=len(changed) / len(steps),
        r_reversals=int(np.count_nonzero(changed[1:] != changed[:-1])) / max(1, len(changed) - 1),
        r_peak_age=float(t[-1] - t[-1 - x[::-1].argmax()]),
    )

    candle = x[t.searchsorted(t[-1] // 60 * 60) :]
    low, high, opening = float(candle.min()), float(candle.max()), float(candle[0])
    span = max(0.25, high - low)
    out.update(
        r_candle_body=float((last - opening) / atr),
        r_candle_range=float((high - low) / atr),
        r_candle_close=(2 * last - high - low) / span,
        r_candle_wick=(high - max(opening, last)) / span,
    )

    # Credit dwell only where both observed endpoints are in the same region.
    beyond, back = x > far, x < near
    inside = ~(beyond | back)
    if not inside[-1]:
        side, run = (1, beyond) if beyond[-1] else (-1, back)
        start = len(t) - int((~run[::-1]).argmax())
        out["r_hold_seconds"] = float(side * (t[-1] - t[start]))
    out.update(
        r_band_time=float(dt @ (inside[1:] & inside[:-1])) / age,
        r_far_time=float(dt @ (beyond[1:] & beyond[:-1])) / age,
        r_returns=float(np.count_nonzero(inside[1:] & ~inside[:-1])),
        r_through=float(max(0, x.max() - far) / atr),
        r_recoil=float(max(0, near - x.min()) / atr),
    )

    # The first increment can include trading before contact. Later increments
    # inherit the sign of the sampled move, without claiming aggressor identity.
    qty = volume[1:]
    valid = int(np.count_nonzero((qty >= 0) & (qty < 50000)))
    out["r_volume_coverage"] = valid / len(qty)
    total = float(qty.sum()) if valid == len(qty) else 0.0
    if total > 0:
        signed = qty * sign
        recent = float(qty[j:].sum())
        # A positive absorption proxy means more activity on incoming moves
        # whose endpoint was given back by submission than on reversed retreats.
        reversed_moves = sign * (x[1:] - last) > 0
        out.update(
            r_volume_known=1.0,
            r_activity_log=log1p(total / age),
            r_pressure=float(signed.sum()) / total,
            r_pressure_15=float(signed[j:].sum()) / recent if recent else 0.0,
            r_flat_volume=float(qty @ (sign == 0)) / total,
            r_band_volume=float(qty @ inside[1:]) / total,
            r_absorption=float(signed @ reversed_moves) / total,
        )

    # Endpoint changes only. A valid unchanged quote is distinct from an
    # absent endpoint, though it cannot prove the instrument was updating.
    for name, values in (("nq", nq), ("rty", rty), ("vix", vix)):
        a, b = float(values[0]), float(values[-1])
        if a > 0 and b > 0 and isfinite(a) and isfinite(b):
            change = a - b if name == "vix" else 10000 * (b - a) / a
            if isfinite(change):
                out[f"r_{name}_known"] = 1.0
                out[f"r_{name}_move"] = float(d * change)
    return out
