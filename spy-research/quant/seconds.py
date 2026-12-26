"""Seconds-level /NQ snapshot experiment. No live feed or fabricated quotes."""

from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from .diagnostics import Calibration, costs
from .model import Risk, Settings, Trade
from .research import bootstrap, metrics

NY = ZoneInfo("America/New_York")
BASE = Settings(max_hold_seconds=60)
FEATURES = [
    "move_1",
    "move_4",
    "move_10",
    "move_20",
    "move_40",
    "recent_vol_ratio",
    "volatility",
    "efficiency",
    "range_location",
    "session_fraction",
]


def observations(path):
    frame = pd.read_csv(
        path,
        dtype={"nq_ticks": "int64"},
        parse_dates=["timestamp"],
        date_format="%Y-%m-%d %H:%M:%S",
    )
    stamps = frame.timestamp
    if (
        frame.empty
        or stamps.duplicated().any()
        or not stamps.is_monotonic_increasing
        or not frame.nq_ticks.between(4000, 400000).all()
    ):
        raise ValueError("Need increasing, unique Eastern timestamps and valid NQ ticks")
    seconds = (stamps - stamps.dt.normalize()).dt.total_seconds().to_numpy(dtype=np.int32)
    prices = frame.nq_ticks.to_numpy()
    cal = xc.get_calendar("XNYS").schedule.loc["2021":"2025"]
    eligible = cal.index[(cal.close - cal.open) == pd.Timedelta(hours=6, minutes=30)]
    for day in eligible:
        a, b = stamps.searchsorted([day + pd.Timedelta("9h30m"), day + pd.Timedelta("16h")])
        yield str(day.date()), seconds[a:b], prices[a:b]


def features(t, p):
    """Rows and causal features. t measures whole seconds since Eastern midnight."""
    if len(t) < 41:
        return np.array([], dtype=int), np.empty((0, len(FEATURES)))
    at = np.flatnonzero(
        (t >= 34500) & (t < 57300) & (t % 15 <= 4) & np.r_[True, np.diff(t // 15) > 0]
    )
    at = at[at >= 40]
    gap = np.cumsum(np.r_[False, np.diff(t) > 6])
    at = at[gap[at] == gap[at - 40]]
    h = np.lib.stride_tricks.sliding_window_view(p, 41)[at - 40]
    steps = np.diff(h, axis=1)
    rms = np.sqrt(np.mean(steps**2, axis=1)).clip(min=1)
    recent = np.sqrt(np.mean(steps[:, -10:] ** 2, axis=1))
    moves = [(h[:, -1] - h[:, -1 - k]) / (rms * np.sqrt(k)) for k in (1, 4, 10, 20, 40)]
    efficiency = (h[:, -1] - h[:, 0]) / np.abs(steps).sum(axis=1).clip(min=1)
    location = (h[:, -1] - h.min(axis=1)) / np.ptp(h, axis=1).clip(min=1)
    return at, np.column_stack(
        [*moves, recent / rms, rms, efficiency, location, (t[at] - 34200) / 23400]
    )


def markouts(t, p, at):
    """Indices of observable outcomes and their raw forward returns in ticks."""
    if not len(at):
        return np.array([], dtype=int), np.array([])
    entry = t.searchsorted(t[at] + 3)
    due = t[entry.clip(max=len(t) - 1)] + 60
    end = t.searchsorted(due)
    rows = np.flatnonzero(end < len(t))
    at, entry, end = at[rows], entry[rows], end[rows]
    gap = np.cumsum(np.r_[False, np.diff(t) > 6])
    good = (gap[at] == gap[end]) & (t[entry] - t[at] <= 6)
    return rows[good], (p[end[good]] - p[entry[good]])


def training_rows(t, p):
    at, x = features(t, p)
    rows, y = markouts(t, p, at)
    return x[rows], y.clip(-80, 80)


def simulate(day, t, p, at, forecasts, *, settings=BASE, threshold=8, delay=3):
    risk = Risk(settings)
    trades, counts = [], Counter()
    start = datetime.fromisoformat(day).replace(tzinfo=NY)

    def stamp(index):
        return (start + timedelta(seconds=int(t[index]))).astimezone(UTC)

    slip = settings.bar_cost_ticks
    flat_after = -1
    for row in np.flatnonzero(np.abs(forecasts) >= threshold):
        i = at[row]
        if i <= flat_after or risk.block(stamp(i), slip):
            continue
        j = t.searchsorted(t[i] + delay)
        if j == len(t) or t[j] - t[i] > 6:
            counts["cancelled"] += 1
            continue
        side = 1 if forecasts[row] > 0 else -1
        price = int(p[j]) + side * slip
        reason = "timeout"
        due = t[j] + settings.max_hold_seconds
        for k in range(j + 1, len(t)):
            if t[k] - t[k - 1] > 6:
                reason = risk.halted = "position_gap"
                counts["exposed_gaps"] += 1
                break
            if t[k] >= due:
                break
            if t[k] + 3 < due and side * (p[k] - price) <= -settings.stop_ticks:
                reason = "stop"
                due = t[k] + 3
        else:
            raise ValueError(f"Unresolved exposure on {day} from {stamp(j)}")
        flat_after = k
        trade = Trade(
            stamp(i),
            stamp(j),
            stamp(k),
            side,
            price,
            int(p[k]) - side * slip,
            reason,
            2 * settings.fee_cents,
        )
        risk.record(trade)
        trades.append(trade)
    return trades, counts


def fit_model(days):
    samples = [training_rows(t, p) for day, t, p in days if day < "2023"]
    x = np.vstack([a for a, _ in samples])
    y = np.concatenate([b for _, b in samples])
    if len(x) < 100000:
        raise ValueError("Insufficient training observations for the fixed design")
    model = HistGradientBoostingRegressor(
        max_iter=60,
        max_leaf_nodes=7,
        learning_rate=0.06,
        min_samples_leaf=500,
        l2_regularization=10.0,
        early_stopping=False,
        random_state=37517,
    )
    with threadpool_limits(limits=2):
        model.fit(x, y)
    return model, len(x)


def study(path):
    days = list(observations(path))
    model, n = fit_model(days)
    holdout = [(d, t, p) for d, t, p in days if d >= "2023"]
    variants = {
        "Base case": {},
        "Extra tick": {"settings": replace(BASE, bar_cost_ticks=3)},
        "Longer delay": {"delay": 6},
        "No costs": {"settings": replace(BASE, bar_cost_ticks=0, fee_cents=0)},
        "Lower hurdle": {"threshold": 2},
        "Stay flat": None,
    }
    results = {k: [] for k in variants}
    daily, missing = {}, []
    issues = {name: Counter() for name in variants}
    audit = Counter()
    calibration = Calibration()
    flat_runs = {}
    for day, t, p in days:
        if not len(t):
            continue
        starts = np.flatnonzero(np.r_[True, (np.diff(p) != 0) | (np.diff(t) > 6)])
        durations = t[np.r_[starts[1:] - 1, len(t) - 1]] - t[starts]
        if durations.max() >= 60:
            flat_runs[day] = int(durations.max())
    with threadpool_limits(limits=1):
        for day, t, p in holdout:
            daily[day] = 0
            idx, x = features(t, p)
            audit["observations"] += len(t)
            audit["decisions"] += len(idx)
            if not len(idx):
                missing.append(day)
                calibration.add(np.array([]), np.array([]))
                continue
            estimated = model.predict(x)
            mask, raw = markouts(t, p, idx)
            calibration.add(estimated[mask], raw)
            audit["over_hurdle"] += int(np.count_nonzero(np.abs(estimated) >= 8))
            for name, params in variants.items():
                if params is None:
                    continue
                trades, events = simulate(day, t, p, idx, estimated, **params)
                results[name].extend(trades)
                issues[name].update(events)
                if name == "Base case":
                    daily[day] = sum(tr.net_cents for tr in trades)
                    audit.update(events)
    base = results["Base case"]
    annual = {
        str(y): metrics([tr for tr in base if tr.entry_ts.year == y]) for y in (2023, 2024, 2025)
    }
    interval = bootstrap(list(daily.values()))
    stress = {key: metrics(value) for key, value in results.items()}
    coverage = 1 - len(missing) / len(daily)
    checks = {
        "At least 100 trades": len(base) >= 100,
        "At least 90% of sessions observed": coverage >= 0.9,
        "Positive in each year": all(a["net"] > 0 for a in annual.values()),
        "Survives extra friction": stress["Extra tick"]["net"] > 0,
        "Survives longer delay": stress["Longer delay"]["net"] > 0,
        "Positive lower confidence bound": interval[0] > 0,
    }
    report = dict(
        quality_sensitivity=_quality_check(days, flat_runs),
        calibration=calibration.summary(),
        flat_runs_seconds=flat_runs,
        diagnostic_costs=costs(daily, results["Lower hurdle"], BASE),
        strategy="seconds",
        test=[min(daily), max(daily)],
        sessions=len(daily),
        annual=annual,
        daily=daily,
        stress=stress,
        interval=interval,
        checks=checks,
        coverage=coverage,
        missing=missing,
        train_rows=n,
        audit=dict(audit),
        features=FEATURES,
        decisions_covered=audit["decisions"] / (1520 * len(daily)),
        scenario_events=issues,
        verdict="Further paper testing" if all(checks.values()) else "Reject",
    )
    return report, base, results["Lower hurdle"]


def _quality_check(days, flat_runs):
    """Post-hoc check only. Knowing a whole day's data quality requires hindsight."""
    kept = [row for row in days if row[0] not in flat_runs and len(row[1])]
    model, rows = fit_model(kept)
    base, active = [], []
    tested = 0
    with threadpool_limits(limits=1):
        for day, t, p in kept:
            if day < "2023":
                continue
            idx, x = features(t, p)
            if not len(idx):
                continue
            tested += 1
            score = model.predict(x)
            base.extend(simulate(day, t, p, idx, score)[0])
            active.extend(simulate(day, t, p, idx, score, threshold=2)[0])
    return {
        "train_rows": rows,
        "test_sessions": tested,
        "base": metrics(base),
        "lower_hurdle": metrics(active),
    }
