"""Separate notional and loss limits, adjusting forecast hurdle versus fixed sizing."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .benchdev import stats
from .context import prices
from .execution import Config, expected_cost, simulate
from .models import forecast, research
from .risk import AGGRESSIVE, RESEARCH


def propose(panel, pred, *, config=Config(), max_notional=1.0, reference=True):
    # The signal-cost model and the actual account have separate objects.
    # Use the intended cap and starting capital for the planned per-share charge.
    p = pred.raw[:, :, 2]
    fee = expected_cost(panel.spot, panel.risk, 1, config, notional_weight=max_notional)
    if reference:
        threshold = np.maximum(expected_cost(panel.spot, panel.risk), fee)
    else:
        threshold = fee
    valid = panel.valid & (panel.times <= 359) & (np.max(p, 2) > threshold) & np.isfinite(p).all(2)
    d, k = np.where(valid)
    side = np.argmax(p[d, k], axis=1)
    score = p[d, k, side]
    return pd.DataFrame(
        dict(
            day=d,
            t=panel.times[k],
            side=1 - 2 * side,
            risk=panel.risk[d, k],
            hold=90,
            notional_weight=np.broadcast_to(max_notional, panel.spot.shape)[d, k],
            forecast=score,
            cost_est=fee[d, k],
            hurdle=threshold[d, k],
            expected_net=score - fee[d, k],
            spot=panel.spot[d, k],
        )
    )


def main(folder):
    env = research(folder, 2021)
    pred, _ = forecast(env, 2021)
    sig = prices(env.data)[-1][:, None]
    out = []
    for cfg in [Config(), RESEARCH, AGGRESSIVE]:
        for idx, cap in enumerate((1.0, np.minimum(1.0, 0.01 / sig))):
            for frozen in [True, False]:
                o = propose(env.panel, pred, config=cfg, max_notional=cap, reference=frozen)
                r = simulate(env.data, o, cfg)
                s = simulate(env.data, o, replace(cfg, slip=0.02, delay=3))
                a = stats(r)
                t = r.trades
                out.append(
                    dict(
                        cap=cfg.position_risk,
                        adjusted=idx,
                        reference=frozen,
                        **a,
                        stress=round(s.summary["net"]),
                        stress_dd=round(s.summary["marked_drawdown"]),
                        over_risk=round(t.over_risk.sum()),
                        avg_reserve=round(t.reserve.mean(), 2),
                        one_three=round(
                            r.daily[r.daily.date >= 20150101].trades.between(1, 3).mean(), 2
                        ),
                        notional=round((t.qty * t.entry / t.cash_before).mean(), 3),
                    )
                )
    df = pd.DataFrame(out)
    print(
        df[
            [
                "cap",
                "adjusted",
                "reference",
                "trades",
                "rate",
                "one_three",
                "net",
                "dd",
                "sharpe",
                "stress",
                "no5",
                "notional",
            ]
        ].to_string(index=False)
    )
    df.to_csv(folder / "sizingdev.csv", index=False)


if __name__ == "__main__":
    import sys

    main(Path(sys.argv[1]))
