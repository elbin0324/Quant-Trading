"""Perturb the auction boundaries without changing roll-masked repeat/reverse signals."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .. import learning, models
from ..execution import simulate
from ..risk import RESEARCH
from .boundaries import trials
from .comparison import bootstrap
from .peer_audit import peers


def join(primary, control, auction):
    d = auction.day.to_numpy()
    t = auction.t.to_numpy()
    excluded = np.where(auction.side > 0, control["exit_long"][d, t], control["exit_short"][d, t])
    absent = ~np.isin(390 * d + t, 390 * primary.day + primary.t)
    selected = auction[absent & ~excluded].assign(origin="auction")
    both = pd.concat([primary.assign(origin="model"), selected])
    return both.sort_values(["day", "t"], ignore_index=True)


def study(folder, results, quotes):
    from quant.m29.confirmation import plan

    e = models.research(folder, 2024)
    annual = {}
    for stage in ["pilot", "validation"]:
        annual.update(learning.load_models(results / stage / "models.json"))
    raw = learning.predict(e.panel, annual).raw[:, :, 2]
    marks = (
        peers.marks(quotes, e.panel.dates)[0]
        if quotes.is_dir()
        else np.load(quotes, allow_pickle=False)
    )
    q, _ = peers.score(e.panel, raw, marks, mask_roll=True)
    orders, ctl = plan(e.panel, q, "repeat", "reverse")
    proposals = trials(e.data)
    output = []
    for label, lo, hi in [("pilot", 2015, 2021), ("validation", 2022, 2024)]:
        for scenario, cfg in [
            ("normal", RESEARCH),
            ("stress", replace(RESEARCH, slip=0.02, delay=3)),
        ]:
            ref = simulate(e.data, models.restrict(orders, e.data, lo, hi), cfg, ctl)
            use = (ref.daily.date // 10000).between(lo, hi)
            ix = ref.daily.date[use].to_numpy()
            baseline = ref.daily.net[use]
            for variant, auction in proposals.items():
                o = models.restrict(join(orders, ctl, auction), e.data, lo, hi)
                book = simulate(e.data, o, cfg, ctl)
                active = o.origin.iloc[book.trades.order_id].to_numpy() == "auction"
                diff = book.daily.net[use] - baseline
                samples = bootstrap(ix, diff.to_numpy()[:, None])[:, 0]
                bound = np.quantile(samples, [0.025, 0.975]) * len(ix)
                annual = diff.groupby(ix // 10000).sum()
                x = book.trades[active]
                s = set(zip(x.date, x.t, x.side))
                if variant == "original":
                    names = s
                output.append(
                    dict(
                        period=label,
                        scenario=scenario,
                        variant=variant,
                        n=len(book.trades),
                        auctions=int(active.sum()),
                        overlap=len(s & names) / len(s | names),
                        baseline=baseline.sum(),
                        net=book.trades.net.sum(),
                        delta=diff.sum(),
                        gain_without_best5=diff.sum() - diff.nlargest(5).sum(),
                        gain_without_best_year=diff.sum() - annual.max(),
                        count_better_years=int((annual > 0).sum()),
                        lower=bound[0],
                        upper=bound[1],
                        dd=book.summary["marked_drawdown"],
                    )
                )
    return pd.DataFrame(output).round(3)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "results", "quotes", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    result = study(args.folder, args.results, args.quotes)
    result.to_csv(args.output, index=False)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
