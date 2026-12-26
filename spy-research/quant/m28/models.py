"""Load reproducible panels and forecasts with strictly prior annual fits."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import context, learning, structure
from .tape import load


@dataclass
class Research:
    data: dict
    zones: dict
    context: dict
    panel: learning.Panel


def research(folder, end, *, cboe=None, labels=True):
    folder = Path(folder)
    data = load(folder / ("all.npz" if end >= 2025 else "dev.npz"))
    n = np.searchsorted(data["dates"], (end + 1) * 10000)
    data = {k: v[:n] for k, v in data.items()}
    ctx = (
        context.build(data, Path(cboe))[0]
        if cboe
        else {
            k: v[:n]
            for k, v in load(folder / ("context.npz" if end <= 2024 else "context_all.npz")).items()
        }
    )
    zones = structure.build(
        data["dates"], data["bars"], data["valid"], levels={k: data[k] for k in structure.LEVELS}
    )
    panel = learning.make_panel(data, zones, ctx, labels=labels)
    return Research(data, zones, ctx, panel)


def restrict(orders, data, start, end=None):
    years = data["dates"][orders.day.to_numpy(int)] // 10000
    return orders.loc[(years >= start) & (years <= (end or 9999))].reset_index(drop=True)


def forecast(env, end, variant="integrated", start=2015):
    return learning.fit_predict(env.panel, variant, start=start, end=end)


def option_overlay(env, folder, base, lag, level, end, start=2015, models=None):
    """The augmented branch never changes a clock without an available map."""
    from .options import augment

    opt = {
        k: v[: len(env.panel.dates)] for k, v in load(Path(folder) / f"options{lag}.npz").items()
    }
    panel = augment(env.panel, opt, level=level)
    if models is None:
        aug, models = learning.fit_predict(panel, "integrated", start=start, end=end)
    else:
        aug = learning.predict(panel, models)
    return combine_predictions(base, aug, opt["has"].astype(float)), models, opt


def combine_predictions(a, b, w):
    """Blend only the directional payoff arrays. Quantile diagnostics remain from A."""
    y = w[..., None, None]
    return learning.Predictions(
        a.gross + (b.gross - a.gross) * y, a.raw + (b.raw - a.raw) * y, a.distribution
    )


def evaluate_options(folder):
    from .benchdev import stats
    from .execution import Config, simulate

    env = research(folder, 2021)
    b, _ = forecast(env, 2021)
    out = []
    cols = []
    for lag in (1, 2):
        for level in ("base", "grid", "oi", "gamma"):
            if level == "base":
                p = b
            else:
                p, _, opt = option_overlay(env, folder, b, lag, level, 2021)
                cols.append(opt["has"].sum())
            orders, controls = learning.apply(env.panel, p, management="fixed", calibrated=False)
            r = simulate(env.data, orders, controls=controls)
            t = simulate(env.data, orders, Config(delay=3, slip=0.02), controls)
            df = stats(r)
            out.append(dict(lag=lag, level=level, **df, stress=round(t.summary["net"])))
    df = pd.DataFrame(out)
    print(df.to_string(index=False))
    df.to_csv(Path(folder) / "optionsdev.csv", index=False)


if __name__ == "__main__":
    import sys

    evaluate_options(sys.argv[1])
