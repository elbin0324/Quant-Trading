"""Cash accounting, trade frequency and uncertainty on complete calendar sessions."""

from __future__ import annotations

import numpy as np
import pandas as pd


def monthly_interval(dates, net, *, seed=2815, length=3, n=10000):
    """Circular month blocks. Account funding is held fixed, include all idle dates."""
    months, idx = np.unique(np.asarray(dates) // 100, return_inverse=True)
    n_per = np.bincount(idx)
    x = np.asarray(net, dtype=float)
    if np.any(~np.isfinite(x)) or len(months) < length:
        return [None, None]
    money = np.bincount(idx, weights=x)
    rng = np.random.default_rng(seed)
    starts = rng.integers(len(months), size=(n, (len(months) + length - 1) // length))
    draw = ((starts[:, :, None] + np.arange(length)) % len(months)).reshape(n, -1)[:, : len(months)]
    means = money[draw].sum(1) / n_per[draw].sum(1)
    return np.round(np.quantile(means, [0.025, 0.975]), 4).tolist()


def linked_metrics(daily, cash):
    """Calculate percentage drawdown, compounded returns and daily Sharpe incl. idle dates."""
    ret = daily.net.to_numpy() / (cash + daily.net.cumsum().shift(1, fill_value=0.0).to_numpy())
    eq = np.r_[cash, cash + daily.net.cumsum().to_numpy()]
    peak = np.maximum.accumulate(eq)
    np.flatnonzero(eq == peak)
    waiting = (
        np.arange(len(eq)) - np.maximum.accumulate(np.where(eq == peak, np.arange(len(eq)), 0))
    ).max()
    denom = ret.std(ddof=1)
    return dict(
        day_sharpe=round(np.sqrt(252) * ret.mean() / denom, 4) if denom > 0 else None,
        close_dd_pct=round(100.0 * (1.0 - eq / peak).max(), 3),
        underwater_days=int(waiting),
        net_return_pct=round(100.0 * (eq[-1] / cash - 1.0), 4),
        cagr_pct=round(
            100
            * (
                (eq[-1] / cash)
                ** (
                    365.25
                    / (
                        (
                            pd.Timestamp(str(daily.date.iloc[-1]))
                            - pd.Timestamp(str(daily.date.iloc[0]))
                        ).days
                        + 1
                    )
                )
                - 1
            ),
            4,
        )
        if eq[-1] > 0
        else None,
    )


def summarize(r, start, *, name, scenario, config, end=None, interval=True):
    """Slice a run funded independently from start. Never report a reset mid-path as one account."""
    d = r.daily[
        (r.daily.date >= start * 10000) & (r.daily.date < (end + 1 if end else 10000) * 10000)
    ]
    if not len(d) or d.trades.sum() != len(r.trades):
        raise ValueError("replay start/end do not match reported period")
    t = r.trades
    n = len(t)
    status = r.decisions.status.value_counts().to_dict()
    base = dict(
        name=name,
        scenario=scenario,
        start=int(d.date.iloc[0]),
        end=int(d.date.iloc[-1]),
        days=len(d),
        proposals=len(r.decisions),
        trades=n,
        active=int((d.trades > 0).sum()),
        idle=int((d.trades == 0).sum()),
        one_three=int(d.trades.between(1, 3).sum()),
        four_plus=int((d.trades > 3).sum()),
        most_trades=int(d.trades.max()),
        trades_day=round(n / len(d), 4),
        trades_active=round(n / max(1, (d.trades > 0).sum()), 4),
        entries_long=int((t.side == 1).sum()),
        stop_count=int(t.reason.isin(["stop", "trail"]).sum()),
        gap_count=int((t.gap_t >= 0).sum()),
        resolved=bool(r.summary["resolved"]),
        overrun=int(r.summary["over_risk"]),
        ambiguous=int(r.summary["ambiguous"]),
        wicks=int(r.summary["wicks"]),
        unfunded=int(status.get("unfunded", 0)),
        above_ceiling=int(status.get("excess_gross", 0)),
        floor=int(status.get("floor", 0)),
        gaps_skipped=int(status.get("missing", 0) + status.get("cancel_gap", 0)),
        risk=config.position_risk,
        day_limit=config.daily_risk,
        starting_cash=config.cash,
    )
    if not r.summary["resolved"]:
        return base | dict(net=None, ending_equity=None, marked_dd=None)
    a = t.net.to_numpy()
    gain = a[a > 0].sum()
    loss = -a[a < 0].sum()
    y = d.net.to_numpy()
    if abs(d.net.sum() - a.sum()) > 0.01 or abs(config.cash + a.sum() - d.equity.iloc[-1]) > 0.01:
        raise ValueError("unreconciled daily net")
    length = t.exit_t - t.entry_t

    def cash2(n):
        return float(round(float(n), 2))

    interval = monthly_interval(d.date, y) if interval else [None, None]
    return (
        base
        | linked_metrics(d, config.cash)
        | dict(
            gross=cash2(t.gross.sum()),
            fees=cash2(t.fees.sum()),
            friction=cash2(t.friction.sum()),
            net=cash2(a.sum()),
            ending_equity=cash2(d.equity.iloc[-1]),
            worst_day=cash2(y.min()),
            best_day=cash2(y.max()),
            worst_trade=cash2(a.min(initial=0)),
            best_trade=cash2(a.max(initial=0)),
            net_long=cash2(t.loc[t.side == 1, "net"].sum()),
            net_short=cash2(t.loc[t.side == -1, "net"].sum()),
            marked_dd=cash2(r.summary["marked_drawdown"]),
            daily_over=int((y < -(config.daily_risk + 0.001)).sum()),
            loss_minus_top5=cash2(y.sum() - d.net.nlargest(5).sum()),
            ex_best_month=cash2(y.sum() - d.net.groupby(d.date // 100).sum().max()),
            gross_to_cost=round(t.gross.sum() / max(0.01, t.fees.sum() + t.friction.sum()), 3),
            one_way_bp_left=round(1e4 * a.sum() / max(1, 2 * np.sum(t.qty * t.entry)), 4),
            break_even_extra_cents=round(100 * a.sum() / max(1, 2 * t.qty.sum()), 4),
            positive_years=int((d.net.groupby(d.date // 10000).sum() > 0).sum()),
            years=int((d.date // 10000).nunique()),
            net_day=round(y.mean(), 4),
            net_trade=round(a.mean(), 4) if n else None,
            win_pct=round(100 * (a > 0).mean(), 3) if n else None,
            pf=round(gain / loss, 4) if loss > 0 else None,
            median_hold=float(length.median()) if n else 0,
            avg_win=cash2(gain / max(1, (a > 0).sum())),
            avg_loss=cash2(-loss / max(1, (a < 0).sum())),
            low_day=interval[0],
            high_day=interval[1],
            max_notional=round((t.qty * t.entry / t.cash_before).max(), 6) if n else 0,
            exposure_pct=round(100 * length.sum() / (390.0 * len(d)), 3),
        )
    )


def per_year(r, start):
    d = r.daily[r.daily.date >= start * 10000]
    rows = []
    for yr, g in d.groupby(d.date // 10000):
        t = r.trades[r.trades.date // 10000 == yr]
        a = t.net.to_numpy()
        rows.append(
            dict(
                year=yr,
                scheduled=len(g),
                active=int((g.trades > 0).sum()),
                n=len(t),
                mean=len(t) / len(g),
                one_three=int(g.trades.between(1, 3).sum()),
                long=int((t.side > 0).sum()),
                win=round(100 * (a > 0).mean(), 2) if len(t) else None,
                gross=g.gross.sum(),
                fees=g.fees.sum(),
                impact=g.friction.sum(),
                net=g.net.sum(),
                end=g.equity.iloc[-1],
                worst=g.net.min(),
                best=g.net.max(),
                ex_best=g.net.sum() - g.net.max(),
                failed=g.equity.isna().any(),
            )
        )
    return pd.DataFrame(rows).round(4)
