"""Read-only attribution of the existing Model 6C offers and filled orders."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD, read
from quant.m5_exits import _continuous, _last_move, end
from quant.m6_verify import PERIODS
from quant.m6c_verify import CALENDAR

KEY = ["date", "s", "plan", "trigger"]
SLOT = ["date", "window"]


def means(days, dates, **measurements):
    """Point estimates and paired whole-month percentile intervals per observation."""
    months = pd.Index([d[:7] for d in days]).unique()
    index = months.get_indexer(dates.str[:7])
    if not len(index) or min(index) < 0:
        raise ValueError("Missing or out-of-period observations")
    n = len(months)
    draws = np.random.default_rng(4017).integers(n, size=(5000, n))
    sizes = np.bincount(index, minlength=n)[draws].sum(axis=1)
    if not sizes.all():
        raise ValueError("Empty bootstrap sample")
    out = {}
    for name, values in measurements.items():
        totals = np.bincount(index, weights=values, minlength=n)
        sample = totals[draws].sum(axis=1) / sizes
        out[name] = [float(np.mean(values)), *np.quantile(sample, [0.025, 0.975]).tolist()]
    return out


def fixed_mark(day, t, p, row):
    """Return the 30-minute change from a verified entry, irrespective of its actual exit."""
    i = int(t.searchsorted(row.entry_s))
    if i >= len(t) or t[i] != row.entry_s or p[i] != row.entry:
        raise ValueError(f"Entry does not match tape on {day}")
    limit = end(day, int(t[i]))
    due = t[i] + 1800
    if due >= limit:
        return "segment_end", None
    j = int(t.searchsorted(due))
    if j >= len(t) or t[j] >= limit:
        return "missing_mark", None
    cut, _ = _continuous(t, p, i, j + 1, _last_move(day, t, p, i), limit)
    if cut <= j:
        return "interruption", None
    return "observed", USD * (p[j] - p[i])


def direction(tape, trades, days):
    status = Counter()
    moves = {}
    for day, block in trades.groupby("date"):
        quotes = read(tape / f"{day}.npy")
        t, p = quotes[:, 0].astype(int), quotes[:, 1]
        for row in block.itertuples():
            reason, move = fixed_mark(day, t, p, row)
            status[reason] += 1
            if move is not None:
                moves[row.Index] = move
    move = pd.Series(moves, dtype=float)
    r = trades.loc[move.index]
    signed = move * r.side
    # Expected mark if sides were randomly reassigned within each month and window.
    # The realized side mix is retrospective. This is not a trading rule.
    exposure = r.groupby([r.date.str[:7], r.window]).side.transform("mean") * move
    return dict(
        counts=dict(status),
        long_count=int((r.side == 1).sum()),
        marks=means(
            days,
            r.date,
            indicated=signed,
            long=move,
            mix=exposure,
            incremental=signed - exposure,
            correct=0.5 + 0.5 * np.sign(signed),
        ),
    )


def offer_outcomes(offers, path):
    # The 6B file supplies only observed net labels for the same underlying triggers.
    labels = pd.read_csv(path, usecols=[*KEY, "net"])
    a = offers.merge(labels, on=KEY, validate="1:1", how="outer")
    if a.isna().any().any() or not np.isfinite(a.net).all():
        raise ValueError("Missing trigger or outcome")
    # A tick pays $1.25. Net zero is possible only on cancellation at this fee.
    a["gross"] = np.where(a.net == 0, 0, (a.net + COST).round(2))
    if (a.gross % 1.25 != 0).any():
        raise ValueError("Invalid tick increment")
    a["pred"] = a.score * USD * a.pts
    return a


def period(days, a, orders, tape):
    fast = orders[orders.scenario == "normal"]
    slow = orders[orders.scenario == "delay"][[*KEY, "entry", "exit", "side", "gross"]]
    r = fast.merge(slow, on=KEY, how="outer", validate="1:1", suffixes=("", "_slow"))
    if (
        not r.side.eq(r.side_slow).all()
        or not r.cost.eq(COST).all()
        or r.duplicated(SLOT).any()
        or not r.net.eq((r.gross - COST).round(2)).all()
    ):
        raise ValueError("Expected the same filled signals at both latencies")
    matches = a.set_index(KEY).loc[pd.MultiIndex.from_frame(r[KEY])]
    if not np.array_equal(matches[["score", "pts", "gross"]], r[["score", "pts", "gross"]]):
        raise ValueError("Forecast or execution label mismatch")

    y = a.gross / (USD * a.pts)
    qualified = a[a.score > a.threshold]
    covered = a[a.pred > COST]
    slots = pd.MultiIndex.from_frame(r[SLOT])
    # Hold traded date-windows fixed. Include even untradeable overlapping alternatives.
    pool = a.groupby(SLOT).gross.mean().loc[slots].to_numpy()
    passing = qualified.groupby(SLOT).gross.mean().loc[slots].to_numpy()
    pred = r.score * USD * r.pts
    drag = r.side * USD * (r.entry - r.trigger_mark)
    entry_effect = r.side * USD * (r.entry - r.entry_slow)
    exit_effect = r.side * USD * (r.exit_slow - r.exit)
    if not (entry_effect + exit_effect).eq(r.gross_slow - r.gross).all():
        raise ValueError("Latency decomposition")

    def totals(frame):
        return dict(
            trades=len(frame),
            gross=round(float(frame.gross.sum()), 2),
            net=round(float(frame.net.sum()), 2),
        )

    out = dict(
        scheduled=len(days),
        offers=len(a),
        cost_covered=dict(
            offers=len(covered),
            dates=covered.date.nunique(),
            slots=len(covered.drop_duplicates(SLOT)),
        ),
        offer_means=means(
            days, a.date, gross=a.gross, mse_change_vs_zero=(y - a.score) ** 2 - y**2
        ),
        actual=totals(r),
        predicted_gross=round(float(pred.sum()), 2),
        predicted_net=round(float((pred - COST).sum()), 2),
        forecast_miss=round(float((r.gross - pred).sum()), 2),
        fills_above_cost=int((pred > COST).sum()),
        trigger_to_entry_drag=float(drag.sum()),
        slower_entry_effect=float(entry_effect.sum()),
        slower_exit_effect=float(exit_effect.sum()),
        slot_means=means(
            days,
            r.date,
            pool=pool,
            threshold=passing - pool,
            first=r.gross - passing,
            gross=r.gross,
            forecast_miss=r.gross - pred,
            net=r.net,
        ),
        by_side={str(k): totals(g) for k, g in r.groupby("side")},
        by_window={str(k): totals(g) for k, g in r.groupby("window")},
        by_distance={"floor": totals(r[r.pts == 3]), "wider": totals(r[r.pts > 3])},
    )
    if tape is not None:
        out["fixed_30m"] = direction(tape, r, days)
    return out


def audit(root, tape=None):
    folder = root / "model6c"
    offers = pd.read_csv(folder / "offers.csv.gz")
    orders = pd.read_csv(folder / "ledger.csv.gz").rename(columns={"trigger_s": "trigger"})
    if not offers.date.isin(CALENDAR).all() or not orders.date.isin(CALENDAR).all():
        raise ValueError("Out-of-scope date")
    out = {}
    for stage, (start, stop) in PERIODS.items():
        days = [d for d in CALENDAR if start <= d[:4] <= stop]
        labels = root / "model6" / f"joint-scores-{stage}.csv.gz"
        a = offer_outcomes(offers[offers.date.isin(days)], labels)
        out[stage] = period(days, a, orders[orders.date.isin(days)], tape)
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    cli.add_argument("--tape", type=Path, help="Private M2 .npy folder for 30-minute marks")
    args = cli.parse_args()
    print(json.dumps(audit(args.artifacts, args.tape), indent=2, allow_nan=False))
