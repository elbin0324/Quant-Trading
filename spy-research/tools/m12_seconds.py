"""Compare partial one-second observations with the main tape and exact MES closes."""

from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, MAX_GAP, USD, read
from quant.m3_replay import tape
from quant.m5_quality import assess, roll_window
from quant.m12_account import route

DATA = Path("data")
POLICIES = ("v12", "v11", "always")


def _available(day, raw, seconds):
    """At each clock second, was the latest mark timely and valid as of its own time?"""
    t = raw[:, 0].astype(int)
    axis = np.arange(82800)
    if not len(t):
        return np.zeros_like(axis, dtype=bool)
    valid = assess(day, raw, np.arange(len(t)), seconds=seconds, data=DATA).ok.to_numpy()
    j = t.searchsorted(axis, side="right") - 1
    return (j >= 0) & (axis - t[j] <= MAX_GAP) & valid[j]


def _source(days):
    """Retain missing MES transaction prices, including at otherwise valid ES marks."""
    quotes, common = {}, {}
    observed = 0
    for day in days:
        one, mes = tape(DATA, day, True)
        observed += len(one)
        if roll_window(day):
            continue
        main = read(DATA / "m2" / f"{day}.npy")
        common[day] = _available(day, one, True) & _available(day, main, False)
        quotes[day] = pd.DataFrame({"es": one[:, 1], "mes": mes}, index=one[:, 0].astype(int))
    marks = pd.concat(quotes, names=["date", "s"], verify_integrity=True)
    coverage = dict(
        first=days[0],
        last=days[-1],
        scheduled_files=len(days),
        nonroll_files=len(common),
        observed_es_seconds=observed,
        nonroll_es_seconds=len(marks),
        paired_seconds=int(marks.mes.notna().sum()),
        common_seconds=sum(int(mask.sum()) for mask in common.values()),
        common_days=sum(bool(mask.any()) for mask in common.values()),
    )
    return marks, common, coverage


def _window(panel, common):
    """The parent determines inclusion for both stages, even if observation ends later."""
    panel = panel[panel.date.isin(common)]
    mask = [common[day][s] for day, s in zip(panel.date, panel.s, strict=True)]
    return panel.loc[mask].reset_index(drop=True)


def _overlap(one, main):
    """Greedy one-to-one comparison within three seconds on the same date and approach."""

    def groups(frame):
        return {
            key: list(rows.sort_values("s").itertuples(index=False))
            for key, rows in frame.loc[frame.stage == 0].groupby(["date", "d"])
        }

    other = groups(main)
    pairs = exact = nearby = agreement = 0
    for key, parents in groups(one).items():
        candidates = other.get(key, [])
        j = 0
        for row in parents:
            while j < len(candidates) and candidates[j].s < row.s - 3:
                j += 1
            if j == len(candidates) or candidates[j].s > row.s + 3:
                continue
            q = candidates[j]
            j += 1
            pairs += 1
            exact += row.s == q.s
            nearby += abs(row.level - q.level) <= 0.25
            agreement += row.best_side == q.best_side
    return dict(pairs=pairs, exact=exact, within_tick=nearby, same_best_side=agreement)


def _valuation(orders, marks, seconds):
    """Keep ES decisions and clocks intact, then substitute only exact matched closes."""
    closed = orders[orders.reason.isin(["time", "stop", "gap"])]
    side = closed.side.to_numpy(float)
    net = closed.net.to_numpy(float)
    gross = USD * side * (closed.exit.to_numpy(float) - closed.entry.to_numpy(float))
    if not (
        closed.cost.eq(COST).all()
        and np.array_equal(net, (gross - COST).round(2))
        and orders.reason.isin(["time", "stop", "gap", "cancel", "unresolved"]).all()
    ):
        raise ValueError("Invalid ordinary ES account")

    def lookup(field):
        stamps = pd.MultiIndex.from_arrays([closed.date, closed[field + "_s"]])
        pair = marks.reindex(stamps)
        if seconds and not np.array_equal(pair.es.to_numpy(), closed[field].to_numpy()):
            raise ValueError("One-second ES account mark mismatch")
        return pair.to_numpy(float).T

    entry, entry_mes = lookup("entry")
    exit_price, exit_mes = lookup("exit")
    left, right = np.isfinite(entry_mes), np.isfinite(exit_mes)
    both = left & right
    signed = USD * side[both]
    mes_net = signed * (exit_mes[both] - entry_mes[both]) - COST
    one_net = signed * (exit_price[both] - entry[both]) - COST
    delta = (mes_net - net[both]).round(2)

    def total(values):
        return round(float(values.sum()), 2)

    unmatched = net[~both]
    return dict(
        attempts=len(orders),
        cancelled=int(orders.reason.eq("cancel").sum()),
        unresolved=int(orders.reason.eq("unresolved").sum()),
        closed=len(net),
        dates=int(closed.date.nunique()),
        net=total(net),
        both=int(both.sum()),
        entry_only=int((left & ~right).sum()),
        exit_only=int((~left & right).sum()),
        neither=int((~left & ~right).sum()),
        unmatched_net=total(unmatched),
        unmatched_worst=float(unmatched.min()) if len(unmatched) else None,
        unmatched_best=float(unmatched.max()) if len(unmatched) else None,
        matched_net=total(net[both]),
        matched_one_es=total(one_net) if len(delta) else None,
        matched_mes=total(mes_net) if len(delta) else None,
        mes_difference=total(delta) if len(delta) else None,
        mean_difference=float(delta.mean()) if len(delta) else None,
        mean_absolute_difference=float(abs(delta).mean()) if len(delta) else None,
        max_absolute_difference=float(abs(delta).max()) if len(delta) else None,
        better=int((delta > 0).sum()),
        worse=int((delta < 0).sum()),
    )


def _report(panel, marks, seconds):
    return dict(
        parents=int(panel.stage.eq(0).sum()),
        rechecks=int(panel.stage.eq(1).sum()),
        dates=int(panel.date.nunique()),
        accounts={
            name: _valuation(route(panel, name, "normal"), marks, seconds) for name in POLICIES
        },
    )


def study(extra, main, days):
    """Score the supplied, already frozen 2026 forecasts on overlapping sample dates."""
    marks, common, coverage = _source(days)
    if not extra.date.isin(common).all():
        raise ValueError("Unexpected date in one-second sample")
    parent_marks = marks.reindex(pd.MultiIndex.from_arrays([extra.date, extra.trigger]))
    if not np.array_equal(parent_marks.es.to_numpy(), extra.mark.to_numpy()):
        raise ValueError("One-second decision mark mismatch")
    one, regular = _window(extra, common), _window(main, common)
    return dict(
        coverage=coverage,
        one_second=_report(extra, marks, True),
        common_one_second=_report(one, marks, True),
        common_main=_report(regular, marks, False),
        overlap=_overlap(one, regular),
    )
