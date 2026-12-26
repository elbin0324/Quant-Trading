"""V13 sensitivity to partial one-second ES observations and exact MES closes."""

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m5_exits import TICK, eligible
from quant.m12_account import ID, SCENARIOS
from quant.m12_context import CLOSE, OPEN
from quant.m13_account import route
from tools.m12_seconds import _source

CLOSED = ("stop", "time", "gap")


def _window(panel, common):
    """Each decision, including a retest, qualifies on its own clock."""
    rows = panel.loc[panel.date.isin(common)]
    keep = [common[d][t] for d, t in zip(rows.date, rows.trigger, strict=True)]
    return rows.loc[keep].reset_index(drop=True)


def _pairs(one, main):
    """Match earliest unused triggers within three seconds, independently of scores."""

    def groups(frame):
        return {
            key: list(rows[["trigger", "s"]].sort_values(["trigger", "s"]).itertuples())
            for key, rows in frame.groupby(["date", "d", "stage"])
        }

    other = groups(main)
    left, right = [], []
    for key, decisions in groups(one).items():
        candidates = other.get(key, [])
        j = 0
        for row in decisions:
            while j < len(candidates) and candidates[j].trigger < row.trigger - 3:
                j += 1
            if j < len(candidates) and candidates[j].trigger <= row.trigger + 3:
                left.append(row.Index)
                right.append(candidates[j].Index)
                j += 1
    return one.loc[left].reset_index(drop=True), main.loc[right].reset_index(drop=True)


def _range(values):
    if not len(values):
        return None
    return dict(
        min=float(np.min(values)), median=float(np.median(values)), max=float(np.max(values))
    )


def _overlap(one, main, one_books, main_books):
    a, b = _pairs(one, main)
    contact = abs(a.s - b.s) <= 3
    level = abs(a.level - b.level) <= TICK
    kind = a.kind == b.kind
    passed = a.v13_side.ne(0)
    other = b.v13_side.ne(0)
    same_side = a.best_side == b.best_side
    report = dict(
        pairs=len(a),
        exact_trigger=int(a.trigger.eq(b.trigger).sum()),
        main_minus_one_seconds=_range(b.trigger - a.trigger),
        close_contact=int(contact.sum()),
        within_tick=int(level.sum()),
        same_kind=int(kind.sum()),
        close_contact_level_kind=int((contact & level & kind).sum()),
        same_best_side=int(same_side.sum()),
        both_pass=int((passed & other).sum()),
        only_one_second_pass=int((passed & ~other).sum()),
        only_main_pass=int((~passed & other).sum()),
        both_pass_same_side=int((passed & other & same_side).sum()),
        accounts={},
    )

    def entries(rows, book):
        closed = book.loc[book.reason.isin(CLOSED), ID + ["entry_s"]]
        return rows[ID].merge(closed, on=ID, how="left", validate="one_to_one").entry_s

    for scenario in SCENARIOS:
        x, y = entries(a, one_books[scenario]), entries(b, main_books[scenario])
        both = x.notna() & y.notna()
        report["accounts"][scenario] = dict(
            both_closed=int(both.sum()),
            same_side_closed=int((both & same_side).sum()),
            main_minus_one_entry_seconds=_range((y - x)[both]),
        )
    return report


def _valuation(closed, marks, seconds, scenario):
    """Reprice exact pairs only, without rerouting or changing the stop clock."""
    side = closed.side.to_numpy(float)
    cost = SCENARIOS[scenario][1] / 100
    net = closed.net.to_numpy(float)
    gross = USD * side * (closed.exit.to_numpy(float) - closed.entry.to_numpy(float))
    if not (closed.cost.eq(cost).all() and np.array_equal(net, (gross - cost).round(2))):
        raise ValueError("Inconsistent ES account result")

    def lookup(field):
        stamps = pd.MultiIndex.from_arrays([closed.date, closed[field + "_s"]])
        pair = marks.reindex(stamps)
        if seconds and not np.array_equal(pair.es.to_numpy(), closed[field].to_numpy()):
            raise ValueError("One-second ES execution mismatch")
        return pair.to_numpy(float).T

    entry, entry_mes = lookup("entry")
    exit_price, exit_mes = lookup("exit")
    es = np.isfinite(entry) & np.isfinite(exit_price)
    left, right = np.isfinite(entry_mes), np.isfinite(exit_mes)
    both = left & right
    if (both & ~es).any():
        raise ValueError("Missing ES counterpart to MES")
    one_net = (USD * side * (exit_price - entry) - cost).round(2)
    mes_net = (USD * side[both] * (exit_mes[both] - entry_mes[both]) - cost).round(2)
    delta = (mes_net - one_net[both]).round(2)

    def total(values):
        return round(float(values.sum()), 2) if len(values) else None

    return dict(
        es_pairs=int(es.sum()),
        es_pair_source_net=total(net[es]),
        es_pair_one_net=total(one_net[es]),
        mes_pairs=int(both.sum()),
        mes_entry_only=int((left & ~right).sum()),
        mes_exit_only=int((~left & right).sum()),
        mes_neither=int((~left & ~right).sum()),
        unmatched_source_net=total(net[~both]),
        matched_source_net=total(net[both]),
        matched_one_net=total(one_net[both]),
        matched_mes_net=total(mes_net),
        one_minus_source=total(one_net[both] - net[both]),
        mes_minus_one=total(delta),
        mes_better=int((delta > 0).sum()),
        mes_worse=int((delta < 0).sum()),
        mes_absolute_difference=_range(abs(delta)),
    )


def _report(panel, marks, days, seconds, hours=None):
    def rate(count):
        return round(count / hours, 4) if hours else None

    taken = panel.v13_side.ne(0)
    report = dict(
        days=len(days),
        decisions=len(panel),
        passed=int(taken.sum()),
        positive_passed=int((taken & panel.score.gt(0)).sum()),
        decisions_per_common_hour=rate(len(panel)),
        passed_per_common_hour=rate(int(taken.sum())),
        contact_to_decision_seconds=_range(panel.trigger - panel.s),
        visit_to_decision_seconds=_range(panel.trigger - panel.visit_s),
        accounts={},
    )
    books = {}
    for scenario in SCENARIOS:
        orders = books[scenario] = route(panel, "model", scenario)
        if not orders.reason.isin([*CLOSED, "cancel", "unresolved"]).all():
            raise ValueError("Unexpected order status")
        closed = orders.loc[orders.reason.isin(CLOSED)]
        counts = closed.date.value_counts().reindex(days, fill_value=0)
        report["accounts"][scenario] = dict(
            attempts=len(orders),
            cancelled=int(orders.reason.eq("cancel").sum()),
            unresolved=int(orders.reason.eq("unresolved").sum()),
            gaps=int(orders.reason.eq("gap").sum()),
            closed=len(closed),
            closed_net=round(float(closed.net.sum()), 2),
            closed_per_common_hour=rate(len(closed)),
            hist=np.bincount(counts.clip(upper=4), minlength=5).tolist(),
            decision_to_entry_seconds=_range(closed.entry_s - closed.trigger),
            **_valuation(closed, marks, seconds, scenario),
        )
    return report, books


def study(extra, main, days):
    """Use the same primary fit and historical threshold on both scored panels."""
    marks, common, coverage = _source(days)
    if not extra.date.isin(common).all():
        raise ValueError("Unexpected date in one-second sample")
    primary = main.loc[main.date.isin(common)]
    thresholds = pd.concat([primary[["date", "cutoff"]], extra[["date", "cutoff"]]])
    if not thresholds.cutoff.gt(0).all() or thresholds.groupby("date").cutoff.nunique().gt(1).any():
        raise ValueError("Expected the same historical cutoff on both tapes")
    for panel in (primary, extra):
        proposed = np.where(panel.edge_r >= panel.cutoff, panel.best_side, 0)
        if not np.array_equal(panel.v13_side, proposed):
            raise ValueError("Decision disagrees with historical cutoff")
    return replay(extra, primary, marks, common, coverage)


def replay(extra, primary, marks, common, coverage):
    """Compare pre-screened panels on a common clock, using v13_side for approvals."""
    decisions = marks.reindex(pd.MultiIndex.from_arrays([extra.date, extra.trigger]))
    if not np.array_equal(decisions.es.to_numpy(), extra.mark.to_numpy()):
        raise ValueError("One-second ES decision mismatch")
    # Exclude times after the last possible order from the common exposure clock.
    windows = {
        day: mask & np.fromiter((eligible(day, t, 30) for t in range(len(mask))), bool)
        for day, mask in common.items()
    }
    available = [day for day, mask in windows.items() if mask.any()]
    duration = sum(int(mask.sum()) for mask in windows.values())
    coverage.update(
        eligible_common_days=len(available),
        eligible_common_seconds=duration,
        eligible_common_hours=round(duration / 3600, 4),
        eligible_common_cash_seconds=sum(int(m[OPEN:CLOSE].sum()) for m in windows.values()),
    )
    one, regular = _window(extra, windows), _window(primary, windows)
    full, _ = _report(extra, marks, list(common), True)
    sample, one_books = _report(one, marks, available, True, duration / 3600)
    baseline, main_books = _report(regular, marks, available, False, duration / 3600)
    return dict(
        coverage=coverage,
        one_second=full,
        common_one_second=sample,
        common_main=baseline,
        overlap=_overlap(one, regular, one_books, main_books),
    )
