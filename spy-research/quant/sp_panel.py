"""Build a common feature panel for all four SPY forecasts."""

from collections import Counter

import numpy as np

from .sp_gamma import Surface, display, features, pair_books
from .sp_setup import C, O, context


def build(days, chains):
    matrix, dates, examples = [], [], []
    audit = Counter()
    skipped = {}
    fractions = []
    history = []
    groups = None
    for day, prev, older in pair_books(chains, days):
        bars = days[day]
        if day < "2015" or day >= "2026":
            history.append(bars)
            continue
        prior = context(history)
        history.append(bars)
        if not prior or len(bars) < 30:
            skipped[day] = "insufficient price history"
            continue
        if prev is None or older is None:
            skipped[day] = "missing lagged chain"
            continue
        surface = Surface.prepare(day, history[-2][-1, C], prev, older)
        if surface is None:
            skipped[day] = "option coverage"
            continue
        t, x, columns, table = features(bars, prior, surface)
        if groups is None:
            groups = columns
        elif columns != groups:
            raise ValueError("Inconsistent features across time")
        # Only mark the outcomes after the feature matrix has been constructed.
        valid = t + 4 < len(bars)
        if not valid.all():
            audit["truncated_decisions"] += int((~valid).sum())
            if day >= "2023":
                raise ValueError(f"Unresolved held-out window on {day}")
        t, x = t[valid], x[valid]
        if not len(t):
            skipped[day] = "no complete windows"
            continue
        fractions.append((surface.coverage, surface.matched))
        audit["sessions"] += 1
        audit["series_pairs"] += len(surface.strikes)
        audit["n_windows"] += len(t)
        dates.extend([day] * len(t))
        matrix.append(np.column_stack([t, bars[t - 1, C], bars[t + 1, O], bars[t + 4, O], x]))
        # One illustrative date per quarter, chosen strictly by availability.
        key = day[:4] + "Q" + str((int(day[5:7]) - 1) // 3 + 1)
        if day >= "2023" and (not examples or examples[-1]["quarter"] != key):
            examples.append({"quarter": key, **display(surface, table)})
    if not matrix:
        raise ValueError("No complete rolling SPY observations")
    for i, name in enumerate(("retained_pairs", "oi_overlap")):
        audit[name] = dict(
            zip(
                ("min", "q05", "median"),
                np.quantile(np.asarray(fractions)[:, i], [0, 0.05, 0.5]).tolist(),
            )
        )
    audit["omitted_sessions"] = len(skipped)
    return np.array(dates), np.vstack(matrix), groups, examples, dict(audit), skipped
