"""Development only. Time-ordered learning through December 2024, initial capital reset between windows."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd

from ..m28 import learning, metrics, models
from ..m28.execution import simulate
from ..m28.risk import RESEARCH
from .confirmation import plan


def test(data, orders, ctl, cfg=RESEARCH, *, windows=((2015, 2021), (2022, 2024))):
    out = []
    for start, end in windows:
        o = models.restrict(orders, data, start, end)
        for scenario, conf in [("normal", cfg), ("stress", replace(cfg, delay=3, slip=0.02))]:
            r = simulate(data, o, conf, ctl)
            m = metrics.summarize(
                r, start, name="", scenario=scenario, config=conf, end=end, interval=False
            )
            out.append(
                {
                    k: m[k]
                    for k in [
                        "start",
                        "end",
                        "scenario",
                        "days",
                        "active",
                        "trades",
                        "trades_day",
                        "median_hold",
                        "gross",
                        "net",
                        "day_sharpe",
                        "marked_dd",
                        "loss_minus_top5",
                        "positive_years",
                        "net_long",
                        "net_short",
                        "floor",
                    ]
                }
            )
    return out


def env(src, cboe, results):
    e = models.research(Path(src), 2024, cboe=Path(cboe), labels=False)
    annual = {}
    for n in ["pilot", "validation"]:
        annual.update(learning.load_models(Path(results) / n / "models.json"))
    q = learning.predict(e.panel, annual).raw[:, :, 2, :]
    return e, q


def probe(src, cboe, results):
    e, q = env(src, cboe, results)
    # Define all comparisons together. Do not look at 2025/26.
    rows = []
    variants = [
        (a, b, 390)
        for a in (
            "now",
            "repeat",
            "sequence",
            "recent",
            "vwap",
            "price",
            "recover",
            "agree",
            "neutral",
            "fade",
            "smooth",
        )
        for b in ("hold", "reverse")
    ]
    variants += [(a, b, 390) for a in ("now", "repeat") for b in ("repeat", "vwap", "dual", "soft")]
    variants += [(a, "hold", 90) for a in ("now", "repeat", "sequence", "vwap", "recover", "agree")]
    for a, b, h in variants:
        o, ctl = plan(e.panel, q, a, b, horizon=h)
        res = test(e.data, o, ctl)
        print(a, b, h, *[round(x["net"]) for x in res], flush=True)
        rows.extend(dict(entry=a, management=b, horizon=h, **x) for x in res)
    pd.DataFrame(rows).to_csv(Path(results) / "v29_confirm.csv", index=False)


if __name__ == "__main__":
    import sys

    probe(*sys.argv[1:])
