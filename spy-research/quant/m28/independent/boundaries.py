"""Failed-auction boundary sensitivity, with an independent implementation of its score."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..execution import expected_cost, simulate
from ..risk import RESEARCH
from .ledger import risk_grid, tape


def cutoffs(values, shares, tail):
    def weighted(p, w):
        reached = w.cumsum(1) >= w.sum(1, keepdims=True) * tail
        return p[np.arange(len(p)), np.argmax(reached, axis=1)]

    ix = np.argsort(values, axis=1, kind="stable")
    p = np.take_along_axis(values, ix, axis=1)
    w = np.take_along_axis(shares, ix, axis=1)
    return weighted(p, w), weighted(p[:, ::-1], w[:, ::-1])


def failed(mid, close, volume, risk, lo, hi, separate=False):
    def breadth(mask, shares):
        participation = (mask * shares).sum(1) / shares.sum(1)
        return np.minimum(participation, mask.mean(1))

    earlier = np.s_[:, :5]
    later = np.s_[:, 5:]
    back = (
        (mid[later] >= lo[:, None])
        & (close[later] >= lo[:, None])
        & (mid[later] <= hi[:, None])
        & (close[later] <= hi[:, None])
    )
    score_inside = breadth(back, volume[later])
    final = close[:, -1]
    inside = (final >= lo) & (final <= hi)

    def retest(direction, edge):
        out = (direction * (mid[earlier] - edge[:, None]) > 0) & (
            direction * (close[earlier] - edge[:, None]) > 0
        )
        strength = np.minimum(breadth(out, volume[earlier]), score_inside)
        clearance = direction * (edge - final) / risk
        if separate:
            return ((strength >= 0.60) & (clearance >= 0.24)).astype(float)
        return strength * np.clip(clearance / 0.40, 0.0, 1.0)

    return np.where(inside, retest(-1, lo) - retest(1, hi), 0.0).astype("float32")


def trials(data):
    times, ok, risk = risk_grid(data)
    bars = data["bars"]
    price = bars[:, times, 3]
    costs = expected_cost(price, risk, config=RESEARCH)
    d, j = np.where(
        ok
        & (times >= 39)
        & (times <= 359)
        & (data["dates"][:, None] >= 20150101)
        & (costs <= 0.10 * risk)
    )
    t = times[j]
    r = risk[d, j]
    prices = (bars[:, :, 0] + bars[:, :, 3]) * 0.5
    reference = t[:, None] - np.arange(39, 9, -1)
    for_scores = t[:, None] - np.arange(9, -1, -1)
    sample = prices[d[:, None], reference]
    weights = bars[d[:, None], reference, 4]
    mid = prices[d[:, None], for_scores]
    close = bars[d[:, None], for_scores, 3]
    volume = bars[d[:, None], for_scores, 4]
    out = {}
    for tail, offset, alternative, label in [
        (0.20, 0, False, "original"),
        (0.15, 0, False, "wide"),
        (0.25, 0, False, "narrow"),
        (0.20, 0.05, False, "higher"),
        (0.20, -0.05, False, "lower"),
        (0.20, 0, True, "separate"),
    ]:
        low, high = cutoffs(sample, weights, tail)
        score = failed(mid, close, volume, r, low + offset * r, high + offset * r, alternative)
        take = np.abs(score) >= 0.60
        out[label] = pd.DataFrame(
            dict(day=d[take], t=t[take], side=np.sign(score[take]), risk=r[take], hold=390)
        )
    return out


def study(source):
    data = tape(source, 2024)
    controls = trials(data)
    rows = []
    for name, start, end in [("pilot", 2015, 2021), ("validation", 2022, 2024)]:
        for scenario, cfg in [
            ("normal", RESEARCH),
            ("stress", replace(RESEARCH, slip=0.02, delay=3)),
        ]:
            for variant, all_orders in controls.items():
                year = data["dates"][all_orders.day] // 10000
                orders = all_orders[(year >= start) & (year <= end)]
                r = simulate(data, orders, cfg)
                t = r.trades
                gains = r.daily.groupby(r.daily.date // 10000).net.sum().loc[start:end]
                fills = set(zip(t.date, t.t, t.side))
                if variant == "original":
                    base = fills
                common = fills & base
                row = dict(
                    period=name,
                    scenario=scenario,
                    variant=variant,
                    opportunities=len(orders),
                    trades=len(t),
                    common=len(common),
                    overlap=len(common) / len(fills | base),
                    net=t.net.sum(),
                    gross=t.gross.sum(),
                    fees=t.fees.sum(),
                    impact=t.friction.sum(),
                    dd=r.summary["marked_drawdown"],
                    minus_top5=t.net.sum() - r.daily.net.nlargest(5).sum(),
                    minus_best_year=t.net.sum() - gains.max(),
                    positive_years=int((gains > 0).sum()),
                )
                rows.append(row)
    return pd.DataFrame(rows).round(4)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tape", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    result = study(args.tape)
    result.to_csv(args.output, index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
