"""Expanding-window, shrinkage estimates for executable, paired SPY outcomes."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .features import HORIZONS, Panel

FEATURE_GROUPS = {
    "flow": ("flow",),
    "core": ("flow", "price"),
    "integrated": ("flow", "price", "zones", "context", "joint"),
    "nozone": ("flow", "price", "context"),
    "nocontext": ("flow", "price", "zones"),
}

PENALTIES = {"flow": 0.1, "price": 0.45, "zones": 0.8, "context": 0.8, "joint": 1.2}
DIRECTION = np.array([1.0, -1.0])
VERSION = "spy-path-ridge-v1"


@dataclass
class Predictions:
    gross: np.ndarray  # D x T x H x side. USD per share.
    raw: np.ndarray  # Same as gross, before prequential slope adjustment.
    distribution: dict[str, np.ndarray]  # D x T x side. Static 45m outcomes.
    distribution90: dict[str, np.ndarray] | None = None  # Static 90m outcomes.


def _joint_target(y):
    """Separate directional and common stopped-path value. Clip only for fitting."""
    z = y.clip(-4, 4)
    return np.concatenate([0.5 * (z[..., 0] - z[..., 1]), z.mean(axis=-1)], axis=1)


def _fit(panel: Panel, groups, year):
    if panel.y is None:
        raise ValueError("Training requires realized paths")
    names = [k for g in groups for k in panel.groups[g]]
    penalty = np.array([PENALTIES[g] for g in groups for _ in panel.groups[g]])
    rows = panel.dates // 10000 < year
    y = panel.y[rows]
    ok = panel.valid[rows] & np.isfinite(y).all(axis=(2, 3))
    if ok.any(axis=1).sum() < 200:
        raise ValueError("Need at least 200 earlier eligible sessions")
    train = panel.select(names, rows)[ok.ravel()].astype(np.float64)
    y = _joint_target(y[ok])
    # One unit of weight per day, four-calendar-year half-life.
    annual = np.exp2((panel.dates[rows] // 10000 - year + 1.0) / 4.0)
    weights = np.repeat(annual / np.maximum(1, ok.sum(axis=1)), ok.sum(axis=1))
    weights /= weights.sum()
    mean = weights @ train
    train -= mean
    sd = np.sqrt(weights @ (train**2)).clip(0.025, None)
    train /= sd
    np.clip(train, -4.0, 4.0, out=train)
    y0 = weights @ y
    x0 = weights @ train
    train -= x0
    root = np.sqrt(weights[:, None])
    train *= root
    design = train.T @ train
    cross = train.T @ ((y - y0) * root)
    h = len(HORIZONS)
    coef = np.c_[
        np.linalg.solve(design + np.diag(penalty), cross[:, :h]),
        np.linalg.solve(design + np.diag(penalty * 3), cross[:, h:]),
    ]
    # Share some direction information between adjacent horizons. A common
    # random-walk path length rescales the directional signal before pooling.
    shape = np.sqrt(np.asarray(HORIZONS) / 45.0)
    pooling = 0.65 * np.eye(h) + 0.35 * shape[None, :] / (h * shape[:, None])
    coef[:, :h] = coef[:, :h] @ pooling
    y0[:h] = y0[:h] @ pooling
    return dict(
        version=VERSION,
        year=int(year),
        columns=names,
        mean=mean.tolist(),
        scale=sd.tolist(),
        intercept=(y0 - x0 @ coef).tolist(),
        coef=coef.tolist(),
        training_last=int(panel.dates[rows][-1]),
        n_sessions=int(ok.any(axis=1).sum()),
        n_states=int(ok.sum()),
    )


def _score(panel, model, rows):
    if model["version"] != VERSION or model["training_last"] >= int(panel.dates[rows][0]):
        raise ValueError("Fit version or chronological boundary mismatch")
    x = panel.select(model["columns"], rows)
    z = np.clip((x - model["mean"]) / model["scale"], -4.0, 4.0)
    y = z @ model["coef"] + model["intercept"]
    return y.reshape(rows.sum(), len(panel.times), 2, len(HORIZONS))


def _combine(projection, slope):
    """Recombine the two paired components to form long and short values in R."""
    z = projection * np.asarray(slope).reshape(1, 1, 2, 1)
    return z[:, :, 0, :, None] * DIRECTION + z[:, :, 1, :, None]


class Calibration:
    """Online calibration fitted solely on completed, prior-year predictions."""

    def __init__(self):
        # Unit slope prior on direction, weaker prior for common path effects.
        # One prior unit equals ~625 non-overlapping forecasts of size 0.04 R.
        self.n = np.array([1.0, 0.5])
        self.d = np.ones(2)
        self.archive = {45: [], 90: []}

    def update(self, projection, y, valid, cost, times):
        ok = valid & np.isfinite(y).all(axis=(2, 3)) & np.isfinite(cost)
        p = projection[ok]
        q = _joint_target(y[ok]).reshape(p.shape)
        # Temper overlap of 5m decisions and multi-horizon paired targets.
        weight = 5.0 / np.asarray(HORIZONS) / len(HORIZONS)
        self.n += ((p * q) * weight).sum(axis=(0, 2))
        self.d += ((p * p) * weight).sum(axis=(0, 2))
        raw = _combine(projection, [1.0, 1.0])
        for duration, archive in self.archive.items():
            h = HORIZONS.index(duration)
            late = np.broadcast_to(times > 387 - duration, valid.shape)
            archive.append(
                np.stack(
                    [
                        raw[ok, h, :],
                        y[ok, h, :],
                        np.repeat(cost[ok, None], 2, axis=1),
                        np.repeat(late[ok, None], 2, axis=1),
                    ],
                    axis=-1,
                )
            )

    def slopes(self):
        return np.clip(self.n / self.d, 0.0, 1.0)

    def describe(self, duration):
        # Conditional empirical distribution for fixed-stop outcomes.
        # Six coarse side-specific score bins, with a separate close regime.
        sample = np.concatenate(self.archive[duration])
        result = []
        for direction in range(2):
            side = sample[:, direction, :]
            buckets = []
            for late in range(2):
                sub = side[side[:, 3] == late]
                if len(sub) < 600:
                    sub = side
                edges = np.quantile(sub[:, 0], [0.10, 0.30, 0.50, 0.70, 0.90])
                idx = np.searchsorted(edges, sub[:, 0], side="right")
                cells = []
                for k in range(6):
                    a = sub[idx == k]
                    if len(a) < 50:
                        a = sub
                    cells.append(_stats(a))
                buckets.append(dict(edges=edges.tolist(), cells=cells, unconditional=_stats(sub)))
            result.append(buckets)
        return result


def _stats(sample):
    y = sample[:, 1]
    p10, median, p90 = np.quantile(y, [0.1, 0.5, 0.9])
    return dict(
        n=len(y),
        mean=float(y.mean()),
        q10=float(p10),
        q50=float(median),
        q90=float(p90),
        p_net=float(np.mean(y > sample[:, 2])),
        p_loss=float(np.mean(y <= -0.95)),
    )


def _blank(panel, include90=True):
    shape = (*panel.valid.shape, len(HORIZONS), 2)
    dist = ("mean", "q10", "q50", "q90", "p_net", "p_loss", "unconditional_p_net")

    def empty():
        return {k: np.full((*panel.valid.shape, 2), np.nan) for k in dist}

    return Predictions(
        np.full(shape, np.nan), np.full(shape, np.nan), empty(), empty() if include90 else None
    )


def _store(panel, output, rows, model, projection):
    risk = panel.risk[rows, :, None, None]
    output.raw[rows] = _combine(projection, [1.0, 1.0]) * risk
    output.gross[rows] = _combine(projection, model["slope"]) * risk
    _distribution(panel, output, rows, model["distribution"], risk, 45)
    if output.distribution90 is not None:
        _distribution(panel, output, rows, model["distribution90"], risk, 90)


def _distribution(panel, output, rows, cells, risk, duration):
    dist = output.distribution if duration == 45 else output.distribution90
    for side, side_cells in enumerate(cells):
        values = output.raw[rows, :, HORIZONS.index(duration), side] / risk[:, :, 0, 0]
        for late, bucket in enumerate(side_cells):
            cols = (panel.times > 387 - duration) == late
            if not cols.any():
                continue
            idx = np.searchsorted(bucket["edges"], values[:, cols], side="right")
            for key, array in dist.items():
                if key == "unconditional_p_net":
                    value = bucket["unconditional"]["p_net"]
                else:
                    value = np.asarray([c[key] for c in bucket["cells"]])[idx]
                    if key in ("mean", "q10", "q50", "q90"):
                        value *= risk[:, cols, 0, 0]
                array[np.ix_(rows, cols, [side])] = np.broadcast_to(value, idx.shape)[:, :, None]


def fit_predict(panel: Panel, variant="integrated", start=2015, end=2021):
    """Annual causal re-estimation. Never update a model within its scoring year."""
    from ..execution import expected_cost

    if variant not in FEATURE_GROUPS or start > end:
        raise ValueError("Unknown variant or empty date range")
    groups = FEATURE_GROUPS[variant]
    missing = set(groups) - set(panel.groups)
    if missing:
        raise ValueError(f"Missing requested predictor groups {sorted(missing)}")
    years = panel.dates // 10000
    calibration = Calibration()
    models = {}
    predictions = _blank(panel)
    for year in range(int(years[0]) + 2, end + 1):
        rows = years == year
        if not rows.any():
            continue
        model = _fit(panel, groups, year)
        projection = _score(panel, model, rows)
        if year >= start:
            if not calibration.archive[45]:
                raise ValueError("At least one earlier calibration year required")
            model.update(
                slope=calibration.slopes().tolist(),
                distribution=calibration.describe(45),
                distribution90=calibration.describe(90),
                variant=variant,
            )
            models[str(year)] = model
            _store(panel, predictions, rows, model, projection)
        if year < end:
            cost = expected_cost(panel.spot[rows], panel.risk[rows]) / panel.risk[rows]
            calibration.update(projection, panel.y[rows], panel.valid[rows], cost, panel.times)
    return predictions, models


def predict(panel: Panel, models):
    """Score using saved plain JSON parameters. Does not require training outcomes."""
    predictions = _blank(panel, include90=all("distribution90" in m for m in models.values()))
    for year, model in models.items():
        if int(year) != model["year"]:
            raise ValueError("Model year mismatch")
        rows = panel.dates // 10000 == int(year)
        if rows.any():
            _store(panel, predictions, rows, model, _score(panel, model, rows))
    return predictions
