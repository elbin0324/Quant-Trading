"""Translate point-in-time forecasts into entries and refreshable position controls."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..execution import expected_cost
from .features import HORIZONS
from .model import fit_predict


def apply(panel, predictions, management="adaptive", *, horizon=90, calibrated=True):
    """Proposals for the single-account simulator, with entirely separate settlement.

    A pending position remains the simulator's responsibility. Updating a score
    schedules discretionary management, never an assumed sale at today's close.
    """
    if management not in ("fixed", "reverse", "adaptive", "split"):
        raise ValueError(f"Unknown exit policy {management}")
    h = HORIZONS.index(horizon)
    forecast = predictions.gross if calibrated else predictions.raw
    q = forecast[:, :, h]
    side_index = q.argmax(axis=-1)
    candidate = q.max(axis=-1)
    parts = 2 if management == "split" else 1
    cost = expected_cost(panel.spot, panel.risk, parts)
    eligible = panel.valid & (panel.times <= 359) & np.isfinite(q).all(axis=-1) & (candidate > cost)
    d, k = np.where(eligible)
    r = panel.risk[d, k]
    direction = side_index[d, k]
    controls = {}
    if management != "fixed":
        for i, side in enumerate(("long", "short")):

            def dense(trigger):
                result = np.zeros((len(panel.dates), 390), bool)
                result[:, panel.times] = trigger & panel.valid
                return result

            near = forecast[:, :, 0, i]
            mid = forecast[:, :, 1, i]
            far = forecast[:, :, 2, i]
            controls[f"exit_{side}"] = dense((mid < 0) & (near < 0) & (far < 0))
            if parts > 1:
                controls[f"trim_{side}"] = dense((near < 0) & (mid < 0) & (far >= 0))
    orders = pd.DataFrame(
        {
            "day": d,
            "t": panel.times[k],
            "side": 1 - 2 * direction,
            "risk": r,
            "hold": np.full(len(d), horizon),
            "parts": np.full(len(d), parts),
            "first": r * (1.25 if parts > 1 else 0.0),
            "trail": r * (1.25 if management in ("split", "adaptive") else 0.0),
            "activate": r,
            "spot": panel.spot[d, k],
            "forecast": candidate[d, k],
            "cost_est": cost[d, k],
            "expected_net": candidate[d, k] - cost[d, k],
            **{
                f"forecast_{duration}": forecast[d, k, j, direction]
                for j, duration in enumerate(HORIZONS)
            },
            **{
                f"static45_{key}": values[d, k, direction]
                for key, values in predictions.distribution.items()
            },
            **{
                f"static90_{key}": values[d, k, direction]
                for key, values in (predictions.distribution90 or {}).items()
            },
        }
    )
    return orders, controls


def diagnostics(panel, predictions, *, calibrated=True):
    """Gross and empirical distribution diagnostics on overlapping clocks."""
    if panel.y is None:
        raise ValueError("Diagnostics require completed labels")
    result = {}
    c = expected_cost(panel.spot, panel.risk)
    good = (
        panel.valid
        & np.isfinite(predictions.gross).all(axis=(2, 3))
        & np.isfinite(panel.y).all(axis=(2, 3))
        & np.isfinite(c)
    )
    if not good.any():
        return result
    i = np.arange(good.sum())
    r = panel.risk[good]
    cost = c[good] / r
    y = panel.y[good]
    values = predictions.gross if calibrated else predictions.raw
    forecast = values[good] / r[:, None, None]
    for j, duration in enumerate(HORIZONS):
        v = forecast[:, j]
        realized = y[:, j]
        a = v.argmax(axis=1)
        score = v[i, a]
        out = realized[i, a]
        slope = v[:, 0] - v[:, 1]
        spread = realized[:, 0] - realized[:, 1]
        correlation = 0.0
        if np.std(slope) > 0.0 and np.std(spread) > 0.0:
            correlation = np.corrcoef(slope, spread)[0, 1]
        summary = dict(
            n=int(len(out)),
            mean_score_R=float(score.mean()),
            mean_gross_R=float(out.mean()),
            directional_corr=float(correlation),
            rmse=float(np.sqrt(np.mean((score - out) ** 2))),
            rmse_zero=float(np.sqrt(np.mean(out**2))),
            exceeds_cost=int(np.sum(score > cost)),
        )
        fields = {45: predictions.distribution, 90: predictions.distribution90}
        if fields.get(duration):
            dist = {key: z[good][i, a] for key, z in fields[duration].items()}
            event = out > cost
            loss = out <= -0.95
            base = dist["unconditional_p_net"]
            summary.update(
                p_net=float(dist["p_net"].mean()),
                observed_p_net=float(event.mean()),
                brier=float(np.mean((dist["p_net"] - event) ** 2)),
                brier_base=float(np.mean((base - event) ** 2)),
                p_loss=float(dist["p_loss"].mean()),
                observed_p_loss=float(loss.mean()),
                middle80_coverage=float(
                    np.mean((out * r >= dist["q10"]) & (out * r <= dist["q90"]))
                ),
            )
        result[str(duration)] = summary
    return result


def run(
    panel,
    variant="integrated",
    start=2015,
    end=2021,
    *,
    management="adaptive",
    horizon=90,
    calibrated=True,
):
    predictions, models = fit_predict(panel, variant, start=start, end=end)
    orders, controls = apply(panel, predictions, management, horizon=horizon, calibrated=calibrated)
    return orders, controls, models, diagnostics(panel, predictions, calibrated=calibrated)
