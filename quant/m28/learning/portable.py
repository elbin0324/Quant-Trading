"""Portable annual coefficients and one-state explanations for offline research."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from ..execution import expected_cost
from .features import HORIZONS
from .model import FEATURE_GROUPS, VERSION, Calibration, _fit, _score


def fit_next(panel, variant="integrated", year=None):
    """Fit one annual model without provisioning a single evaluation-year state.

    The caller must supply completed history ending in the preceding year,
    with paired labels. Calendar completeness must be checked by the caller.
    """
    years = panel.dates // 10000
    if year is None:
        year = int(years[-1]) + 1
    if year != int(years[-1]) + 1 or panel.y is None:
        raise ValueError("Supply only completed historical training years with labels")
    groups = FEATURE_GROUPS[variant]
    calibration = Calibration()
    for previous in range(int(years[0]) + 2, year):
        rows = years == previous
        if not rows.any():
            continue
        historical = _fit(panel, groups, previous)
        scores = _score(panel, historical, rows)
        cost = expected_cost(panel.spot[rows], panel.risk[rows]) / panel.risk[rows]
        calibration.update(scores, panel.y[rows], panel.valid[rows], cost, panel.times)
    if not calibration.archive[45]:
        raise ValueError("At least one previous calibration year required")
    model = _fit(panel, groups, year)
    model.update(
        slope=calibration.slopes().tolist(),
        distribution=calibration.describe(45),
        distribution90=calibration.describe(90),
        variant=variant,
    )
    return {str(year): model}


def save_models(path, models):
    """Store only numbers, lists, and field names, with no opaque executable objects."""
    payload = json.dumps(models, allow_nan=False, sort_keys=True, separators=(",", ":"))
    Path(path).write_text(payload + "\n", encoding="utf-8")


def load_models(path):
    def nonfinite(_):
        raise ValueError("Nonfinite model coefficient")

    models = json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=nonfinite)
    if not isinstance(models, dict) or not models:
        raise ValueError("Expected a nonempty mapping of annual models")
    for year, m in models.items():
        n = len(m["columns"])
        h = 2 * len(HORIZONS)
        fields = {"mean": (n,), "scale": (n,), "intercept": (h,), "coef": (n, h), "slope": (2,)}
        for name, shape in fields.items():
            a = np.asarray(m[name], dtype=float)
            if a.shape != shape or not np.isfinite(a).all():
                raise ValueError(f"Invalid model array {name}")
        if (
            m["version"] != VERSION
            or m["year"] != int(year)
            or m["training_last"] // 10000 >= int(year)
            or min(m["scale"]) <= 0
            or n == 0
            or len(set(m["columns"])) != n
        ):
            raise ValueError("Model version, date or columns mismatch")
    return models


def explain(panel, models, day, t):
    """Decompose one raw 90-minute gross forecast. No labels or account state required."""
    if not (0 <= day < len(panel.dates)):
        raise ValueError("Invalid day")
    k = np.searchsorted(panel.times, t)
    if k >= len(panel.times) or panel.times[k] != t:
        raise ValueError("Clock is not present in panel")
    date = int(panel.dates[day])
    model = models[str(date // 10000)]
    if (
        model["year"] != date // 10000
        or model["training_last"] // 10000 >= model["year"]
        or model["version"] != VERSION
    ):
        raise ValueError("Invalid forecast vintage")
    if not panel.valid[day, k]:
        return dict(date=date, t=int(t), eligible=False, proposal=0, reason="warmup_or_gap")
    x = np.array([panel.features[key][day, k] for key in model["columns"]], dtype=float)
    z = np.clip((x - model["mean"]) / model["scale"], -4, 4)
    coef = np.asarray(model["coef"])
    b = np.asarray(model["intercept"])
    h = HORIZONS.index(90)
    c = h + len(HORIZONS)
    r = float(panel.risk[day, k])
    p = float(panel.spot[day, k])
    base = z @ coef + b
    direction, common = base[h], base[c]
    side = 1 if direction >= 0 else -1
    gross = float(r * (common + side * direction))
    cost = float(expected_cost(np.array([p]), np.array([r]))[0])
    qualifies = t <= 359 and gross > cost
    contribution = z * (coef[:, c] + side * coef[:, h]) * r
    attribution = [
        dict(
            key=model["columns"][j],
            value=float(x[j]),
            z=float(z[j]),
            contribution=float(contribution[j]),
        )
        for j in np.argsort(-np.abs(contribution))
    ]
    answer = dict(
        date=date,
        t=int(t),
        eligible=True,
        spot=p,
        risk=r,
        best_side=side,
        gross_long=float(r * (common + direction)),
        gross_short=float(r * (common - direction)),
        gross=gross,
        cost=cost if np.isfinite(cost) else None,
        proposal=side if qualifies else 0,
        reason="above_cost" if qualifies else ("after_cutoff" if t > 359 else "below_cost"),
        intercept=float(r * (b[c] + side * b[h])),
        attribution=attribution,
        training_last=int(model["training_last"]),
    )
    if "distribution90" in model:
        bucket = model["distribution90"][(1 - side) // 2][int(t > 297)]
        loc = np.searchsorted(bucket["edges"], gross / r, side="right")
        answer["static90"] = {
            key: (value * r if key in ("mean", "q10", "q50", "q90") else value)
            for key, value in bucket["cells"][loc].items()
        }
    return answer
