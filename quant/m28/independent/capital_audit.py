"""Independent cent accounting for dynamic budgets, leveraged holdings and closing signals."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .ledger import USD, Terms, fee, grid_prices, half_up, replay


def terms(cfg):
    return Terms(
        delay=cfg.delay,
        slip=half_up(100 * cfg.slip),
        risk=half_up(100 * cfg.position_risk),
        daily=half_up(100 * cfg.daily_risk),
        hold=390,
        cash=half_up(100 * cfg.cash),
        floor=half_up(100 * cfg.floor),
        gross_limit=cfg.gross_limit,
        compound=cfg.compound,
        participation=cfg.participation,
        maintenance=cfg.maintenance,
        stop_slip=half_up(100 * cfg.stop_slip),
    )


def reconcile(data, prices, orders, controls, cfg, start):
    from quant.m28.execution import simulate
    from quant.m29.capital import path_risk

    source = simulate(data, orders, cfg, controls)
    book = replay(data, prices, orders, terms(cfg), start, controls)
    for name, df in book.items():
        official = getattr(source, name)
        if name == "daily":
            official = official[official.date >= start * 10000].reset_index(drop=True)
        pd.testing.assert_frame_equal(
            official[df.columns],
            df,
            check_dtype=False,
            check_exact=False,
            rtol=0,
            atol=1.0e-8,
            obj=name,
        )
    stats = path_risk(source, cfg, start)
    t = book["trades"].astype({"qty": int, "entry_t": int, "exit_t": int})
    d = book["daily"]
    used = t.qty * t.entry / t.cash_before
    day_budget = [terms(cfg).day_limit(half_up(100 * op)) / 100 for op in d.equity - d.net]
    risk_budget = [
        half_up(cfg.position_risk * 100 * cash / cfg.cash) / 100 for cash in t.cash_before
    ]
    assert int((-d.net > day_budget).sum()) == stats["daily_over"]
    assert int((-t.net > risk_budget).sum()) == stats["planned_loss_over"]
    assert (t.reserve <= risk_budget).all()
    assert int(t.margin_hit.sum()) == stats["maintenance_hits"]
    m = data["bars"][:, :, 4]
    # Diagnostics use realized volumes AFTER the fact, never to set size.
    entry_ratio = t.qty / m[t.day, t.entry_t]
    exit_ratio = t.qty / m[t.day, t.exit_t]
    prior_volume = np.mean(
        m[t.day.to_numpy()[:, None], t.t.to_numpy()[:, None] - np.arange(5)], axis=1
    )
    caps = np.floor(prior_volume * cfg.participation + 1.0e-8)
    if cfg.participation:
        assert (t.qty <= caps).all()
    output = dict(
        verified=True,
        proposals=len(orders),
        trades=len(t),
        fills=len(book["fills"]),
        days=len(d),
        gross=round(float(t.gross.sum()), 2),
        net=round(float(t.net.sum()), 2),
        final=float(d.equity.iloc[-1]),
        marked_dd=float(d.marked_drawdown.max()),
        min_equity=round(float(np.minimum(cfg.cash, (t.cash_before + t.min_mark).min())), 2),
        median_multiple=round(float(used.median()), 4),
        max_multiple=round(float(used.max()), 4),
        shorts=int(t.side.lt(0).sum()),
        bound_volume=int((t.qty == caps).sum()),
        entry_above_pct=int((entry_ratio > cfg.participation).sum()),
        exit_above_pct=int((exit_ratio > cfg.participation).sum()),
        entry_above_1pct=int((entry_ratio > 0.01).sum()),
        exit_above_1pct=int((exit_ratio > 0.01).sum()),
        max_entry_pct=round(100 * float(entry_ratio.max()), 3),
        max_exit_pct=round(100 * float(exit_ratio.max()), 3),
        actual_maintenance=stats["maintenance_hits"],
        reported_3pct_breach=stats["gap3_maintenance"],
        unfunded=int((book["decisions"].status == "unfunded").sum()),
        permanent=int((book["decisions"].status == "floor").sum()),
        last_trade=int(t.date.iloc[-1]),
        floor_shock_3pct=stats["gap3_floor"],
    )
    for magnitude in [1, 3, 5]:
        moved = t.entry * (1 - t.side * magnitude / 100)
        # Recalculate the short/long sale reserve at the shocked price. Include
        # adverse stop impact, regardless of whether the original path stopped.
        extra = cfg.slip + cfg.stop_slip
        settled_fee = (
            np.array(
                [
                    fee(q, int(round(entry * USD)) + s * round(cfg.slip * USD), s < 0)
                    + fee(q, (p - s * extra) * USD, s > 0)
                    for q, s, entry, p in zip(t.qty, t.side, t.entry, moved)
                ]
            )
            / 100
        )
        equity = (
            t.cash_before
            - used * t.cash_before * magnitude / 100
            - settled_fee
            - t.qty * (extra + cfg.slip)
        )
        breach = equity < cfg.maintenance * t.qty * moved
        output[f"shock{magnitude}_short"] = int((breach & t.side.lt(0)).sum())
        output[f"shock{magnitude}_long"] = int((breach & t.side.gt(0)).sum())
    return output


def study(folder, results):
    from quant.m28 import learning, models
    from quant.m29.capital import ASSUMPTIONS, PROFILES
    from quant.m29.confirmation import plan

    env = models.research(folder, 2024, labels=False)
    raw = {}
    for k in ("pilot", "validation"):
        raw.update(learning.load_models(results / k / "models.json"))
    q = learning.predict(env.panel, raw).raw[:, :, 2, :]
    data = env.data
    prices = grid_prices(data)
    rows = []
    for method in ("repeat", "smooth"):
        o, ctl = plan(env.panel, q, entry=method, exit="reverse")
        orders = models.restrict(o, data, 2018, 2024)
        for profile in ("below_two", "three", "three_no25"):
            for scenario, kwargs in ASSUMPTIONS.items():
                cfg = replace(PROFILES[profile], **kwargs)
                row = reconcile(data, prices, orders, ctl, cfg, 2018)
                print(
                    method,
                    profile,
                    scenario,
                    row["net"],
                    row["marked_dd"],
                    row["actual_maintenance"],
                    row["shock3_short"],
                    row["shock3_long"],
                    row["entry_above_pct"],
                    row["exit_above_pct"],
                    flush=True,
                )
                rows.append(dict(method=method, profile=profile, scenario=scenario, **row))
    return pd.DataFrame(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "results", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    result = study(args.folder, args.results)
    result.to_csv(args.output, index=False)


if __name__ == "__main__":
    main()
