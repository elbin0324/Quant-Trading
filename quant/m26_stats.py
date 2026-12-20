"""Overnight NQ proposal. Separate conditional long returns and funded policy effects."""

import numpy as np

from . import m21_stats as shared
from . import m25_stats as timed

SEED = 26026
HORIZON = 7200
PRIMARY = timed.PRIMARY


def _signals(days, events, scores):
    cols = [*timed.KEY, "d", "open_side", "r", "mark", "prev_mark", "open_mark", "nq_delta"]
    choices = [*timed.KEY, "full_side", "base_side", *timed.FLAGS]
    x = events[cols].merge(scores[choices], on=timed.KEY, validate="1:1")
    if (
        x.empty
        or len(x) != len(events)
        or len(x) != len(scores)
        or x.date.duplicated().any()
        or not x.date.isin(days).all()
        or x.isna().any().any()
        or not shared._integer(x.s).between(27000, 27009).all()
        or not shared._integer(x.r).ge(12).all()
        or any(not shared._integer(x[k]).gt(0).all() for k in ("mark", "prev_mark", "open_mark"))
        or not x.d.eq(shared._integer(x.nq_delta).lt(0)).all()
        or not x.open_side.eq(x.prev_mark.lt(x.open_mark)).all()
        or not x.full_side.eq(x.d).all()
        or not x.base_side.eq(x.open_side).all()
        or not x[timed.FLAGS].eq(1).all().all()
    ):
        raise ValueError("Expected one overnight clock and the two registered long-only rules")
    return x


def _measure(a, active, delay):
    row = timed._measure(a, active.astype(int), delay)
    row["declined"] = row.pop("ties")
    del row["uninterrupted"]["after_cash_close"]
    return row


def _economics(a, delay):
    """All decisions precede admission. Resolve differences on the same priced longs."""
    nq = a.d.eq(1)
    price = a.open_side.eq(1)
    valid = a.long_net.notna()
    keep = a.long_net[valid].where(nq, 0)
    decline = a.long_net[valid & ~nq]
    return dict(
        nq=_measure(a, nq, delay),
        price=_measure(a, price, delay),
        long=_measure(a, nq | ~nq, delay),
        declined=_measure(a, ~nq, delay),
        joint=dict(
            n=len(a),
            paired=int(valid.sum()),
            disagreements=int((nq != price).sum()),
            nq_net=shared._mean(keep),
            nq_minus_price=shared._mean(keep - a.long_net[valid].where(price, 0)),
            nq_minus_long=shared._mean(keep - a.long_net[valid]),
            avoided_losses=round(float(-decline[decline < 0].sum()), 2),
            missed_gains=round(float(decline[decline > 0].sum()), 2),
        ),
    )


def _orders(frame, delay, policy, a):
    key = PRIMARY if policy == timed.LONG else policy
    b = frame[frame.scenario.eq(delay) & frame.policy.eq(key)].set_index("date").sort_index()
    used = b[b.n.eq(1)]
    rows = a.set_index("date").loc[used.index]
    values = rows.long_trail if policy == "full_dynamic" else rows.long_net
    side = (
        rows.d
        if policy in (PRIMARY, "full_dynamic")
        else rows.open_side
        if policy == "base_static"
        else None
    )
    if (
        (side is not None and not side.eq(1).all())
        or not used.contracts.eq(1).all()
        or not np.allclose(values, used.net_cents.to_numpy(float) / 100, rtol=0, atol=1e-10)
    ):
        raise ValueError("Funded entry is inconsistent with the observed rule or settlement")
    return b


def _admission(daily, long_daily, delay, a):
    """Matched account deltas. A larger relative return can reflect fewer losses."""
    main = _orders(daily, delay, PRIMARY, a)
    delta = {}
    for name in timed.CONTROLS[1:]:
        if name == timed.LONG:
            other = _orders(long_daily, delay, timed.LONG, a)
        else:
            other = _orders(daily, delay, name, a)
        if main.n.isna().any() or other.n.isna().any():
            delta[name] = dict(available=False)
            continue
        left, right = main.n.eq(1), other.n.eq(1)
        agreed = left & right
        shared_cents = int((main.net_cents[agreed] - other.net_cents[agreed]).sum())
        added = int(main.net_cents[left & ~right].sum())
        missed = int(other.net_cents[~left & right].sum())
        if shared_cents + added - missed != int(main.net_cents.sum() - other.net_cents.sum()):
            raise ArithmeticError("Exposure decomposition does not reconcile")
        delta[name] = dict(
            available=True,
            shared=int(agreed.sum()),
            nq_only=int((left & ~right).sum()),
            other_only=int((~left & right).sum()),
            shared_difference=shared_cents / 100,
            nq_only_net=added / 100,
            other_only_net=missed / 100,
            net=(shared_cents + added - missed) / 100,
        )
    return delta


def _conclusion(primary):
    comparisons = primary["comparisons"]

    def positive(names):
        cash = [v["net"] for k in names for v in comparisons[k].values()]
        return None if None in cash else all(x > 0 for x in cash)

    return dict(
        positive_net_both_delays=positive(["cash"]),
        beats_active_controls_both_delays=positive(timed.CONTROLS[1:]),
        all_positive_lower=primary["all_positive_lower"],
    )


def stats(days, daily, long_daily, events, paths, scores):
    days = shared._validate_days(days)
    x = _signals(days, events, scores)
    arms = timed._align(x, paths, horizon=HORIZON)
    books = timed._portfolios(days, daily, long_daily, x.date, seed=SEED)
    economics = {}
    for lag, a in arms.items():
        economics[str(lag)] = dict(
            all=_economics(a, lag), annual=shared._yearly(a, lambda y: _economics(y, lag))
        )
    return dict(
        scope=(
            "Overnight ES marks with prior classified NQ pressure. All slots require the same "
            "observed sources. Shared calendar month draws omit prior research on these dates."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        slots=len(x),
        first_slot=x.date.min(),
        last_slot=x.date.max(),
        recent_dates=sum(d >= "2025" for d in days),
        months=len({d[:7] for d in days}),
        seed=SEED,
        draws=shared.DRAWS,
        **books,
        economics=economics,
        admission={str(lag): _admission(daily, long_daily, lag, a) for lag, a in arms.items()},
        conclusion=_conclusion(books["primary"]),
    )
