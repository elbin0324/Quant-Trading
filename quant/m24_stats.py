"""A single management decision on a matched sweep cohort and on continuous accounts."""

import numpy as np

from . import m21_stats as shared
from .m21_account import COST, DELAYS, MATCHED
from .m22_stats import _accounts
from .m23_stats import _recent

SEED = 24024
PRIMARY = "full_dynamic"
HOLD = "hold_dynamic"
FLAT = "flat_dynamic"
ORIGINAL = "v23_dynamic"
KEY = ["date", "s", "delay"]
BOOKS = (PRIMARY, HOLD, FLAT, ORIGINAL)
CONTROLS = ("cash", HOLD, FLAT, ORIGINAL)


def _panel(days, reviews, actions):
    """Preserve unreviewable and unpriced rows, including calls without a prior fit."""
    columns = [*KEY, "d", "r", "eligible", "review_s", "hold_net", "flat_net", "gain"]
    choices = [*KEY, "eligible", "flatten", "predicted_gain", "prior_gain"]
    a = reviews[columns].merge(actions[choices], on=KEY, validate="1:1", suffixes=("", "_action"))
    if (
        a.empty
        or len(a) != len(reviews)
        or len(a) != len(actions)
        or not a.date.isin(days).all()
        or not a.delay.isin(DELAYS).all()
        or not a.duplicated(["date", "s", "d", "r"], keep=False).all()
        or not a.d.isin([-1, 1]).all()
        or a[["s", "r"]].isna().any().any()
        or not shared._integer(a.s).between(0, 82799).all()
        or not shared._integer(a.r).ge(12).all()
        or not a.eligible.isin([0, 1]).all()
        or not a.eligible_action.eq(a.eligible).all()
        or not a.flatten.isin([0, 1]).all()
    ):
        raise ValueError("Expected both management clocks for each outward sweep")
    a["eligible"] = a.eligible.astype(bool)
    a["flatten"] = a.flatten.astype(bool)
    available = a.predicted_gain.notna()
    active = a.eligible
    annual = a.date.str[:4]
    if (
        not a.review_s.notna().equals(active)
        or not (shared._integer(a.review_s)[active] - a.s[active]).between(60, 69).all()
        or not available.equals(a.prior_gain.notna())
        or (available & ~active).any()
        or not np.isfinite(a.loc[available, ["predicted_gain", "prior_gain"]].to_numpy(float)).all()
        or available[active].groupby(annual).nunique().gt(1).any()
        or a.prior_gain.groupby(annual).nunique().gt(1).any()
        or not a.flatten.equals(a.predicted_gain.le(0).fillna(False).astype(bool))
    ):
        raise ValueError("Inconsistent review clock, annual fit or management decision")
    for field in ("hold_net", "flat_net"):
        a[field] = shared._integer(a[field]).astype(float)
        if ((a[field] + a.delay.map(COST)).dropna() % 125).any():
            raise ValueError("Unexpected tick value or round-trip cost")
    expected = ((a.hold_net - a.flat_net) / 100).where(active)
    if not a.hold_net[~active].equals(a.flat_net[~active]) or not np.allclose(
        a.gain.to_numpy(float), expected, equal_nan=True, rtol=0, atol=1e-9
    ):
        raise ValueError("Expected hold less liquidation dollars for reviewable pairs only")
    a["learned_net"] = a.hold_net.where(~a.flatten, a.flat_net)
    return a


def _forecast(a):
    observed = a.gain.notna()
    paired = observed & a.predicted_gain.notna()
    x = a[paired]
    delta = (x.predicted_gain - x.gain).to_numpy(float)
    prior = (x.prior_gain - x.gain).to_numpy(float)
    zero = x.gain.to_numpy(float)
    scale = 1.25 * x.r.to_numpy(float)
    return dict(
        eligible=int(a.eligible.sum()),
        missing_outcome=int((a.eligible & ~observed).sum()),
        without_forecast=int((a.eligible & a.predicted_gain.isna()).sum()),
        paired=len(x),
        mse=shared._mean(delta**2),
        prior_mse=shared._mean(prior**2),
        zero_mse=shared._mean(zero**2),
        normalized_mse=shared._mean((delta / scale) ** 2),
        normalized_prior_mse=shared._mean((prior / scale) ** 2),
        normalized_zero_mse=shared._mean((zero / scale) ** 2),
        predicted_gain=shared._mean(x.predicted_gain),
        realized_gain=shared._mean(x.gain),
        realized_on_flatten=shared._mean(x.gain[x.flatten]),
        realized_on_hold=shared._mean(x.gain[~x.flatten]),
    )


def _economics(a):
    """Post-entry contrasts per sweep, including those with no management choice."""
    known = a.hold_net.notna() & a.flat_net.notna()
    pair = a[known]
    review = pair[pair.eligible]
    flat = review[review.flatten]
    return dict(
        n=len(a),
        dates=a.date.nunique(),
        eligible=int(a.eligible.sum()),
        flatten=int(a.flatten.sum()),
        ineligible=int((~a.eligible).sum()),
        missing_hold=int(a.hold_net.isna().sum()),
        missing_flat=int(a.flat_net.isna().sum()),
        missing_learned=int(a.learned_net.isna().sum()),
        paired=len(pair),
        reviewed_pairs=len(review),
        flattened_pairs=len(flat),
        learned_net=shared._mean(pair.learned_net / 100),
        learned_gross=shared._mean((pair.learned_net + pair.delay.map(COST)) / 100),
        hold_net=shared._mean(pair.hold_net / 100),
        flat_net=shared._mean(pair.flat_net / 100),
        versus_hold=shared._mean((pair.learned_net - pair.hold_net) / 100),
        versus_flat=shared._mean((pair.learned_net - pair.flat_net) / 100),
        review_versus_hold=shared._mean((review.learned_net - review.hold_net) / 100),
        review_versus_flat=shared._mean((review.learned_net - review.flat_net) / 100),
        saved_by_flattening=round(float(-flat.gain[flat.gain < 0].sum()), 2),
        foregone_by_flattening=round(float(flat.gain[flat.gain > 0].sum()), 2),
    )


def _orders(days, ledger, name, delay, a, net):
    """Match the actual primary orders back to their sweep and potential payout."""
    rows = ledger.loc[ledger.policy.eq(PRIMARY) & ledger.scenario.eq(delay)]
    cols = ["date", "s", "side", "status", "qty", "net_cents"]
    orders = rows[cols].copy()
    if orders.duplicated(KEY[:2]).any() or not orders.date.isin(days).all():
        raise ValueError("Duplicate or off-calendar order")
    if name != ORIGINAL:
        expected = {PRIMARY: "learned_net", HOLD: "hold_net", FLAT: "flat_net"}[name]
        orders = orders.merge(a, on=KEY[:2], validate="1:1")
        sent = orders.status.eq("sent")
        if (
            len(orders) != len(a)
            or len(orders) != len(rows)
            or not orders.side.eq(orders.d).all()
            or not np.array_equal(
                orders.net_cents[sent].to_numpy(float),
                orders[expected][sent].to_numpy(float),
                equal_nan=True,
            )
        ):
            raise ValueError("Sweep IDs, sides or primary settlements disagree")
    sent = orders.loc[orders.status.eq("sent")]
    if (
        not sent.qty.eq(1).all()
        or sent.net_cents.isna().any() != (net is None)
        or net is not None
        and not np.array_equal(
            sent.groupby("date").net_cents.sum().reindex(days, fill_value=0).to_numpy(), net
        )
    ):
        raise ValueError("Inconsistent one-unit daily settlements")
    return orders


def _fixed_hold(days, sent, hold, learned):
    """Reprice every funded hold ID on learned exits without re-admission."""
    known = hold is not None and sent.learned_net.notna().all()
    replacement = None
    if known:
        replacement = (
            sent.groupby("date").learned_net.sum().reindex(days, fill_value=0).to_numpy(np.int64)
        )
    delta = shared._difference(replacement, hold)
    reroute = shared._difference(learned, replacement)
    return dict(
        n=len(sent),
        eligible=int(sent.eligible.sum()),
        flatten=int(sent.flatten.sum()),
        learned_net=None if replacement is None else shared._dollars(replacement.sum()),
        rerouting_net=None if reroute is None else shared._dollars(reroute.sum()),
        **shared._totals(days, delta),
    )


def _prefix(days, reports, series, orders):
    """Use the same dates for every book, strictly before any first floor rejection."""
    first = {}
    for name, rows in orders.items():
        blocked = rows.loc[rows.status.eq("floor"), "date"]
        first[name] = str(blocked.min()) if len(blocked) else None
    end = min((d for d in first.values() if d is not None), default=None)
    n = days.index(end) if end is not None else len(days)
    valid = n > 0 and all(reports[name]["available"] for name in BOOKS)
    data = {}
    for name, rows in orders.items():
        used = rows.loc[rows.status.eq("sent") & rows.date.isin(days[:n])]
        total = shared._dollars(series[name][:n].sum()) if valid else None
        delta = shared._dollars((series[PRIMARY][:n] - series[name][:n]).sum()) if valid else None
        data[name] = dict(
            first_floor=first[name],
            n=len(used),
            net=total,
            daily=total / n if valid else None,
            learned_minus_book=delta,
        )
    return dict(available=valid, dates=n, cutoff_exclusive=end, books=data)


def _portfolios(days, daily, ledgers, panel):
    results = {name: _accounts(days, frame) for name, frame in daily.items()}
    books, _, fixed = results[PRIMARY]
    # V24 has no base strategy, its idle placeholders are not controls.
    for name in ("base_static", "base_dynamic"):
        if any(r["n"] != 0 for r in books.pop(name).values()):
            raise ValueError("Unexpected trades in disabled entry arms")
    fixed = {k: v for k, v in fixed.items() if k[0] != "base_static"}
    for name in BOOKS[1:]:
        books[name] = results[name][0][PRIMARY]
    recent = sum(d >= "2025" for d in days)
    for name, scenarios in books.items():
        source = daily[name] if name in BOOKS else daily[PRIMARY]
        policy = PRIMARY if name in BOOKS else name
        for label, row in scenarios.items():
            n = source.n[
                source.policy.eq(policy) & source.scenario.eq(int(label)) & source.date.ge("2025")
            ]
            _recent(row, recent)
            ok = row["available"] and recent > 0
            row.update(
                mean_entries=row["n"] / len(days) if row["available"] else None,
                recent_n=int(n.sum()) if ok else None,
                recent_one_to_three=int(n.between(1, 3).sum()) if ok else None,
                recent_mean_entries=float(n.mean()) if ok else None,
            )
    differences, frozen, prefix = {}, {}, {}
    for delay in DELAYS:
        label = str(delay)
        a = panel.loc[panel.delay.eq(delay)]
        series = {name: results[name][1][PRIMARY, delay] for name in BOOKS}
        reports = {name: books[name][label] for name in BOOKS}
        orders = {}
        for name in BOOKS:
            rows = _orders(days, ledgers[name], name, delay, a, series[name])
            orders[name] = rows
            sent = rows[rows.status.eq("sent")]
            row = reports[name]
            if row["available"] and len(sent) != row["n"]:
                raise ValueError("Funded counts disagree")
            row.update(
                sent=len(sent),
                eligible=int(sent.eligible.sum()) if name != ORIGINAL else None,
                flatten=int(sent.flatten.sum())
                if name == PRIMARY
                else len(sent[sent.eligible])
                if name == FLAT
                else 0
                if name == HOLD
                else None,
                floor_blocks=int(rows.status.eq("floor").sum()),
                fees=len(sent) * COST[delay] / 100 if row["available"] else None,
            )
        frozen[label] = _fixed_hold(
            days, orders[HOLD][orders[HOLD].status.eq("sent")], series[HOLD], series[PRIMARY]
        )
        prefix[label] = _prefix(days, reports, series, orders)
        for control in CONTROLS:
            differences[control, delay] = (
                series[PRIMARY]
                if control == "cash"
                else shared._difference(series[PRIMARY], series[control])
            )
    primary = shared._comparisons(days, differences, seed=SEED)
    matched = shared._comparisons(days, fixed, seed=SEED)
    for group in (primary, matched):
        for scenarios in group["comparisons"].values():
            for row in scenarios.values():
                _recent(row, recent)
    return dict(
        books=books,
        primary=dict(challenger=PRIMARY, **primary),
        matched=dict(repriced={k: v for k, v in MATCHED.items() if k != "base_static"}, **matched),
        frozen_hold=frozen,
        pre_floor=prefix,
    )


def stats(
    days,
    daily,
    hold_daily,
    flat_daily,
    v23_daily,
    reviews,
    actions,
    ledger,
    hold_ledger,
    flat_ledger,
    v23_ledger,
):
    """All frames are evaluation only. Control books have their own continuous capital."""
    days = shared._validate_days(days)
    panel = _panel(days, reviews, actions)
    daily = dict(zip(BOOKS, (daily, hold_daily, flat_daily, v23_daily), strict=True))
    ledgers = dict(zip(BOOKS, (ledger, hold_ledger, flat_ledger, v23_ledger), strict=True))
    frames = {str(delay): panel.loc[panel.delay.eq(delay)] for delay in DELAYS}
    return dict(
        scope=(
            "Exploratory ES proxy on reused dates. Whole-month draws condition on observed "
            "training and routes. The pre-floor prefix is a descriptive stopping-time subset."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        recent_dates=sum(d >= "2025" for d in days),
        months=len({d[:7] for d in days}),
        seed=SEED,
        draws=shared.DRAWS,
        **_portfolios(days, daily, ledgers, panel),
        forecast={
            k: dict(all=_forecast(v), annual=shared._yearly(v, _forecast))
            for k, v in frames.items()
        },
        sweeps={
            k: dict(all=_economics(v), annual=shared._yearly(v, _economics))
            for k, v in frames.items()
        },
    )
