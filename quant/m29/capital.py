"""Higher exposure research on identical signals. No live execution functionality.

Fractional budgets apply to the current balance for a trade and the opening
balance for its session. A breach of modeled maintenance invalidates a path for
use. The hypothetical account settles its current position and denies new ones.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd

from ..m28 import metrics
from ..m28.execution import Config, simulate
from ..m28.risk import RESEARCH


def fractional(multiple: float, allowance: float, floor: float = 25_000.0, *, participation=0.005):
    """Allowance is a fraction of equity, e.g., .005 risks up to 0.5 percent."""
    if not 0 < allowance <= 0.25:
        raise ValueError("invalid research allowance")
    return Config(
        position_risk=round(30_000.0 * allowance, 2),
        daily_risk=round(60_000.0 * allowance, 2),
        floor=floor,
        compound=True,
        gross_limit=multiple,
        participation=participation,
        maintenance=0.30 if multiple > 1.9 else (0.5 if multiple > 1 else 0.0),
    )


PROFILES = {
    "fixed75": Config(),
    "fixed150": RESEARCH,
    "one": fractional(1, 0.005),
    "one_wide": fractional(1, 0.01),
    "below_two": fractional(1.8, 0.009),
    "two": fractional(2, 0.01),
    "three": fractional(3, 0.015),
    "three_wide": fractional(3, 0.03),
    "three_no25": fractional(3, 0.015, 2_000),
    "three_wide_no25": fractional(3, 0.03, 2_000),
    "three_thin": fractional(3, 0.015, 2_000, participation=0.001),
}
ASSUMPTIONS = {
    "normal": {},
    "stress": dict(delay=3, slip=0.02),
    "severe": dict(delay=3, slip=0.04, stop_slip=0.05),
}


def path_risk(book, cfg, start, end=None):
    """Additional risks for one resolved path. Liquidation scenarios are independent shocks."""
    t = book.trades
    d = book.daily.loc[
        (book.daily.date >= start * 10000) & (book.daily.date < ((end or 9999) + 1) * 10000)
    ]
    opening = d.equity - d.net
    daily_loss = (
        np.floor(100 * cfg.daily_risk * opening / cfg.cash + 0.5 + 1e-8) / 100
        if cfg.compound
        else cfg.daily_risk
    )
    planned = (
        np.floor(100 * cfg.position_risk * t.cash_before / cfg.cash + 0.5 + 1e-8) / 100
        if cfg.compound
        else pd.Series(cfg.position_risk, index=t.index)
    )
    dd = book.decisions
    t_floor = dd.loc[dd.status == "floor", "date"]
    last = int(t.date.iloc[-1]) if len(t) else None
    tail = dd.loc[dd.date > last] if last else dd
    margin = t.loc[t.margin_hit == 1, "date"]
    low = t.cash_before + t.min_mark
    low_equity = min(cfg.cash, float(low.min()) if len(t) else cfg.cash)
    gross = t.qty * t.entry / t.cash_before
    shock1 = gross * 0.01
    shock3 = gross * 0.03
    # If price moves adversely by 3% immediately after entry, mark a full-size
    # liquidation ignoring stop execution. Add opening and closing costs at base.
    immediate = t.cash_before - 0.03 * t.qty * t.entry - t.fees - t.friction
    requirement = cfg.maintenance * t.qty * t.entry * (1 - t.side * 0.03)
    # Actual maintenance may change without warning. This is only a thought experiment.
    if len(t) and (t.reserve > planned * t.weight + 0.011).any():
        raise RuntimeError("trade sizing violation")
    if (
        len(t)
        and (
            (t.qty * t.entry)
            > t.cash_before * cfg.gross_limit * t.weight * t.notional_weight
            + 1e-6
            + cfg.slip * t.qty
        ).any()
    ):
        raise RuntimeError("gross cap violation")
    if not book.summary["resolved"]:
        raise RuntimeError("unsettled path")
    return dict(
        compound=cfg.compound,
        cap=cfg.gross_limit,
        liquidity_pct=100 * cfg.participation,
        capital_floor=cfg.floor,
        maintenance=cfg.maintenance,
        minimum_mark=round(low_equity, 2),
        median_used=round(float(gross.median()), 4) if len(t) else None,
        highest_risk_pct=round(float((100 * t.reserve / t.cash_before).max()), 4)
        if len(t)
        else None,
        planned_loss_over=int((t.net < -planned * t.weight - 0.001).sum()),
        daily_over=int((d.net < -(daily_loss + 0.001)).sum()),
        halt_first=int(t_floor.iloc[0]) if len(t_floor) else None,
        below_25k=int((low < 25_000.0).sum()),
        below_half=int((low < cfg.cash / 2).sum()),
        last_funded=last,
        later_unfunded=int(tail.status.isin(["floor", "unfunded"]).sum()),
        maintenance_hits=len(margin),
        first_margin=int(margin.iloc[0]) if len(margin) else None,
        gap1_risk_pct=round(100 * float(shock1.max()), 3) if len(t) else 0.0,
        gap3_risk_pct=round(100 * float(shock3.max()), 3) if len(t) else 0.0,
        gap3_maintenance=int((immediate < requirement).sum()),
        gap3_floor=int((immediate < cfg.floor).sum()),
        over_million=int((d.equity >= 1e6).any()),
        compounded_bp=round(float(1e4 * np.log(d.equity.iloc[-1] / cfg.cash) / len(d)), 4)
        if d.equity.iloc[-1] > 0
        else None,
        required_bp=round(float(1e4 * np.log(1e6 / cfg.cash) / len(d)), 4),
    )


def grid(data, orders, controls, start, end, *, profiles=PROFILES, assumptions=ASSUMPTIONS):
    from ..m28.models import restrict

    orders = restrict(orders, data, start, end)
    out = []
    days = []
    for name, base in profiles.items():
        for scenario, assume in assumptions.items():
            cfg = replace(base, **assume)
            book = simulate(data, orders, cfg, controls)
            m = metrics.summarize(
                book, start, name=name, scenario=scenario, config=cfg, end=end, interval=True
            )
            out.append(m | path_risk(book, cfg, start, end))
            d = book.daily
            d = d.loc[(d.date // 10000 >= start) & (d.date // 10000 <= end)]
            days.append(d.assign(name=name, scenario=scenario))
    return pd.DataFrame(out), pd.concat(days, ignore_index=True)


def dev(src, cboe, results):
    from pathlib import Path

    from .confirmation import plan
    from .probe import env

    e, q = env(src, cboe, results)
    results = Path(results)
    out = []
    years = []
    for method in ("now", "repeat", "smooth"):
        o, ctl = plan(e.panel, q, method, "reverse")
        for period, start, end in (
            ("pilot", 2015, 2021),
            ("validation", 2022, 2024),
            ("combined", 2018, 2024),
        ):
            m, d = grid(e.data, o, ctl, start, end)
            out.append(m.assign(method=method, period=period))
            s = d.groupby(["name", "scenario", d.date // 10000]).agg(
                net=("net", "sum"), trades=("trades", "sum"), equity=("equity", "last")
            )
            years.append(s.reset_index().assign(method=method, period=period))
            print(period, method, "done", flush=True)
    pd.concat(out, ignore_index=True).to_csv(results / "v29_risks.csv", index=False)
    pd.concat(years, ignore_index=True).to_csv(results / "v29_risks_years.csv", index=False)


if __name__ == "__main__":
    import sys

    dev(*sys.argv[1:])
