"""V21 exploratory evaluation. Keep forecast, fixed-entry and funded comparisons separate."""

from datetime import date

import numpy as np
import pandas as pd

from .m20_selection import bands
from .m21_account import COST, DELAYS, MATCHED, POLICIES

SEED = 21021
DRAWS = 20_000
PRIMARY = "full_dynamic"
CONTROLS = ("cash", "base_dynamic", "full_static", "full_trail")
ID = ["date", "s"]


def _validate_days(days):
    days = list(days)
    if (
        not days
        or days != sorted(set(days))
        or any(not isinstance(d, str) or date.fromisoformat(d).isoformat() != d for d in days)
    ):
        raise ValueError("Expected the ordered, unique evaluation calendar")
    return days


def _integer(series):
    """CSV reloads may represent whole cents and counts as floats with missing values."""
    if not pd.api.types.is_numeric_dtype(series) or pd.api.types.is_bool_dtype(series):
        raise ValueError(f"Expected numeric values in {series.name}")
    observed = series.dropna()
    if not np.isfinite(observed).all() or (observed % 1).any():
        raise ValueError(f"Expected finite integers in {series.name}")
    return series.astype("Int64")


def _dollars(cents):
    return int(cents) / 100


def _totals(days, net):
    """Net in dollars, no deletion or zero imputation on an unidentified path."""
    empty = dict(
        available=False,
        net=None,
        recent=None,
        daily=None,
        annual=None,
        profitable_years=None,
        best_year=None,
        without_best_year=None,
        without_best_two_dates=None,
    )
    if net is None:
        return empty
    annual = {}
    for day, cents in zip(days, net, strict=True):
        annual[day[:4]] = annual.get(day[:4], 0) + int(cents)
    total = sum(annual.values())
    best = max(annual, key=annual.get)
    return dict(
        available=True,
        net=_dollars(total),
        recent=_dollars(sum(v for year, v in annual.items() if year >= "2025")),
        daily=_dollars(total) / len(days),
        annual={year: _dollars(v) for year, v in annual.items()},
        profitable_years=sum(v > 0 for v in annual.values()),
        best_year=best,
        without_best_year=_dollars(total - annual[best]),
        without_best_two_dates=_dollars(total - np.sort(net)[-2:].sum()),
    )


def _cadence(n):
    if n is None or not len(n):
        return None
    return bool(len(n) <= n.sum() <= 3 * len(n) and 2 * ((n >= 1) & (n <= 3)).sum() > len(n))


def _book(days, block):
    net, n, fixed = (_integer(block[k]) for k in ("net_cents", "n", "matched_dynamic_cents"))
    if (
        (n < 0).any()
        or ((n == 0) & (net != 0)).any()
        or not net.isna().equals(n.isna())
        or not net.isna().is_monotonic_increasing
    ):
        raise ValueError("Inconsistent settlement counts, cents or exposure lock")
    if block.policy.iat[0] in MATCHED:
        if (net.isna() & fixed.notna()).any() or ((n == 0) & (fixed != 0)).any():
            raise ValueError("Fixed cohort inconsistent with original orders")
    elif fixed.notna().any():
        raise ValueError("Unexpected repricing on an unmatched book")
    fixed = None if fixed.isna().any() else fixed.to_numpy(dtype=np.int64)
    if net.isna().any():
        net = n = None
    else:
        net = net.to_numpy(dtype=np.int64)
        n = n.to_numpy(dtype=np.int64)
    recent = np.array([d >= "2025" for d in days])
    row = dict(
        **_totals(days, net),
        n=int(n.sum()) if n is not None else None,
        active=int((n > 0).sum()) if n is not None else None,
        one_to_three=int(((n > 0) & (n <= 3)).sum()) if n is not None else None,
        cadence=_cadence(n),
        recent_cadence=_cadence(n[recent]) if n is not None else None,
    )
    return row, net, fixed


def _comparisons(days, series, *, seed=None):
    """One fixed family of calendar-paired contrasts with no post-hoc exclusions."""
    months, idx = np.unique([d[:7] for d in days], return_inverse=True)
    available = len(months) >= 2 and all(v is not None for v in series.values())
    multiplier = None
    if available:
        daily = np.column_stack(list(series.values()))
        monthly = np.zeros((len(months), daily.shape[1]), dtype=np.int64)
        np.add.at(monthly, idx, daily)
        avg, se, multiplier = bands(
            monthly, np.bincount(idx), seed=SEED if seed is None else seed, draws=DRAWS
        )
    reports, positive = {}, []
    for j, ((name, delay), net) in enumerate(series.items()):
        row = dict(
            **_totals(days, net),
            changed_dates=None if net is None else int(np.count_nonzero(net)),
            months_nonzero=None,
            cluster_se=None,
            simultaneous_lower=None,
        )
        if available:
            if abs(avg[j] - row["daily"]) > 1e-10:
                raise ArithmeticError("Monthly and daily contrasts disagree")
            row.update(months_nonzero=int(np.count_nonzero(monthly[:, j])), cluster_se=float(se[j]))
            if se[j] > 1e-12:
                row["simultaneous_lower"] = float(avg[j] - multiplier * se[j])
            positive.append(row["simultaneous_lower"] is not None and row["simultaneous_lower"] > 0)
        reports.setdefault(name, {})[str(delay)] = row
    return dict(
        available=available,
        multiplier=multiplier,
        all_positive_lower=all(positive) if available else None,
        comparisons=reports,
    )


def _difference(left, right):
    return None if left is None or right is None else left - right


def _account_series(days, daily):
    keys = ["policy", "scenario", "date"]
    expected = pd.MultiIndex.from_product([POLICIES, DELAYS, days], names=keys)
    observed = daily.set_index(keys, verify_integrity=True)
    if len(observed) != len(expected) or not expected.isin(observed.index).all():
        raise ValueError("Require a row for every planned account, delay and session")
    ordered = observed.reindex(expected).reset_index()
    reports, cash, fixed = {}, {}, {}
    for (name, delay), block in ordered.groupby(keys[:2], sort=False):
        row, net, matched = _book(days, block)
        reports.setdefault(name, {})[str(delay)] = row
        cash[name, delay] = net
        if name in MATCHED:
            fixed[name, delay] = _difference(matched, net)
    return reports, cash, fixed


def _portfolios(days, daily):
    reports, cash, fixed = _account_series(days, daily)
    contrasts = {}
    for control in CONTROLS:
        for delay in DELAYS:
            left = cash[PRIMARY, delay]
            contrasts[control, delay] = (
                left if control == "cash" else _difference(left, cash[control, delay])
            )
    return dict(
        books=reports,
        primary=dict(challenger=PRIMARY, **_comparisons(days, contrasts)),
        matched=dict(repriced=MATCHED, **_comparisons(days, fixed)),
    )


def _mean(x):
    return float(np.mean(x)) if len(x) else None


def _entries(frame):
    """Compare ordinary fixed-exit predictions on identical observations before routing."""
    d = frame.d.to_numpy()
    known = frame[["long_gross", "short_gross"]].notna().all(axis=1).to_numpy()
    long, short = (frame[k + "_gross"].to_numpy(dtype=float) for k in ("long", "short"))
    c = (long + short) / 2
    delta = d * (long - short) / 2
    risk = frame.r.to_numpy() * 1.25
    base, full = (frame[k + "_side"].to_numpy() for k in ("base", "full"))
    report = dict(
        n=len(frame),
        dates=frame.date.nunique(),
        paired=int(known.sum()),
        missing_pairs=int((~known).sum()),
        disagreements=int((base != full).sum()),
        disagreement_dates=frame.date[base != full].nunique(),
        base_only=int(((base != 0) & (full == 0)).sum()),
        full_only=int(((full != 0) & (base == 0)).sum()),
        opposite=int((full * base < 0).sum()),
    )
    losses = {}
    for name in ("zero", "base", "full"):
        if name == "zero":
            pred_c = pred_d = side = np.zeros(len(frame))
        else:
            pred_c, pred_d, side = (
                frame[name + "_" + field].to_numpy(dtype=float)
                for field in ("common", "direction", "side")
            )
        # Half the sum of the two side-specific squared errors. Each decision counts once.
        common_error = (pred_c - c)[known] ** 2
        direction_error = (pred_d - delta)[known] ** 2
        losses[name] = common_error + direction_error
        approvals = side != 0
        observed = approvals & known
        report[name] = dict(
            mse=_mean(losses[name]),
            normalized_mse=_mean(losses[name] / risk[known] ** 2),
            common_mse=_mean(common_error),
            direction_mse=_mean(direction_error),
            direction_regret=_mean((abs(delta) - np.sign(pred_d) * delta)[known]),
            approvals=int(approvals.sum()),
            approval_dates=frame.date[approvals].nunique(),
            approved_pairs=int(observed.sum()),
            predicted_gross=_mean((pred_c + abs(pred_d))[observed]),
            realized_gross=_mean((c + side * d * delta)[observed]),
        )
    report["full_minus_base_mse"] = _mean(losses["full"] - losses["base"])
    return report


def _management(frame):
    """One row per actionable side at +1R, even if the entry would not have been funded."""
    reached = frame.touch_s.notna()
    valid = reached & frame.improvement.notna() & frame.uplift.notna()
    chosen = frame.trail.eq(1)
    use = valid & chosen
    x = frame.loc[valid, "improvement"].to_numpy(float)
    y = frame.loc[valid, "uplift"].to_numpy(float)
    risk = frame.loc[valid, "r"].to_numpy(float) * 1.25
    return dict(
        sides=len(frame),
        reached=int(reached.sum()),
        dates=frame.date[reached].nunique(),
        paired=len(x),
        missing_pairs=int((reached & frame.improvement.isna()).sum()),
        without_forecast=int((reached & frame.uplift.isna()).sum()),
        trail=int(chosen.sum()),
        trail_paired=int(use.sum()),
        mse=_mean((x - y) ** 2),
        zero_mse=_mean(x**2),
        normalized_mse=_mean(((x - y) / risk) ** 2),
        normalized_zero_mse=_mean((x / risk) ** 2),
        predicted_on_trail=_mean(frame.uplift[use].to_numpy(float)),
        realized_on_trail=_mean(frame.improvement[use].to_numpy(float)),
        realized_all_trail=_mean(x),
    )


def _yearly(frame, measure):
    return {year: measure(a) for year, a in frame.groupby(frame.date.str[:4])}


def _decisions(days, events, paths, scores):
    if (
        events.empty
        or not events.date.isin(days).all()
        or events.duplicated(ID).any()
        or len(paths) != 4 * len(events)
        or len(scores) != len(events)
        or not events.d.isin([-1, 1]).all()
        or events[["s", "r", "ordinal"]].isna().any().any()
        or not _integer(events.r).ge(12).all()
        or not _integer(events.ordinal).ge(1).all()
        or not _integer(events.s).between(0, 82799).all()
    ):
        raise ValueError("Expected one decision and four side/clock paths per event")
    a = events[ID + ["d", "r", "ordinal"]].merge(scores, on=ID, validate="1:1")
    if len(a) != len(events) or not np.isfinite(a.r.to_numpy(float)).all():
        raise ValueError("Decision and forecast IDs differ")
    for name in ("base", "full"):
        common, direction, side = (
            a[f"{name}_{k}"].to_numpy(float) for k in ("common", "direction", "side")
        )
        if not np.isfinite([common, direction]).all() or not np.array_equal(
            side, np.where(common + abs(direction) > 3.72 + 1e-12, a.d * np.sign(direction), 0)
        ):
            raise ValueError("Unexpected ordinary forecast or entry side")
    return a


def _entry_report(a):
    return dict(
        all=_entries(a),
        first=_entries(a[a.ordinal.eq(1)]),
        repeat=_entries(a[a.ordinal.gt(1)]),
        annual=_yearly(a, _entries),
    )


def _diagnostics(days, events, paths, scores):
    a = _decisions(days, events, paths, scores)
    management, all_sides = {}, []
    for delay, code in ((6, "n"), (12, "z")):
        sides = []
        for sign, name in ((1, "long"), (-1, "short")):
            cols = [*ID, "touch_s", "static_gross", "static_net", "trail_net"]
            path = paths.loc[paths.side.eq(sign) & paths.delay.eq(delay), cols]
            frame = a[ID + ["r"]].merge(path, on=ID, validate="1:1", sort=False)
            if len(frame) != len(a):
                raise ValueError("Missing an event side or clock")
            for field in ("static_gross", "static_net", "trail_net"):
                frame[field] = _integer(frame[field]).astype(float)
            if not frame.static_net.equals(frame.static_gross - COST[delay]):
                raise ValueError("Inconsistent fixed-exit gross and net")
            active = frame.touch_s.notna()
            if (
                (active & (frame.touch_s <= frame.s + delay)).any()
                or (active & (frame.touch_s + delay >= frame.s + 600)).any()
                or not frame.static_net[~active].equals(frame.trail_net[~active])
            ):
                raise ValueError("Expected an actionable manager before changing the exit")
            if delay == 6:
                a[name + "_gross"] = frame.static_gross / 100
            frame["improvement"] = (frame.trail_net - frame.static_net) / 100
            frame["uplift"] = a[f"{code}_{name}_uplift"]
            frame["trail"] = a[f"{code}_{name}_trail"]
            if (
                (frame.touch_s.isna() & frame.uplift.notna()).any()
                or not np.isfinite(frame.uplift.dropna()).all()
                or not frame.trail.isin((0, 1)).all()
                or not frame.trail.eq(frame.uplift.gt(0)).all()
            ):
                raise ValueError("Unexpected management clock or action")
            sides.append(frame)
        current = pd.concat(sides, ignore_index=True)
        all_sides.append(current[["date", "touch_s", "uplift"]])
        management[str(delay)] = dict(**_management(current), annual=_yearly(current, _management))
    touches = pd.concat(all_sides, ignore_index=True).dropna(subset="touch_s")
    if touches.uplift.isna().groupby(touches.date.str[:4]).nunique().gt(1).any():
        raise ValueError("Partial management score coverage in a forecast year")
    return dict(entry=_entry_report(a), management=management)


def stats(days, daily, events, paths, scores):
    """Use evaluation years only. Return USD unless the field describes counts or squared loss."""
    days = _validate_days(days)
    return dict(
        scope=(
            "Historical ES proxies. Fixed forecasts and routing on familiar dates. "
            "No correction for previous research or dependence across months."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        months=len({d[:7] for d in days}),
        seed=SEED,
        draws=DRAWS,
        **_portfolios(days, daily),
        **_diagnostics(days, events, paths, scores),
    )


def hurdle(events, scores):
    """Post-study bound using annual maxima. Never feed these values to the router."""
    columns = [*ID, "r", "d"]
    e = events.loc[events.date.ge("2021-01-01"), columns]
    a = e.merge(scores[ID + ["full_common", "full_direction", "full_side"]], on=ID, validate="1:1")
    if (
        a.empty
        or len(a) != len(e)
        or len(a) != len(scores)
        or a.r.isna().any()
        or not _integer(a.r).ge(12).all()
        or not a.d.isin([-1, 1]).all()
        or not np.isfinite(a[["full_common", "full_direction"]].to_numpy(float)).all()
    ):
        raise ValueError("Require an aligned full forecast and tick risk for every decision")
    a["gross"] = a.full_common + a.full_direction.abs()
    a["fraction"] = a.gross / (1.25 * a.r)
    threshold = COST[6] / 100 + 1e-12
    expected = np.where(a.gross > threshold, np.sign(a.full_direction) * a.d, 0)
    if not a.full_side.eq(expected).all():
        raise ValueError("Unexpected fee gate in hurdle calculation")
    approved = a[a.full_side.ne(0)]

    def bound(group):
        top = float(group.fraction.max())
        # Grant even rejected contacts the year's largest preferred value
        # per dollar of stop risk. Ignore occupancy, sign ties and capital.
        minimum = int(np.floor(threshold / (1.25 * top))) + 1 if top > 0 else None
        possible = group[group.r.ge(minimum)] if minimum is not None else group.iloc[:0]
        actual = group[group.full_side.ne(0)]
        if not actual.index.isin(possible.index).all():
            raise ArithmeticError("Approval outside annual upper bound")
        return dict(
            n=len(group),
            dates=group.date.nunique(),
            maximum_gross=float(group.gross.max()),
            maximum_fraction=top,
            required_r_ticks=minimum,
            ceiling_visits=len(possible),
            ceiling_dates=possible.date.nunique(),
            approvals=len(actual),
            approval_dates=actual.date.nunique(),
        )

    floor = a[a.r.eq(12)]
    annual = _yearly(a, bound)
    return dict(
        scope=(
            "Post-study upper bound on these recorded decisions only. "
            "The annual maximum was unknown when the decisions were made."
        ),
        n=len(a),
        dates=a.date.nunique(),
        fee=COST[6] / 100,
        annual=annual,
        ceiling_visits=sum(row["ceiling_visits"] for row in annual.values()),
        ceiling_dates=sum(row["ceiling_dates"] for row in annual.values()),
        approvals=len(approved),
        approval_dates=approved.date.nunique(),
        minimum_approved_ticks=int(approved.r.min()) if len(approved) else None,
        follow=int(approved.d.eq(approved.full_side).sum()),
        above_ordinary_budget=int((125 * approved.r + COST[6] > 12_000).sum()),
        above_stress_budget=int((125 * approved.r + COST[12] > 12_000).sum()),
        floor_r_ticks=12,
        at_floor=dict(
            n=len(floor),
            dates=floor.date.nunique(),
            hurdle_fraction=COST[6] / (125 * 12),
            maximum_gross=float(floor.gross.max()) if len(floor) else None,
            maximum_fraction=float(floor.fraction.max()) if len(floor) else None,
            approvals=int(floor.full_side.ne(0).sum()),
        ),
    )
