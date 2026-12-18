"""Attribute the original and adaptive M7 refits at ordinary speed, without changing entries."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD, read
from quant.m5_exits import _continuous, _last_move, end
from quant.m6_account import STAGES
from quant.m6c_verify import CALENDAR
from quant.m7_account import summary
from quant.m7_exit import BUFFER, distance
from tools.m7_alternatives import paths, width
from tools.m7_diagnosis import means

POLICIES = ("original_refit", "adaptive_refit")


def money(x):
    return round(float(x), 2)


def totals(a):
    lost = a.net < 0
    return dict(
        n=len(a),
        losses=int(lost.sum()),
        gross_losses=int((a.gross < 0).sum()),
        cost_only=int((lost & (a.gross >= 0)).sum()),
        forecast_net=money(a.score.sum()),
        gross=money(a.gross.sum()),
        cost=money(a.cost.sum()),
        net=money(a.net.sum()),
        losing_net=money(a.net[lost].sum()),
        winning_net=money(a.net[~lost].sum()),
    )


def ledger(a, days):
    """Keep the exit reason, net result and sign of gross dollars separate."""
    lost = a.net < 0
    stop = a[a.reason == "stop"]
    slip = stop.gross + USD * stop.pts
    risk = USD * a.pts
    b = a[a.plan == "break"]
    by_side = np.where(b.side == b.d, "follow", "fade")
    best = a.groupby("date").net.sum().nlargest(2)
    return dict(
        **totals(a),
        scheduled=len(days),
        active=a.date.nunique(),
        gross_flat=int((a.gross == 0).sum()),
        forecast_gross=money((a.score + a.cost).sum()),
        error=money((a.net - a.score).sum()),
        per_fill=means(days, a.date, gross=a.gross, net=a.net, error=a.net - a.score),
        mean_loss=money(a.net[lost].mean()),
        mean_win=money(a.net[~lost].mean()),
        mean_cost_fraction=float((a.cost / risk).mean()),
        worst_trade=money(a.net.min()),
        best_days={k: money(v) for k, v in best.items()},
        net_without_best_two=money(a.net.sum() - best.sum()),
        by_exit={k: totals(v) for k, v in a.groupby("reason")},
        by_plan={k: totals(v) for k, v in a.groupby("plan")},
        by_quality={k: totals(v) for k, v in a.groupby("quality")},
        by_year={k: totals(v) for k, v in a.groupby(a.date.str[:4])},
        breaks={k: totals(v) for k, v in b.groupby(by_side)},
        stopped=dict(
            median_seconds=float((stop.exit_s - stop.entry_s).median()),
            within_60s=int((stop.exit_s - stop.entry_s <= 60).sum()),
            within_300s=int((stop.exit_s - stop.entry_s <= 300).sum()),
            worse_than_planned=int((slip < 0).sum()),
            fill_minus_planned=money(slip.sum()),
            worst_net=money(stop.net.min()),
        ),
    )


def check_trade(row, t, p, i):
    """Replay this side's recorded orders before examining alternative exits."""
    pts = distance(row.atr)
    original, fast, long, short = paths(row.date, t, p, i, pts, 6)
    if row.policy == "original_refit":
        ref = original
    elif row.max_minutes == 10:
        ref = fast
        pts = width(pts)
    else:
        ref = long if row.side == 1 else short
    reason = ref["reason"]
    if reason in ("upper", "lower"):
        reason = "target" if (row.side == 1) == (reason == "upper") else "stop"
    barrier = None if pd.isna(row.barrier_s) else row.barrier_s
    if (
        row.pts != pts
        or row.reason != reason
        or barrier != ref["barrier_s"]
        or any(getattr(row, k) != ref[k] for k in ("entry_s", "entry", "exit_s", "exit"))
        or row.gross != row.side * ref["gross"]
    ):
        raise ValueError(f"Path mismatch at {row.date} {row.trigger}")


def observe(row, t, p):
    """Inspect signed ES movements on this one-MES path. No later order is rescheduled."""
    i, e, x = t.searchsorted([row.trigger, row.entry_s, row.exit_s])
    if x >= len(t) or t[i] != row.trigger or p[i] != row.trigger_mark:
        raise ValueError(f"Missing observation on {row.date}")
    check_trade(row, t, p, i)
    limit = end(row.date, row.trigger)
    full = t[e] + row.max_minutes * 60
    due = min(full, limit - BUFFER)
    k = t.searchsorted(due)
    upper = min(k + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    moves = row.side * (p[e : x + 1] - row.entry)
    result = dict(
        mfe=float(moves.max()),
        mae=float(-moves.min()),
        shortened=due < full,
        stop_overshoot=0.0,
        stop_delay=0.0,
    )
    if row.reason == "stop":
        mark = p[t.searchsorted(row.barrier_s)]
        result.update(
            stop_overshoot=USD * row.side * (mark - row.stop),
            stop_delay=USD * row.side * (row.exit - mark),
        )

    # An early market order is possible only while no exit instruction is pending.
    j = t.searchsorted(t[e] + 60)
    free = j < min(x, cut) and (pd.isna(row.barrier_s) or t[j] < row.barrier_s)
    early = free and row.side * (p[j] - row.entry) < 0
    early_delta = 0.0
    if early:
        fill = min(t.searchsorted(t[j] + 3), x)
        if fill >= cut:
            fill = gap
        early_delta = USD * row.side * (p[fill] - row.exit)
    result.update(checkable=free, early=early, early_delta=early_delta)

    # Keep interrupted or missing windows out of clean path comparisons. A return
    # before the session break can still settle a hypothetical M7 gap exit.
    if k >= cut:
        result.update(status="interrupted" if gap is not None else "missing")
        if gap is not None:
            result.update(gap_delta=USD * row.side * (p[gap] - row.exit))
        return result
    held = row.side * (p[e : k + 1] - row.entry)
    # Recovery must be strictly after the fill and at or before the planned clock.
    # The time fill itself can occur on a later mark.
    start = x - e + 1
    after = held[start : t.searchsorted(due, side="right") - e]
    recovered = np.flatnonzero(USD * after > row.cost)
    result.update(
        status="continuous",
        touched_entry=bool((after >= 0).any()),
        touched_profit=bool(len(recovered)),
        profit_before_1_5r=bool(
            len(recovered) and held[: start + recovered[0]].min() > -1.5 * row.pts
        ),
        held_net=money(USD * held[-1] - row.cost),
        held_delta=USD * row.side * (p[k] - row.exit),
        held_mae_r=-held.min() / row.pts,
    )
    return result


def excursions(q):
    return dict(
        n=len(q),
        median_mae_points=float(q.mae.median()),
        median_mfe_points=float(q.mfe.median()),
        median_mae_r=float((q.mae / q.pts).median()),
        median_mfe_r=float((q.mfe / q.pts).median()),
        ever_green=int((USD * q.mfe > q.cost).sum()),
        half_favorable=int((q.mfe >= 0.5 * q.pts).sum()),
        half_adverse=int((q.mae >= 0.5 * q.pts).sum()),
        checkable_at_60s=int(q.checkable.sum()),
        adverse_at_60s=int(q.early.sum()),
        early_delta=money(q.early_delta.sum()),
    )


def changes(q, delta):
    """Include unfavorable changes and foregone winners in paired comparisons."""
    return dict(
        n=len(q),
        better=int((delta > 0).sum()),
        worse=int((delta < 0).sum()),
        improved=money(delta.clip(lower=0).sum()),
        worsened=money(delta.clip(upper=0).sum()),
        on_losses=money(delta[q.net < 0].sum()),
        on_wins=money(delta[q.net > 0].sum()),
        delta=money(delta.sum()),
    )


def diagnostics(a, days):
    stopped = a[a.reason == "stop"]
    clean = a[a.status == "continuous"]
    q = clean[clean.reason == "stop"]
    gaps = stopped[stopped.status == "interrupted"]
    if money(stopped.stop_overshoot.sum() + stopped.stop_delay.sum()) != money(
        (stopped.gross + USD * stopped.pts).sum()
    ):
        raise ValueError("Stop price decomposition failed")
    return dict(
        shortened=int(a.shortened.sum()),
        losses=excursions(a[a.net < 0]),
        wins=excursions(a[a.net > 0]),
        stops=excursions(stopped),
        stop_overshoot=money(stopped.stop_overshoot.sum()),
        stop_delay=money(stopped.stop_delay.sum()),
        early_exit=dict(
            **changes(a, a.early_delta),
            orders=int(a.early.sum()),
            per_fill=means(days, a.date, delta=a.early_delta)["delta"],
        ),
        deadline=dict(
            **changes(clean, clean.held_delta),
            status=a.status.value_counts().to_dict(),
            per_fill=means(days, clean.date, delta=clean.held_delta)["delta"],
        ),
        after_stop=dict(
            **changes(q, q.held_delta),
            status=stopped.status.value_counts().to_dict(),
            touched_entry=int(q.touched_entry.sum()),
            touched_profit=int(q.touched_profit.sum()),
            profit_before_1_5r=int(q.profit_before_1_5r.sum()),
            profitable_at_deadline=int((q.held_net > 0).sum()),
            held_adverse_1_5r=int((q.held_mae_r >= 1.5).sum()),
            held_adverse_2r=int((q.held_mae_r >= 2).sum()),
            worst_held_net=money(q.held_net.min()),
            gap_delta=money(gaps.gap_delta.sum()) if len(gaps) else 0.0,
            per_stop=means(days, q.date, delta=q.held_delta)["delta"],
        ),
    )


def audit(model7, tape=None):
    book = json.loads((model7 / "alternatives.json").read_text())
    a = pd.read_csv(model7 / "exit-ledger.csv.gz", float_precision="round_trip")
    a = a[a.policy.isin(POLICIES) & a.scenario.eq("normal")].copy()
    adaptive = a.policy.eq("adaptive_refit")
    fast = adaptive & a.plan.isin(("sweep", "reject"))
    runner = adaptive & ~fast
    if (
        not a.date.isin(CALENDAR).all()
        or a.duplicated(["policy", "date", "window"]).any()
        or not a.reason.isin(("stop", "target", "time", "gap")).all()
        or not a.side.isin((-1, 1)).all()
        or not a.max_minutes.eq(np.where(fast, 10, 90)).all()
        or not a.stop.eq(a.entry - a.side * a.pts).all()
        or not a.target.isna().eq(runner).all()
        or not a.target[~runner].eq((a.entry + a.side * a.pts)[~runner]).all()
        or not a.cost.eq(COST).all()
        or not a.gross.eq(USD * a.side * (a.exit - a.entry)).all()
        or not a.net.eq((a.gross - a.cost).round(2)).all()
        or not a.score.gt(a.threshold).all()
    ):
        raise ValueError("Expected completed M7 ordinary trades with matching sides and exits")
    if tape is not None:
        rows = {}
        for day, block in a.groupby("date"):
            raw = read(tape / f"{day}.npy")
            t, p = raw[:, 0].astype(int), raw[:, 1]
            for row in block.itertuples():
                rows[row.Index] = observe(row, t, p)
        a = a.join(pd.DataFrame.from_dict(rows, orient="index"), validate="1:1")
    result = dict(scenario="normal", periods={})
    for stage, years in STAGES.items():
        periods = result["periods"][stage] = {}
        days = [d for d in CALENDAR if int(d[:4]) in years]
        for policy in POLICIES:
            q = a[a.policy.eq(policy) & a.date.isin(days)]
            ref = book[stage][policy]["normal"]
            if any(ref[k] != v for k, v in summary(q, days).items()):
                raise ValueError(f"M7 summary mismatch for {stage} {policy}")
            periods[policy] = ledger(q, days)
            if tape is not None:
                periods[policy]["paths"] = diagnostics(q, days)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model7", type=Path, default=Path("artifacts/model7"))
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--published", action="store_true", help="Skip private path diagnostics")
    args = cli.parse_args()
    report = audit(args.model7, None if args.published else args.tape)
    print(json.dumps(report, indent=2, allow_nan=False))
