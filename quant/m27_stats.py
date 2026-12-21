"""V27 paired calendar evidence. No forecasting, selection or policy refitting here."""

from collections import defaultdict
from itertools import product

import numpy as np

from . import m21_stats as shared
from .m21_account import COST, DAY, DELAYS, FLOOR, START, TICK

SEED = 27027
POLICIES = ("joint", "local", "anchor", "higher")
FUNDING = ("continuous", "reset")
BOOK = ["policy", "funding", "delay"]
CLOCK = ["date", "s", "phase", "d", "r"]
DAILY = (
    "n contracts gross_cents cost_cents net_cents balance_cents marked_drawdown_cents "
    "floor_blocks over_reserve"
).split()


def _panels(days, daily, ledger):
    """A missing date or decision may not silently become a zero."""
    expected = set(product(POLICIES, FUNDING, DELAYS))
    for frame, keys in ((daily, ["date"]), (ledger, ["date", "s"])):
        if (
            set(frame[BOOK].itertuples(index=False, name=None)) != expected
            or frame.duplicated(BOOK + keys).any()
            or not frame.date.isin(days).all()
        ):
            raise ValueError("Missing book, duplicate record or off-calendar date")
    if len(daily) != len(days) * len(expected):
        raise ValueError("Incomplete scheduled calendar")
    for k in DAILY:
        if shared._integer(daily[k]).isna().any():
            raise ValueError("Unknown daily settlement")
    sent = ledger.status.eq("sent")
    if (
        not ledger.status.isin(["sent", "wait", "occupied", "floor", "loss_budget", "halt"]).all()
        or not ledger.phase.isin(["sweep", "response"]).all()
        or not ledger.d.isin([-1, 1]).all()
        or not ledger.side[sent].isin([-1, 1]).all()
        or not ledger.qty[sent].isin([1, 2, 3]).all()
        or not ledger["mode"][sent].isin(["flat", "static", "trail", "split"]).all()
        or (ledger["mode"].eq("split") & ledger.qty.lt(2)).any()
        or (sent & ledger.review_s.isna() & ledger["mode"].ne("trail")).any()
        or ledger.review_s[~sent].notna().any()
    ):
        raise ValueError("Invalid phase, order, review or route")
    money = ["qty", "side", "net_cents", "gross_cents", "cost_cents", "risk_cents"]
    marks = ["max_adverse_cents", "max_favorable_cents", "drawdown_cents"]
    for k in ["s", "r", *money, *marks]:
        x = ledger[k] if k not in marks else ledger[k][sent]
        if shared._integer(x).isna().any():
            raise ValueError("Unknown order or mark")
    fee = ledger.delay.map(COST)
    if (
        ledger.loc[~sent, money].ne(0).any().any()
        or not ledger.r.gt(0).all()
        or not ledger.risk_cents.eq(ledger.qty * (TICK * ledger.r + fee)).all()
        or not ledger.cost_cents.eq(ledger.qty * fee).all()
        or not ledger.net_cents.eq(ledger.gross_cents - ledger.cost_cents).all()
        or (ledger.gross_cents % TICK).any()
    ):
        raise ValueError("Invalid reserve, fees or settlement")
    dates = daily.sort_values("date").groupby(BOOK)
    reference = None
    for key, rows in ledger.sort_values(["date", "s"]).groupby(BOOK):
        rows = rows.reset_index(drop=True)
        if reference is None:
            reference = rows[CLOCK]
        if not reference.equals(rows[CLOCK]):
            raise ValueError("Different decision clocks or market geometry")
        yield key, dates.get_group(key), rows


def _book(days, daily, ledger, reset):
    """Rebuild marked peaks from pre-trade cash and within-order excursions."""
    trades = ledger[ledger.status.eq("sent")]
    by_day = defaultdict(list)
    for row in trades.itertuples(index=False):
        by_day[row.date].append(row)
    balance, peak, dd = START, START, 0
    marked_over = marked_days = below_floor = 0
    floor = ledger[ledger.status.eq("floor")].date.value_counts()
    for day in daily.itertuples(index=False):
        if reset:
            balance, peak, dd = START, START, 0
        opening = bottom = balance
        n = units = gross = cost = over = 0
        for t in by_day[day.date]:
            n += 1
            units += t.qty
            gross += t.gross_cents
            cost += t.cost_cents
            over += -t.net_cents > t.risk_cents
            low, high = t.max_adverse_cents, t.max_favorable_cents
            if (
                low < max(0, -t.net_cents)
                or high < max(0, t.net_cents)
                or not max(low, high - t.net_cents) <= t.drawdown_cents <= low + high
            ):
                raise ValueError("Inconsistent excursions")
            marked_over += int(low > t.risk_cents)
            bottom = min(bottom, balance - low)
            dd = max(dd, peak - balance + low, t.drawdown_cents)
            peak = max(peak, balance + high)
            balance += t.net_cents
        marked_days += int(opening - bottom > DAY)
        below_floor += int(bottom < FLOOR)
        expected = (
            n,
            units,
            gross,
            cost,
            balance - opening,
            balance,
            dd,
            floor.get(day.date, 0),
            over,
        )
        if expected != tuple(getattr(day, k) for k in DAILY):
            raise ValueError("Daily cash or risk disagrees with orders")
    x = daily.net_cents.to_numpy(np.int64)
    counts = daily.n.to_numpy(np.int64)
    pnl = x / 100
    reviews = trades[trades.review_s.notna()]
    return dict(
        **shared._totals(days, x),
        n=len(trades),
        contracts=int(daily.contracts.sum()),
        gross=int(daily.gross_cents.sum()) / 100,
        cost=int(daily.cost_cents.sum()) / 100,
        ending=None if reset else balance / 100,
        marked_drawdown=int(daily.marked_drawdown_cents.max()) / 100,
        worst_day=float(pnl.min()),
        days_over_budget=int((x < -DAY).sum()),
        over_reserve=int(daily.over_reserve.sum()),
        marked_over_reserve=marked_over,
        marked_days_over_budget=marked_days,
        marked_days_below_floor=below_floor,
        floor_blocks=int(daily.floor_blocks.sum()),
        first_floor=min(floor.index, default=None),
        mean_utility=float((pnl - np.minimum(pnl, 0) ** 2 / 600).mean()),
        active=int((counts > 0).sum()),
        one_to_three=int(((counts >= 1) & (counts <= 3)).sum()),
        mean_entries=len(trades) / len(days),
        cadence=shared._cadence(counts),
        qty={str(q): int(trades.qty.eq(q).sum()) for q in (1, 2, 3)},
        phase=trades.phase.value_counts().to_dict(),
        routing=ledger.status.value_counts().to_dict(),
        reviews=len(reviews),
        modes=reviews["mode"].value_counts().to_dict(),
    )


def _bridge(left, right):
    """Left less right, in nonoverlapping groups. A side change can also change size."""
    a, b = left.status.eq("sent"), right.status.eq("sent")
    both = a & b
    same_side = both & left.side.eq(right.side)
    same_entry = same_side & left.qty.eq(right.qty)
    same = same_entry & left["mode"].eq(right["mode"])
    gross = left.gross_cents - right.gross_cents
    cost = left.cost_cents - right.cost_cents
    if gross[same].ne(0).any():
        raise ValueError("Different settlements for identical actions")

    def totals(use):
        g, c = int(gross[use].sum()), int(cost[use].sum())
        return dict(n=int(use.sum()), gross=g / 100, cost=c / 100, net=(g - c) / 100)

    def only(use, other):
        return dict(
            **totals(use),
            by_status={
                k: totals(use & other.status.eq(k)) for k in sorted(other.status[use].unique())
            },
        )

    return dict(
        **totals(a | b),
        same=totals(same),
        review=totals(same_entry & ~same),
        size=totals(same_side & ~same_entry),
        side=totals(both & ~same_side),
        left_only=only(a & ~b, right),
        right_only=only(b & ~a, left),
    )


def stats(daily, ledger, *, days=None):
    """Use one calendar and one month draw for all eight contrasts. Dollars unless counts."""
    days = shared._validate_days(sorted(daily.date.unique()) if days is None else days)
    reports, net, orders = {}, {}, {}
    for key, block, frame in _panels(days, daily, ledger):
        name, funding, delay = key
        row = _book(days, block, frame, funding == "reset")
        reports.setdefault(name, {}).setdefault(funding, {})[str(delay)] = row
        net[key] = block.net_cents.to_numpy(np.int64)
        orders[key] = frame
    contrasts, incremental, capital = {}, {}, {}
    for funding, lag in product(FUNDING, DELAYS):
        a, b = ("joint", funding, lag), ("local", funding, lag)
        contrasts[funding + "_vs_cash", lag] = net[a]
        contrasts[funding + "_vs_local", lag] = net[a] - net[b]
        incremental.setdefault(funding, {})[str(lag)] = _bridge(orders[a], orders[b])
    for name, lag in product(POLICIES, DELAYS):
        capital.setdefault(name, {})[str(lag)] = _bridge(
            orders[name, "continuous", lag], orders[name, "reset", lag]
        )
    return dict(
        scope=(
            "Exploratory ES proxies. Frozen routes on reused dates. Shared month draws omit "
            "prior research, refitting and dependence across months. Reset restarts each date."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        months=len({d[:7] for d in days}),
        clocks=len(next(iter(orders.values()))),
        seed=SEED,
        draws=shared.DRAWS,
        books=reports,
        primary=shared._comparisons(days, contrasts, seed=SEED),
        incremental=incremental,
        capital=capital,
    )
