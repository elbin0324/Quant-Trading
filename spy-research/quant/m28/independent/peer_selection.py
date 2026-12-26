"""Conditional 60-method search and peer roll-window ablations through 2024."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .. import learning, models
from ..execution import simulate
from ..risk import RESEARCH
from .comparison import comparison
from .peer_audit import peers


def width(dates, days=8):
    d = pd.to_datetime(dates.astype(str))
    on_or_after_15 = 14 - d.day + 1
    first = d + pd.to_timedelta(on_or_after_15, unit="D")
    third = first + pd.to_timedelta((4 - first.weekday) % 7, unit="D")
    distance = (third - d).days
    return (d.month % 3 == 0) & (distance >= 0) & (distance <= days)


def forecasts(panel, raw, quotes):
    mask = width(panel.dates)
    np.testing.assert_array_equal(mask, peers.roll_window(panel.dates))

    def transform(remove=None, lag=1, symbol=None):
        q = quotes.copy()
        if remove is not None:
            q[remove] = np.nan
        x = peers.residuals(q, panel.times, lag=lag)
        if symbol:
            x = {k: v for k, v in x.items() if k.startswith(symbol)}
        return peers.adjust(panel, raw, x)[0]

    full = transform()
    quarter = transform(mask)
    yield "peers", full
    yield "quarter", quarter
    yield "shift1", transform(peers.roll_window(panel.dates, offset=1))
    yield "shift2", transform(peers.roll_window(panel.dates, offset=2))
    yield "width5", transform(width(panel.dates, 5))
    yield "width11", transform(width(panel.dates, 11))
    yield "lag2", transform(lag=2)
    yield "quarter_lag5", transform(mask, lag=5)
    yield "nq", transform(symbol="nq_")
    yield "rty", transform(symbol="rty_")
    # Isolate the contribution of unchanged scores on roll dates from changes
    # to moment histories, coefficient updates and subsequent re-admission.
    yield "decision_only", np.where(mask[:, None, None], raw, full)
    yield "other_days_only", np.where(mask[:, None, None], full, quarter)


def study(folder, results, quotes):
    from quant.m29.confirmation import plan

    env = models.research(folder, 2024)
    panel = env.panel
    if quotes.is_dir():
        q = peers.marks(quotes, panel.dates)[0]
    else:
        q = np.load(quotes, allow_pickle=False)
    assert q.shape == (len(panel.dates), 390, 4)
    fitted = {}
    for stage in ("pilot", "validation"):
        fitted.update(learning.load_models(results / stage / "models.json"))
    raw = learning.predict(panel, fitted).raw[:, :, 2]
    windows = {"pilot": (2015, 2021), "validation": (2022, 2024), "peer_period": (2020, 2024)}
    conditions = {"normal": RESEARCH, "stress": replace(RESEARCH, delay=3, slip=0.02)}
    tracks = {(p, s): {} for p in windows for s in conditions}
    details = []

    def collect(name, orders, ctl):
        for p, (lo, hi) in windows.items():
            o = models.restrict(orders, env.data, lo, hi)
            for s, cfg in conditions.items():
                book = simulate(env.data, o, cfg, ctl)
                date = book.daily.date
                df = book.daily.loc[date.between(lo * 10000, (hi + 1) * 10000 - 1)].set_index(
                    "date"
                )
                tracks[p, s][name] = df.net
                if name.startswith(("repeat_", "smooth_")):
                    annual = df.net.groupby(df.index // 10000).sum()
                    group = book.trades
                    details.append(
                        dict(
                            period=p,
                            scenario=s,
                            name=name,
                            n=len(group),
                            net=df.net.sum(),
                            gross=df.gross.sum(),
                            top5_removed=df.net.sum() - df.net.nlargest(5).sum(),
                            best_year_removed=df.net.sum() - annual.max(),
                            net_long=group[group.side == 1].net.sum(),
                            net_short=group[group.side == -1].net.sum(),
                            dd=book.summary["marked_drawdown"],
                            **{str(yr): v for yr, v in annual.items()},
                        )
                    )

    base = pd.read_csv(results / "v29_confirm.csv")
    names = base[["entry", "management", "horizon"]].drop_duplicates()
    for a, b, h in names.itertuples(index=False, name=None):
        collect(f"{a}_{b}_{h}", *plan(panel, raw, a, b, horizon=h))
    print("replayed", len(names), "base choices", flush=True)
    for label, score in forecasts(panel, raw, q):
        for entry in ("repeat", "smooth"):
            collect(entry + "_" + label, *plan(panel, score, entry, "reverse"))
    focus = ["repeat_quarter", "smooth_quarter"]
    report = {}
    for (window, assumptions), book in tracks.items():
        z = pd.DataFrame(book)
        assert len(z.columns) == 60
        x = {"cash": comparison(z, focus)}
        for ref in ("repeat_reverse_390", "repeat_peers", "repeat_decision_only"):
            x[ref] = comparison(z, focus, ref)
        report[window + "_" + assumptions] = x
        print(
            window,
            assumptions,
            x["cash"]["statistics"]["repeat_quarter"],
            x["repeat_reverse_390"]["statistics"]["repeat_quarter"],
            flush=True,
        )
    return report, pd.DataFrame(details).round(2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("folder", "results", "quotes", "output"):
        p.add_argument(field, type=Path)
    args = p.parse_args()
    report, details = study(args.folder, args.results, args.quotes)
    args.output.with_suffix(".json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    args.output.with_suffix(".csv").write_text(details.to_csv(index=False))


if __name__ == "__main__":
    main()
