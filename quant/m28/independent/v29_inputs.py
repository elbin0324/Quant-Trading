"""Independent voting audit for the locked repeat and auction V29 policies.

Reuses only the upstream feature construction and the prepared SPY archive.
Reconstructs paired targets, annual parameters, peer marks, slopes and entry
selection. It never submits orders, or fits alternative strategies.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..models import research
from .boundaries import cutoffs, failed
from .ledger import CENT, USD, Terms, fee, grid_prices, risk_grid, size
from .peer_audit import direct_adjust, independently_mark, residuals
from .selection import labels, refit


def forecasts(panel, annual):
    out = np.full((*panel.risk.shape, 2), np.nan)
    for year, m in annual.items():
        days = panel.dates // 10000 == int(year)
        assert panel.dates[days][0] > m["training_last"]
        x = np.stack([panel.features[k][days] for k in m["columns"]], axis=2)
        z = np.clip((x - m["mean"]) / m["scale"], -4.0, 4.0)
        b = np.array(m["coef"])[:, [2, 5]]
        components = z @ b + np.array(m["intercept"])[[2, 5]]
        out[days] = panel.risk[days, :, None] * (
            components[:, :, 1, None] + components[:, :, 0, None] * [1.0, -1.0]
        )
    return out


def market(path, dates):
    prices = np.full((len(dates), 390, 4), np.nan)
    for n, d in enumerate(dates):
        s = str(d)
        file = path / (s[:4] + "-" + s[4:6] + "-" + s[6:] + ".npy")
        if file.is_file():
            a = np.load(file, allow_pickle=False)
            if len(a):
                prices[n] = independently_mark(a)
    return prices


def masked(dates):
    """Nine calendar dates through the third Friday of each calendar quarter."""
    dt = pd.to_datetime(dates.astype(str))
    third_fridays = pd.date_range(
        dt.min().replace(day=1), dt.max() + pd.Timedelta(days=10), freq="WOM-3FRI"
    )
    quarterly = third_fridays[third_fridays.month.isin([3, 6, 9, 12])]
    days = pd.DatetimeIndex([day - pd.Timedelta(days=i) for day in quarterly for i in range(9)])
    return dt.isin(days)


def cost(spot, risk, cfg):
    p = int(round(spot * USD))
    q, _ = size(cfg.cash, 0, p, float(risk), cfg)
    return (fee(q, p + CENT, False) + fee(q, p - CENT, True) + 2 * q) / (100 * q) if q else np.inf


def votes(panel, adjusted):
    active = panel.valid & np.isfinite(adjusted).all(2)
    i, j = np.where(active)
    hurdle = np.full_like(panel.spot, np.inf)
    cfg = Terms()
    hurdle[i, j] = [cost(p, r, cfg) for p, r in zip(panel.spot[i, j], panel.risk[i, j])]
    margin = adjusted.max(2) - hurdle
    current = np.where(margin > 0, np.where(adjusted[:, :, 0] > adjusted[:, :, 1], 1, -1), 0)
    accepted = np.zeros_like(active)
    for k in range(1, len(panel.times)):
        recent = current[:, max(0, k - 2) : k]
        accepted[:, k] = (
            (current[:, k] != 0) & (recent == current[:, k, None]).any(1) & (panel.times[k] <= 359)
        )
    return current, accepted, hurdle


def auction(data, panel, current, eligible):
    bars = data["bars"]
    midpoint = (bars[:, :, 0] + bars[:, :, 3]) / 2
    choose = (
        panel.valid
        & (panel.times >= 39)
        & (panel.times <= 359)
        & (panel.dates[:, None] >= 20180101)
    )
    d, k = np.where(choose)
    t = panel.times[k]
    ref = t[:, None] - np.arange(39, 9, -1)
    outcome = t[:, None] - np.arange(9, -1, -1)
    lo, hi = cutoffs(midpoint[d[:, None], ref], bars[d[:, None], ref, 4], 0.20)
    score = failed(
        midpoint[d[:, None], outcome],
        bars[d[:, None], outcome, 3],
        bars[d[:, None], outcome, 4],
        panel.risk[d, k],
        lo,
        hi,
    )
    potential = (np.abs(score) >= 0.60) & (current[d, k] * score >= 0) & ~eligible[d, k]
    d, k, score = d[potential], k[potential], score[potential]
    cfg = Terms(risk=15_000, daily=30_000)
    prices = np.array([cost(p, r, cfg) for p, r in zip(panel.spot[d, k], panel.risk[d, k])])
    use = prices <= 0.1 * panel.risk[d, k]
    return pd.DataFrame(
        dict(
            day=d[use],
            t=panel.times[k[use]],
            side=np.sign(score[use]).astype(int),
            cost_est=prices[use],
            failure=score[use],
        )
    )


def audit(src, archive, results):
    env = research(src, 2026, cboe=archive / "m14cboe", labels=False)
    panel, data = env.panel, env.data
    del env
    times, valid, risk = risk_grid(data)
    np.testing.assert_array_equal(times, panel.times)
    np.testing.assert_array_equal(valid, panel.valid)
    np.testing.assert_allclose(risk, panel.risk, rtol=1.0e-10, atol=1.0e-10)
    panel.y = labels(grid_prices(data), data["valid"], risk, times)
    models = json.loads((results / "history" / "annual.json").read_text())
    assert sorted(map(int, models)) == list(range(2015, 2027))
    assert json.loads((results / "recent" / "annual.json").read_text()) == models
    errors = {yr: refit(panel, panel.y, m) for yr, m in models.items()}
    print("annual refit", errors, flush=True)
    raw = forecasts(panel, models)
    quotes = market(archive / "m2", panel.dates)
    roll = masked(panel.dates)
    quotes[roll] = np.nan
    innovations = residuals(quotes, times)
    adjusted, slopes = direct_adjust(panel, raw, innovations, False)
    current, eligible, hurdle = votes(panel, adjusted)
    active = np.where(current)
    change = np.column_stack((active[0], times[active[1]], current[active]))
    failures = auction(data, panel, current, eligible)
    print("votes", len(change), "auction additions", len(failures), flush=True)
    out = dict(
        training_errors=errors,
        label_cells=int(panel.y.size),
        vote_count=len(change),
        first=int(panel.dates[0]),
        last=int(panel.dates[-1]),
        features=len(panel.features),
    )
    for name, start in [("recent", 2025), ("history", 2018)]:
        path = results / name
        actual = pd.read_csv(path / "slopes.csv")
        np.testing.assert_array_equal(actual.date, panel.dates)
        np.testing.assert_allclose(actual.drop(columns="date"), slopes, rtol=1.0e-9, atol=1.0e-9)
        np.testing.assert_array_equal(pd.read_csv(path / "changes.csv.gz"), change)
        orders = pd.read_csv(path / "opportunities.csv.gz")
        i, j = np.where(eligible & (panel.dates[:, None] >= start * 10000))
        np.testing.assert_array_equal(
            orders[["day", "t", "side"]], np.column_stack((i, times[j], current[i, j]))
        )
        np.testing.assert_allclose(orders.cost_est, hurdle[i, j], atol=1e-9, rtol=1e-9)
        forecast = adjusted[i, j].max(1)
        np.testing.assert_allclose(orders.forecast, forecast, atol=1e-9, rtol=1e-9)
        rationale = pd.read_csv(path / "rationale.csv.gz")
        np.testing.assert_equal(rationale.roll_masked.to_numpy(), roll[i])
        np.testing.assert_allclose(rationale.adjusted, forecast, atol=1.0e-9, rtol=1.0e-9)
        auction_orders = pd.read_csv(path / "combined_proposals.csv.gz")
        recorded = auction_orders.loc[auction_orders.kind == "auction", failures.columns]
        expected = failures.loc[panel.dates[failures.day] >= start * 10000]
        np.testing.assert_allclose(recorded, expected, rtol=0, atol=1.0e-9)
        out[name] = dict(
            model=len(orders),
            sum_with_auction=len(auction_orders),
            auction=len(recorded),
            roll_masked_proposals=int(roll[i].sum()),
            max_published_forecast_error=float(np.abs(orders.forecast - forecast).max()),
            max_published_slope_error=float(
                np.abs(actual.drop(columns="date").to_numpy() - slopes).max()
            ),
        )
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("src", "archive", "results", "output"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    out = audit(args.src, args.archive, args.results)
    args.output.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(out, flush=True)


if __name__ == "__main__":
    main()
