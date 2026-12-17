"""Post-study checks. These functions neither select trades nor change model weights."""

from collections import defaultdict
from math import sqrt

import numpy as np

from .model import TICK_CENTS


def blocks(n):
    """Five-session moving blocks. Reuse paired indices for numerators and counts."""
    rng = np.random.default_rng(37517)
    starts = rng.integers(n, size=(5000, (n + 4) // 5, 1))
    return ((starts + np.arange(5)) % n).reshape(5000, -1)[:, :n].astype(np.int32)


def ratio_interval(amounts, counts, samples):
    totals = np.asarray(amounts)[samples].sum(axis=1)
    sizes = np.asarray(counts)[samples].sum(axis=1)
    if np.count_nonzero(sizes) < 4750:
        return None
    return np.percentile(totals[sizes > 0] / sizes[sizes > 0], [2.5, 97.5]).round(4).tolist()


def costs(days, trades, settings):
    """Remove modeled costs on exactly the observed times and sides, holding exits fixed."""
    per_fill = settings.bar_cost_ticks * TICK_CENTS
    gross = defaultdict(int)
    counts = defaultdict(int)
    for t in trades:
        day = str(t.entry_ts.date())
        gross[day] += t.gross_cents + 2 * per_fill
        counts[day] += 1
    amounts = [gross[day] for day in days]
    sizes = [counts[day] for day in days]
    if sum(sizes) != len(trades):
        raise ValueError("Trade outside the diagnostic date range")
    return {
        "trades": len(trades),
        "before_costs_cents": sum(amounts),
        "fees_cents": sum(t.fees_cents for t in trades),
        "price_friction_cents": 2 * per_fill * len(trades),
        "net_cents": sum(t.net_cents for t in trades),
        "mean_before_costs_cents": round(sum(amounts) / len(trades), 4) if trades else None,
        "mean_before_costs_ci_cents": ratio_interval(amounts, sizes, blocks(len(days))),
    }


class Calibration:
    """Pair frozen scores with uncapped 60-second markouts. All values are ticks."""

    edges = [0, 1, 2, 4, 8, float("inf")]

    def __init__(self):
        self.stats = []
        self.errors = self.baseline = self.peak = 0.0
        self.count = 0

    def add(self, scores, raw):
        self.count += len(raw)
        self.peak = max(self.peak, float(np.max(np.abs(scores), initial=0)))
        self.errors += float(np.sum((raw - scores) ** 2))
        self.baseline += float(np.sum(raw**2))
        actual = np.sign(scores) * raw
        absolute = np.abs(scores)
        rows = []
        for lo, hi in zip(self.edges, self.edges[1:]):
            mask = (absolute >= lo) & (absolute < hi)
            rows.append([mask.sum(), absolute[mask].sum(), actual[mask].sum()])
        self.stats.append(rows)

    def summary(self):
        if not self.count:
            return {"observations": 0}
        table = np.array(self.stats)
        samples = blocks(len(table))
        bins = {}
        for i, (lo, hi) in enumerate(zip(self.edges, self.edges[1:])):
            n, forecasts, outcomes = table[:, i].T
            count = int(n.sum())
            bins[f"[{lo},{hi})"] = {
                "n": count,
                "mean_forecast_magnitude": round(float(forecasts.sum()) / count, 4)
                if count
                else None,
                "mean_directional_move": round(float(outcomes.sum()) / count, 4) if count else None,
                "interval": ratio_interval(outcomes, n, samples) if count else None,
            }
        return {
            "observations": self.count,
            "max_absolute_ticks": round(self.peak, 4),
            "rmse_ticks": round(sqrt(self.errors / self.count), 5),
            "zero_rmse_ticks": round(sqrt(self.baseline / self.count), 5),
            "out_of_sample_r2": 1 - self.errors / self.baseline if self.baseline else None,
            "bins": bins,
        }
