"""Post-lock V29 performance attribution, bar sensitivity and matched exits."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ..m28.execution import matched, simulate
from ..m28.execution.audit import alter
from ..m28.learning import make_panel
from ..m28.metrics import monthly_interval
from ..m28.risk import RESEARCH
from ..m28.suite import write
from ..m28.tape import load


def stats(trades, selector):
    t = trades[selector]
    returns = t.net / (t.qty * t.risk)
    a = t.net.to_numpy()
    wins = a > 0
    return dict(
        n=len(t),
        net=a.sum(),
        gross=t.gross.sum(),
        cost=(t.fees + t.friction).sum(),
        win_pct=100 * wins.mean(),
        avg_win=t.net[wins].mean(),
        avg_loss=t.net[a < 0].mean(),
        forecast_r=(t.adjusted / t.risk).mean(),
        gross_90r=t.label_90r.mean(),
        gross_r=(t.gross / (t.qty * t.risk)).mean(),
        cost_r=((t.fees + t.friction) / (t.qty * t.risk)).mean(),
        net_r=returns.mean(),
        stopped_pct=100 * t.reason.eq("stop").mean(),
        pulled_pct=100 * (t.max_mark >= t.qty * t.risk).mean(),
        peak_r=(t.max_mark / (t.qty * t.risk)).mean(),
    )


def analyze(data, alt, p, out):
    summary = []
    markets = []
    exits = []
    paths = []
    paired = []
    wick_rows = []
    for stage in ("pilot", "validation", "recent", "history"):
        src = out / stage
        t = pd.read_csv(src / "primary/normal/trades.csv.gz", float_precision="round_trip")
        x = pd.read_csv(src / "rationale.csv.gz").iloc[t.order_id].reset_index(drop=True)
        t["adjusted"] = x.adjusted
        d = t.day.to_numpy()
        i = np.searchsorted(p.times, t.t.to_numpy())
        s = np.where(t.side == 1, 0, 1)
        t["risk"] = p.risk[d, i]
        t["label_90r"] = p.y[d, i, 2, s]
        t["amount"] = t.qty * t.risk
        t["origin"] = x.level
        t["visits"] = x.tests
        t["rank"] = t.groupby("date").cumcount() + 1
        detail = []
        for field in ("side", "rank", "reason", "origin"):
            for k in t[field].unique():
                detail.append(
                    dict(period=stage, feature=field, value=str(k), **stats(t, t[field] == k))
                )
        for year in np.unique(t.date // 10000):
            detail.append(
                dict(period=stage, feature="year", value=year, **stats(t, t.date // 10000 == year))
            )
        detail.append(dict(period=stage, feature="all", value="all", **stats(t, t.day >= 0)))
        summary.extend(detail)
        # Passive comparison from first regular-session open to last minute close,
        # no dividends, idle interest or transaction costs. Hold through overnight.
        daily = pd.read_csv(src / "primary/normal/daily.csv")
        idx = daily.day.to_numpy()
        a = data["bars"][idx[0], 0, 0]
        c = data["bars"][idx, -1, 3]
        count = int(30000 // a)
        proceeds = 30000 + count * (c - a)
        peak = np.maximum.accumulate(np.r_[30000, proceeds])[1:]
        markets.append(
            dict(
                period=stage,
                shares=count,
                start=a,
                end=c[-1],
                net=proceeds[-1] - 30000,
                ret=100 * (proceeds[-1] / 30000 - 1),
                close_dd=100 * np.max(1 - proceeds / peak),
            )
        )
        # Read no future values when reconstructing controls, which each apply
        # only at the corresponding closed clock in the original ledger.
        change = pd.read_csv(src / "changes.csv.gz")
        ctrl = {}
        for side, key in [(1, "exit_short"), (-1, "exit_long")]:
            rev = change.loc[change.side == side]
            mask = np.zeros_like(data["valid"])
            mask[rev.day, rev.t] = True
            ctrl[key] = mask
        orders = pd.read_csv(src / "opportunities.csv.gz")
        orders.risk = p.risk[orders.day.to_numpy(), np.searchsorted(p.times, orders.t)]
        paths_base = simulate(data, orders, RESEARCH, ctrl)
        np.testing.assert_allclose(paths_base.trades.net, t.net, atol=0.0001)
        t = paths_base.trades
        f = pd.read_csv(src / "summary.csv")
        for name in ("primary", "hold", "timeout", "full1", "half1", "thirds", "trail"):
            plan = alter(t, name) if name in ("full1", "half1", "thirds", "trail") else t
            if name == "timeout":
                plan = plan.assign(hold=90)
            ctl = {} if name in ("hold", "timeout") else ctrl
            m = matched(data, plan, RESEARCH, ctl).paths
            if not m.status.eq("filled").all():
                raise ValueError("matched position unresolved")
            diff = (m.net - t.net).sum()
            actual = f.loc[(f.name == name) & (f.scenario == "normal"), "net"].iloc[0]
            exits.append(
                dict(
                    period=stage,
                    variant=name,
                    identical_entries=int(len(t)),
                    matched_gross_change=(m.gross - t.gross).sum(),
                    same_entry_change=diff,
                    funded_net=actual,
                    funded_change=actual - t.net.sum(),
                    opportunity_and_sizing=actual - t.net.sum() - diff,
                    targets=m.reason.str.startswith("target").sum(),
                    ambiguous=m.ambiguous.sum(),
                )
            )
        for row in t.itertuples():
            a, b = int(row.entry_t), int(row.exit_t)
            if row.reason != "stop":
                continue
            bar = data["bars"][row.day, b]
            other = alt["bars"][row.day, b]
            pos = 2 if row.side > 0 else 1
            hits = row.side * (other[pos] - row.initial_stop) <= 1e-8
            confirm = row.side * (bar[3] - row.initial_stop) <= 1e-8
            wick_rows.append(
                dict(
                    period=stage,
                    date=row.date,
                    minute=b,
                    side=row.side,
                    order_id=row.order_id,
                    covered=(20230103 <= row.date <= 20260409 and alt["valid"][row.day, b]),
                    stop=row.initial_stop,
                    bar_extreme=bar[pos],
                    alt_extreme=other[pos],
                    alt_reached=bool(hits),
                    close_reached=bool(confirm),
                    net=row.net,
                    unusual=bool(
                        bar[1] > max(bar[0], bar[3]) * 1.01 or bar[2] < min(bar[0], bar[3]) * 0.99
                    ),
                )
            )
        account_panel = pd.read_csv(src / "sessions.csv.gz")
        for case in ("normal", "stress"):
            for first, second in [
                ("combined", "primary"),
                ("primary", "raw"),
                ("primary", "unmasked"),
                ("primary", "hold"),
            ]:
                panel = account_panel[account_panel.scenario == case]
                series = panel[panel.name.isin([first, second])].pivot(
                    index="date", columns="name", values="net"
                )
                money = series[first] - series[second]
                if len(money) != len(daily) or money.isna().any():
                    raise ValueError("unpaired")
                low, high = monthly_interval(series.index.to_numpy(), money.to_numpy())
                paired.append(
                    dict(
                        period=stage,
                        scenario=case,
                        first=first,
                        second=second,
                        delta=money.sum(),
                        ex5=money.sum() - money.nlargest(5).sum(),
                        low=low,
                        high=high,
                    )
                )
        # Embedded UI data use signed deviations in basis points from entry, no
        # raw tape. Never include a close from the exit bar or an intrabar high.
        if stage in ("history", "recent"):
            for row in t.itertuples():
                b = data["bars"][row.day, row.entry_t : row.exit_t, 3]
                price = paths_base.fills.loc[
                    (paths_base.fills.order_id == row.order_id) & (paths_base.fills.leg == 1),
                    "reference",
                ].iloc[0]
                path = np.r_[row.entry, b, price]
                seen = np.r_[True, data["valid"][row.day, row.entry_t : row.exit_t], True]
                marks = np.rint(row.side * 1e4 * (path / row.entry - 1)).astype(int)
                paths.append(
                    dict(
                        period=stage,
                        order_id=row.order_id,
                        bp=" ".join(
                            (str(x) if ok else "?" for x, ok in zip(marks, seen, strict=True))
                        ),
                    )
                )
    for key, items in [
        ("market", markets),
        ("diagnostics", summary),
        ("stops", wick_rows),
        ("matched", exits),
        ("paired", paired),
        ("paths", paths),
    ]:
        write(pd.DataFrame(items), out / (key + ".csv.gz" if key == "paths" else key + ".csv"))


if __name__ == "__main__":
    src, out = map(Path, sys.argv[1:])
    data = load(src / "all.npz")
    analyze(data, load(src / "alternate.npz"), make_panel(data), out)
