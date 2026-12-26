"""V27. Session-weighted action contrasts for entry and management.

Simulation constructs paired training responses. The decision API accepts only
an observable state, direction, risk, available size and settled session P&L.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from math import isfinite, log2
from typing import NamedTuple

import numpy as np

from .m27_context import FEATURES

PENALTY = 200.0
COST = 3.72
ENTRY = (*FEATURES, "response_flag")
REVIEW = (*ENTRY, "log_elapsed", "fill_slip", "adverse", "efficiency", "gain", "recent")
STATES = {"entry": ENTRY, "review": REVIEW}
MODES = ("trail", "static", "split")


class Sample(NamedTuple):
    day: str
    s: int
    stage: str
    x: tuple
    d: int
    side: int
    qty: int
    r: int
    pnl: int  # cents, settled session net before entering the position
    mode: str
    direct: float  # all three labels in dollars for the position
    local: float
    joint: float


def _columns(stage):
    fields = STATES[stage]
    cols = (
        *fields,
        "alignment",
        "log_r",
        "units",
        "prior_pnl",
        "units_r2",
        "prior_pnl_alignment",
        *("alignment_" + f for f in fields),
    )
    if stage == "entry":
        return cols
    return (*cols, "static", "split", "initial_qty", *("static_" + f for f in fields))


def _row(x, d, side, qty, r, pnl, mode):
    a = side * d
    prior = min(0, max(-15_000, pnl)) / 15_000
    units = qty - int(mode == "split")
    shared = (
        *x,
        a,
        log2(r / 12),
        units,
        prior,
        units * (r / 12) ** 2,
        prior * a,
        *(a * v for v in x),
    )
    if mode == "entry":
        return shared
    static = int(mode == "static")
    return (*shared, static, int(mode == "split"), qty, *(static * v for v in x))


def _check(stage, x, d, r, pnl):
    if (
        len(x) != len(STATES[stage])
        or d not in (-1, 1)
        or r < 12
        or r % 1 != 0
        or pnl % 1 != 0
        or not all(-4 <= f <= 4 for f in x)
    ):
        raise ValueError("Expected a bounded V27 observation, direction, ticks and cents")


def _validate(stage, row):
    _check(stage, row.x, row.d, row.r, row.pnl)
    if (
        not 0 <= row.s < 82_800
        or row.s % 1 != 0
        or row.side not in (-1, 1)
        or row.qty not in (1, 2, 3)
        or (stage == "entry" and row.mode != "entry")
        or (stage == "review" and row.mode not in MODES)
        or (row.mode == "split" and row.qty == 1)
        or not all(isfinite(v) for v in (row.direct, row.local, row.joint))
    ):
        raise ValueError("Invalid V27 action for this stage")


def _estimate(stage, rows, joint):
    names = _columns(stage)
    n, k = len(rows), len(names)
    counts = Counter(t.day for t in rows)
    if any(date.fromisoformat(day).isoformat() != day for day in counts):
        raise ValueError("Expected ISO session dates")
    offset = COST if stage == "entry" else 0.0
    z, y = np.empty((n, k)), np.empty((n, 2))
    w = np.empty(n)
    risk, pnls, changed = {}, set(), Counter()
    for i, t in enumerate(rows):
        _validate(stage, t)
        z[i] = _row(t.x, t.d, t.side, t.qty, t.r, t.pnl, t.mode)
        units = t.qty - int(t.mode == "split")
        y[i, 0] = t.direct / units + offset
        y[i, 1] = (t.joint if joint else t.local) / units + offset
        w[i] = 1 / counts[t.day]
        pnls.add(int(t.pnl))
        risk.setdefault(str(t.qty), []).append(int(t.r))
        if abs(t.joint - t.local) > 1e-9:
            changed[t.day] += 1
    if not np.isfinite(y).all() or not np.isfinite(z).all():
        raise ValueError("Missing V27 input or paired response")
    support = dict(
        pnl_cents=sorted(pnls),
        risk_ticks={q: [min(vals), max(vals)] for q, vals in risk.items()},
        min=z.min(axis=0).tolist() if n else [],
        max=z.max(axis=0).tolist() if n else [],
    )
    center = np.zeros(k)
    scale = np.ones(k)
    beta = np.zeros((k + 1, 2))
    if n:
        center = w @ z / w.sum()
        z -= center
        scale = np.maximum(0.25, np.sqrt(w @ (z * z) / w.sum()))
        np.clip(z / scale, -4, 4, out=z)
        # Penalizing the intercept shrinks direct entry net toward -COST.
        design = np.column_stack((np.ones(n), z))
        weighted = design.T * w
        gram = weighted @ design + PENALTY * np.eye(k + 1)
        beta = np.linalg.solve(gram, weighted @ y)
    return dict(
        n=n,
        dates=len(counts),
        first=min(counts, default=None),
        latest=max(counts, default=None),
        n_suffix_changes=sum(changed.values()),
        dates_suffix_changes=len(changed),
        support=support,
        features=list(names),
        center=center.tolist(),
        scale=scale.tolist(),
        intercept=beta[0].tolist(),
        coef=beta[1:].tolist(),
    )


@dataclass(frozen=True)
class _Stage:
    record: dict
    center: np.ndarray
    scale: np.ndarray
    intercept: np.ndarray
    coef: np.ndarray

    @classmethod
    def load(cls, stage, record):
        names = list(_columns(stage))
        k = len(names)
        if record["features"] != names or not 0 <= record["dates"] <= record["n"]:
            raise ValueError("V27 structure or support differs from the planned fit")
        if record["n"]:
            if not record["dates"] or not record["first"] <= record["latest"]:
                raise ValueError("Invalid V27 history")
        elif record["first"] is not None or record["latest"] is not None:
            raise ValueError("No dated support for this V27 stage")
        shapes = {"center": (k,), "scale": (k,), "intercept": (2,), "coef": (k, 2)}
        values = {}
        for key, shape in shapes.items():
            a = np.array(record[key], dtype=float)
            if a.shape != shape or not np.isfinite(a).all():
                raise ValueError("Malformed V27 parameters")
            a.setflags(write=False)
            values[key] = a
        if (values["scale"] < 0.25).any():
            raise ValueError("V27 scales must be at least 0.25")
        return cls(deepcopy(record), **values)

    def predict(self, rows, offset):
        z = np.clip((np.asarray(rows) - self.center) / self.scale, -4, 4)
        return self.intercept + z @ self.coef - offset


@dataclass(frozen=True)
class Actor:
    joint: bool
    entry: _Stage
    review: _Stage

    def export(self):
        """Return a JSON-ready copy of both stage fits and their training support."""
        return dict(
            version=27,
            joint=self.joint,
            penalty=PENALTY,
            cost=COST,
            entry=deepcopy(self.entry.record),
            review=deepcopy(self.review.record),
        )

    def entry_scores(self, x, d, r, pnl, limit):
        """Feasible (side, qty, direct net USD, utility difference USD) in tie order."""
        _check("entry", x, d, r, pnl)
        if limit not in (0, 1, 2, 3):
            raise ValueError("Invalid V27 size ceiling")
        if not limit:
            return ()
        actions = [(side, q) for q in range(1, limit + 1) for side in (d, -d)]
        design = [_row(x, d, side, q, r, pnl, "entry") for side, q in actions]
        scores = self.entry.predict(design, COST)
        return tuple(
            (side, q, float(q * direct), float(q * delta))
            for (side, q), (direct, delta) in zip(actions, scores, strict=True)
        )

    def propose_details(self, x, d, r, pnl, limit):
        best = (0, 0, 0.0, 0.0)
        for alternative in self.entry_scores(x, d, r, pnl, limit):
            if alternative[2] > 0 and alternative[3] > best[3]:
                best = alternative
        return best

    def propose(self, x, d, r, pnl, limit):
        return self.propose_details(x, d, r, pnl, limit)[:2]

    def review_scores(self, x, d, side, qty, r, pnl):
        """Feasible (mode, direct USD, utility difference USD) versus delayed flatten."""
        _check("review", x, d, r, pnl)
        if side not in (-1, 1) or qty not in (1, 2, 3):
            raise ValueError("Invalid V27 open position")
        modes = MODES if qty > 1 else MODES[:2]
        design = [_row(x, d, side, qty, r, pnl, mode) for mode in modes]
        scores = self.review.predict(design, 0.0)
        result = []
        for mode, (direct, delta) in zip(modes, scores, strict=True):
            units = qty - int(mode == "split")
            result.append((mode, float(units * direct), float(units * delta)))
        return tuple(result)

    def manage_details(self, x, d, side, qty, r, pnl):
        best = ("flat", 0.0, 0.0)
        for alternative in self.review_scores(x, d, side, qty, r, pnl):
            if alternative[2] > best[2]:
                best = alternative
        return best

    def manage(self, x, d, side, qty, r, pnl):
        return self.manage_details(x, d, side, qty, r, pnl)[0]


def restore(data) -> Actor:
    """Rebuild a policy with no access to samples, future prices or outcomes."""
    if (
        data["version"] != 27
        or not isinstance(data["joint"], bool)
        or data["penalty"] != PENALTY
        or data["cost"] != COST
    ):
        raise ValueError("Incompatible V27 model")
    return Actor(
        data["joint"],
        _Stage.load("entry", data["entry"]),
        _Stage.load("review", data["review"]),
    )


def fit(samples, *, joint=True) -> Actor:
    """Fit on the caller's earlier sessions. One session has weight one per stage."""
    from threadpoolctl import threadpool_limits

    grouped = {stage: [] for stage in STATES}
    for row in samples:
        if row.stage not in grouped:
            raise ValueError("Unknown V27 stage")
        grouped[row.stage].append(row)
    with threadpool_limits(limits=1):
        params = {k: _estimate(k, rows, joint) for k, rows in grouped.items()}
    return restore(dict(version=27, joint=joint, penalty=PENALTY, cost=COST, **params))
