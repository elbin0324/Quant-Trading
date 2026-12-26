"""Independently reconstruct paired targets, prior fits, scores and the proposal funnel.

Uses the shared upstream feature builders and frozen coefficients. Re-estimation,
label generation, eligibility, projected prices and cost tests are implemented here.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .ledger import CENT, USD, grid_prices, hurdle, risk_grid


def labels(prices, valid, risk, times):
    """Compute all gross side payoffs by broadcasting 90-minute future price windows."""
    enter = times + 2
    begin = prices[:, enter, 0]
    first_gap = np.where(valid.all(1), 390, np.argmin(valid, axis=1))[:, None]
    result = np.full((*risk.shape, 3, 2), np.nan)
    clock = np.minimum(389, enter[:, None] + np.arange(90))
    for k, side in enumerate((1, -1)):
        raw = begin / CENT - side * 100 * risk
        trigger = (np.floor(raw + 1.0e-8) if side > 0 else np.ceil(raw - 1.0e-8)).astype(
            "int64"
        ) * CENT
        hits = np.zeros_like(begin)
        for a in range(0, len(prices), 128):
            sl = slice(a, a + 128)
            extreme = prices[sl, :, 2 if side > 0 else 1][:, clock]
            touched = side * (extreme - trigger[sl, :, None]) <= 0
            hits[sl] = np.where(touched.any(2), np.argmax(touched, axis=2) + enter, 390)
        for j, duration in enumerate((15, 45, 90)):
            deadline = np.minimum(enter + duration, 389)
            exit_t = np.minimum(hits, deadline)
            opening = prices[np.arange(len(prices))[:, None], exit_t, 0]
            stop_price = np.minimum(opening, trigger) if side > 0 else np.maximum(opening, trigger)
            ref = np.where(hits < deadline, stop_price, opening)
            result[:, :, j, k] = np.where(
                exit_t < first_gap, side * (ref - begin) / (USD * risk), np.nan
            )
    return result


def refit(panel, y, model):
    """Rebuild weighted normal equations with centered second moments."""
    year = model["year"]
    earlier = panel.dates // 10000 < year
    assert panel.dates[earlier][-1] == model["training_last"]
    keep = earlier[:, None] & panel.valid & np.isfinite(y).all((2, 3))
    day, j = np.where(keep)
    assert model["n_sessions"] == len(np.unique(day)) and model["n_states"] == len(j)
    groups = dict(flow=0.10, price=0.45, zones=0.8, context=0.8, joint=1.2)
    penalties = {k: groups[g] for g, names in panel.groups.items() for k in names}
    keys = model["columns"]
    assert sorted(keys) == sorted(penalties)
    penalty = np.diag([penalties[k] for k in keys])
    w = 2.0 ** ((panel.dates[day] // 10000 - year) / 4.0) / keep.sum(1)[day]
    w /= sum(w)
    x = np.empty((len(j), len(keys)))
    for i, k in enumerate(keys):
        x[:, i] = panel.features[k][day, j]
    mean = w @ x
    x -= mean
    scale = np.maximum(0.025, np.sqrt(w @ (x * x)))
    x /= scale
    np.clip(x, -4.0, 4.0, out=x)
    xbar = w @ x
    cov = x.T @ (x * w[:, None]) - np.outer(xbar, xbar)
    sides = np.clip(y[day, j], -4.0, 4.0)
    shape = np.sqrt([15, 45, 90])
    betas, bs = [], []
    for direction, lam in ((-1, 1), (1, 3)):
        z = (sides[:, :, 0] + direction * sides[:, :, 1]) / 2
        if direction < 0:
            # Pool normalized targets before estimation, algebraically
            # equivalent to pooling independent ridge outputs afterward.
            z = 0.65 * z + 0.35 * shape * (z / shape).mean(1, keepdims=True)
        bias = w @ z
        cross = x.T @ (z * w[:, None]) - np.outer(xbar, bias)
        coef = np.linalg.solve(cov + lam * penalty, cross)
        bs.extend(bias - xbar @ coef)
        betas.append(coef)
    params = dict(mean=mean, scale=scale, intercept=np.array(bs), coef=np.column_stack(betas))
    for k, a in params.items():
        np.testing.assert_allclose(a, model[k], rtol=1e-9, atol=1.0e-9, err_msg=f"{year} {k}")
    return max(float(np.abs(a - model[k]).max()) for k, a in params.items())


def costs(spot, risk):
    # Price may be non-discrete in the standardized control.
    return (
        np.fromiter(
            (hurdle(USD * float(s), float(r)) for s, r in zip(spot, risk)),
            dtype=float,
            count=len(spot),
        )
        / risk
    )


def score(panel, results, models):
    rates = []
    for yr, m in sorted(models.items()):
        i, j = np.where(
            (panel.dates[:, None] // 10000 == int(yr)) & panel.valid & (panel.times <= 359)
        )
        x = np.column_stack([panel.features[k][i, j] for k in m["columns"]])
        a = np.clip((x - m["mean"]) / m["scale"], -4.0, 4.0) @ m["coef"] + m["intercept"]
        # The side with greater gross payoff is determined solely by the sign
        # of the estimated directional term. Common value affects eligibility.
        rates.append(
            pd.DataFrame(
                dict(
                    date=panel.dates[i],
                    day=i,
                    t=panel.times[j],
                    year=int(yr),
                    spot=panel.spot[i, j],
                    risk=panel.risk[i, j],
                    side=np.where(a[:, 2] >= 0, 1, -1),
                    score=np.abs(a[:, 2]) + a[:, 5],
                    common=a[:, 5],
                    absolute=np.abs(a[:, 2]),
                )
            )
        )
    states = pd.concat(rates, ignore_index=True)
    states["cost"] = costs(states.spot, states.risk)
    states["eligible"] = states.score > states.cost
    states["bps"] = 10000 * states.risk / states.spot
    for stage, lo, hi in [("pilot", 2015, 2021), ("validation", 2022, 2024)]:
        selected = states.loc[states.eligible & states.year.between(lo, hi)].reset_index(drop=True)
        orders = pd.read_csv(results / stage / "proposals.csv.gz")
        np.testing.assert_array_equal(selected[["day", "t", "side"]], orders[["day", "t", "side"]])
        np.testing.assert_allclose(
            selected.score * selected.risk, orders.forecast_90, rtol=0, atol=1e-8
        )
        np.testing.assert_allclose(
            selected.cost * selected.risk, orders.cost_est, rtol=0, atol=1e-8
        )
    return states


def decompose(states, results):
    # Reference values use the two pilot medians. For this descriptive
    # decomposition only, do not feed the standardized values back to forecasts.
    design = states[states.year < 2022]
    s0 = float(design.spot.median())
    b0 = float(design.bps.median())
    s = np.full(len(states), s0)
    states["fixed_spot"] = states.score > costs(s, s * states.bps / 10000)
    states["fixed_bps"] = states.score > costs(states.spot, states.spot * b0 / 10000)
    states["fixed_both"] = states.score > hurdle(USD * s0, s0 * b0 / 10000) / (s0 * b0 / 10000)

    def describe(g):
        return dict(
            n=len(g),
            proposals=int(g.eligible.sum()),
            price=float(g.spot.median()),
            risk_bps=float(g.bps.median()),
            risk=float(g.risk.median()),
            fee_hurdle_R=float(g.cost.median()),
            gross_score_R=float(g.score.mean()),
            score90pct_R=float(g.score.quantile(0.9)),
            mean_abs_direction_R=float(g.absolute.mean()),
            common_R=float(g.common.mean()),
            long_choice=float((g.side > 0).mean()),
            **{
                k: float(100 * g[k].mean())
                for k in ("eligible", "fixed_spot", "fixed_bps", "fixed_both")
            },
        )

    by_year = {str(y): describe(g) for y, g in states.groupby("year")}
    sets = {}
    for name, mask in [("pilot", states.year < 2022), ("validation", states.year >= 2022)]:
        sets[name] = describe(states[mask])
        t = pd.read_csv(results / name / "base/normal/trades.csv.gz")
        selected = states[mask & states.eligible].iloc[t.order_id]
        assert np.array_equal(t.t, selected.t)
        for key, g in [("all", t), *t.groupby(t.date // 10000)]:
            w = selected if key == "all" else selected[selected.year == key]
            d = sets[name] if key == "all" else by_year[str(key)]
            d.update(
                funded=len(g),
                predicted_R=float(w.score.mean()),
                realized_R=float((g.gross / g.qty / g.risk).mean()),
                actual_cost_R=float(((g.friction + g.fees) / g.qty / g.risk).mean()),
                predicted_gross_dollars=float((w.score.to_numpy() * g.qty * g.risk).sum()),
                realized_gross_dollars=float(g.gross.sum()),
                actual_cost_dollars=float(g.friction.sum() + g.fees.sum()),
            )

    def delta(key):
        return sets["validation"][key] - sets["pilot"][key]

    actual, hold_s, hold_b, both = map(delta, ["eligible", "fixed_spot", "fixed_bps", "fixed_both"])
    out = dict(
        median_anchor_price=s0,
        median_anchor_bps=b0,
        periods=sets,
        years=by_year,
        difference_pp=dict(
            total=actual,
            normalized_score=both,
            price=(actual - hold_s + hold_b - both) / 2,
            relative_risk=(actual - hold_b + hold_s - both) / 2,
        ),
    )
    print(json.dumps({k: v for k, v in out.items() if k != "years"}, indent=2), flush=True)
    return out


def main():
    from ..models import research

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    env = research(args.folder, 2024)
    panel, data = env.panel, env.data
    del env
    times, ready, risk = risk_grid(data)
    np.testing.assert_array_equal(times, panel.times)
    np.testing.assert_array_equal(ready, panel.valid)
    np.testing.assert_allclose(risk, panel.risk, rtol=1.0e-10, atol=1.0e-10)
    y = labels(grid_prices(data), data["valid"], risk, times)
    np.testing.assert_allclose(y, panel.y, rtol=1.0e-9, atol=1.0e-9, equal_nan=True)
    print("labels checked", y.shape, np.isfinite(y).sum(), flush=True)
    models = {}
    for stage in ("pilot", "validation"):
        models.update(json.loads((args.results / stage / "models.json").read_text()))
    assert sorted(map(int, models)) == list(range(2015, 2025))
    states = score(panel, args.results, models)
    result = decompose(states, args.results)
    errors = {yr: refit(panel, y, m) for yr, m in models.items()}
    result.update(
        label_cells=int(y.size),
        valid_labels=int(np.isfinite(y).sum()),
        max_label_diff=float(np.nanmax(np.abs(y - panel.y))),
        annual_max_fit_diff=errors,
    )
    print("fit discrepancies", errors, flush=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
