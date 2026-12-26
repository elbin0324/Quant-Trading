"""Evaluate the response rule, its learned veto and the reverse side on identical clocks."""

import numpy as np

from . import m21_stats as shared
from .m21_account import COST, DELAYS, MATCHED
from .m22_stats import _accounts

SEED = 23023
PRIMARY = "full_dynamic"
MIRROR = "mirror_dynamic"
CONTROLS = ("cash", "base_dynamic", "full_static", MIRROR)
ID = ["date", "s"]


def _recent(row, dates):
    row["recent_daily"] = row["recent"] / dates if dates and row["available"] else None
    if row["available"] and not any(row["annual"].values()):
        row["best_year"] = None


def _portfolios(days, daily, mirror_daily):
    books, cash, fixed = _accounts(days, daily)
    mirror_books, reversed_cash, _ = _accounts(days, mirror_daily)
    books[MIRROR] = mirror_books[PRIMARY]
    contrasts = {}
    for control in CONTROLS:
        for delay in DELAYS:
            left = cash[PRIMARY, delay]
            if control == "cash":
                delta = left
            elif control == MIRROR:
                delta = shared._difference(left, reversed_cash[PRIMARY, delay])
            else:
                delta = shared._difference(left, cash[control, delay])
            contrasts[control, delay] = delta
    primary = shared._comparisons(days, contrasts, seed=SEED)
    matched = shared._comparisons(days, fixed, seed=SEED)
    recent = sum(d >= "2025" for d in days)
    for name, scenarios in books.items():
        for delay, row in scenarios.items():
            source, policy = (mirror_daily, PRIMARY) if name == MIRROR else (daily, name)
            n = source.n[
                source.policy.eq(policy) & source.scenario.eq(int(delay)) & source.date.ge("2025")
            ]
            _recent(row, recent)
            ok = row["available"] and recent > 0
            row.update(
                mean_entries=row["n"] / len(days) if row["available"] else None,
                recent_n=int(n.sum()) if ok else None,
                recent_one_to_three=int(n.between(1, 3).sum()) if ok else None,
                recent_mean_entries=float(n.mean()) if ok else None,
            )
    for group in (primary, matched):
        for scenarios in group["comparisons"].values():
            for row in scenarios.values():
                _recent(row, recent)
    return dict(
        books=books,
        primary=dict(challenger=PRIMARY, **primary),
        matched=dict(repriced=MATCHED, **matched),
    )


def _decisions(days, events, paths, scores):
    columns = [*ID, "kind", "rule", "d", "r"]
    if (
        events.empty
        or not events.date.isin(days).all()
        or len(events) != len(scores)
        or len(paths) != 4 * len(events)
        or not events.d.isin([-1, 1]).all()
        or not events.rule.isin([-1, 1]).all()
        or not events.kind.isin(["pre", "open"]).all()
        or events[["s", "r"]].isna().any().any()
        or not shared._integer(events.s).between(0, 82799).all()
        or not shared._integer(events.r).ge(12).all()
    ):
        raise ValueError("Expected a resolved rule side and four paths per decision")
    a = events[columns].merge(scores, on=ID, validate="1:1")
    known = a.predicted_gross.notna()
    annual = a.date.str[:4]
    if (
        len(a) != len(events)
        or not a.full_side.eq(a.rule).all()
        or not known.equals(a.prior_gross.notna())
        or known.groupby(annual).nunique().gt(1).any()
        or a.prior_gross.groupby(annual).nunique().gt(1).any()
        or not np.isfinite(a.loc[known, ["predicted_gross", "prior_gross"]].to_numpy(float)).all()
        or not a.base_side.eq(a.rule.where(a.predicted_gross.gt(COST[6] / 100 + 1e-12), 0)).all()
    ):
        raise ValueError("Rule, learned veto or annual prior differs")
    return a


def _outcomes(a, paths, delay):
    """Align both sides with each decision clock, retaining every unpriced outcome."""
    code = "n" if delay == 6 else "z"
    x = a.copy()
    for direction, name in ((1, "long"), (-1, "short")):
        cols = [*ID, "touch_s", "trail_gross", "trail_net", "static_net", "trail_gap"]
        path = paths.loc[paths.side.eq(direction) & paths.delay.eq(delay), cols]
        p = x[ID].merge(path, on=ID, validate="1:1", sort=False)
        if len(p) != len(x):
            raise ValueError("Missing side or clock")
        for field in ("trail_gross", "trail_net", "static_net"):
            p[field] = shared._integer(p[field]).astype(float)
        active = p.touch_s.notna()
        if (
            not x[f"{code}_{name}_trail"].eq(1).all()
            or not p.trail_gap.isin([True, False]).all()
            or (active & ((p.touch_s <= p.s + delay) | (p.touch_s + delay >= p.s + 1800))).any()
            or not p.trail_net.equals(p.trail_gross - COST[delay])
            or not p.trail_net[~active].equals(p.static_net[~active])
        ):
            raise ValueError("Incorrect deterministic trailing action or settlement")
        x[name] = p.trail_net / 100
        x[name + "_gap"] = p.trail_gap
    up = x.rule.eq(1)
    x["chosen"] = x.long.where(up, x.short)
    x["reverse"] = x.short.where(up, x.long)
    x["gross"] = x.chosen + COST[delay] / 100
    return x


def _forecast(x):
    """Six-second gross for the prescribed side only, matching the original learner."""
    valid = x.gross.notna() & x.predicted_gross.notna()
    observed = x.gross[valid].to_numpy(float)
    model = x.predicted_gross[valid].to_numpy(float)
    prior = x.prior_gross[valid].to_numpy(float)
    risk = 1.25 * x.r[valid].to_numpy(float)
    return dict(
        n=len(x),
        paired=len(observed),
        missing_outcome=int(x.gross.isna().sum()),
        without_forecast=int(x.predicted_gross.isna().sum()),
        mse=shared._mean((model - observed) ** 2),
        prior_mse=shared._mean((prior - observed) ** 2),
        zero_mse=shared._mean(observed**2),
        normalized_mse=shared._mean(((model - observed) / risk) ** 2),
        normalized_prior_mse=shared._mean(((prior - observed) / risk) ** 2),
        normalized_zero_mse=shared._mean((observed / risk) ** 2),
        predicted_gross=shared._mean(model),
        realized_gross=shared._mean(observed),
    )


def _directions(x):
    """Use jointly valued sides only for outcome comparisons. Count every opportunity."""
    known = x.chosen.notna() & x.reverse.notna()
    keep = x.base_side.ne(0)
    offered = x.chosen[known]
    opposite = x.reverse[known]
    retained = x.chosen[known & keep]
    declined = x.chosen[known & ~keep]
    veto = offered.where(keep, 0)
    return dict(
        n=len(x),
        dates=x.date.nunique(),
        paired=int(known.sum()),
        paired_gaps=int((known & (x.long_gap | x.short_gap)).sum()),
        missing_rule=int(x.chosen.isna().sum()),
        missing_mirror=int(x.reverse.isna().sum()),
        kept=int(keep.sum()),
        kept_dates=x.date[keep].nunique(),
        rejected=int((~keep).sum()),
        kept_pairs=len(retained),
        rejected_pairs=len(declined),
        rule_gross=shared._mean(x.gross[known]),
        rule_net=shared._mean(offered),
        mirror_net=shared._mean(opposite),
        margin=shared._mean(offered - opposite),
        learned_net=shared._mean(veto),
        kept_net=shared._mean(retained),
        rejected_net=shared._mean(declined),
        avoided_losses=round(float(-declined[declined < 0].sum()), 2),
        missed_gains=round(float(declined[declined > 0].sum()), 2),
    )


def _diagnostics(days, events, paths, scores):
    a = _decisions(days, events, paths, scores)
    directions = {}
    for delay in DELAYS:
        x = _outcomes(a, paths, delay)
        if delay == 6:
            forecast = dict(all=_forecast(x), annual=shared._yearly(x, _forecast))
        follow = x.rule.eq(x.d)
        directions[str(delay)] = dict(
            all=_directions(x),
            pre=_directions(x[x.kind.eq("pre")]),
            open=_directions(x[x.kind.eq("open")]),
            follow=_directions(x[follow]),
            fade=_directions(x[~follow]),
            annual=shared._yearly(x, _directions),
        )
    return dict(forecast=forecast, directions=directions)


def stats(days, daily, events, paths, scores, mirror_daily):
    """Report paired entry economics and the separate continuously funded simulations."""
    days = shared._validate_days(days)
    return dict(
        scope=(
            "Exploratory ES proxy response rule. Repeat use of the historical calendar. "
            "No allowance for earlier searches or dependence across months."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        recent_dates=sum(d >= "2025" for d in days),
        months=len({d[:7] for d in days}),
        seed=SEED,
        draws=shared.DRAWS,
        **_portfolios(days, daily, mirror_daily),
        **_diagnostics(days, events, paths, scores),
    )
