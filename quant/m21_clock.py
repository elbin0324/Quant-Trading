"""Reprice fixed decisions on observed ES seconds. No new fits or account routing."""

import csv
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import read
from .m4_quotes import PRICE_MAX, PRICE_MIN
from .m12_execution import HOLD
from .m21_paths import DELAYS, KEY
from .m21_paths import paths as replay

SOURCES = ("pilot", "tbbo", "july")
ARMS = ("static", "trail")


def _calendar():
    """Freeze the V20 dates independently of the new detector and its predictions."""
    with Path("artifacts/model20/sessions.csv").open(newline="") as stream:
        dates = {
            r["date"]: (r["source"], int(r["observed_es_seconds"])) for r in csv.DictReader(stream)
        }
    if Counter(src for src, _ in dates.values()) != dict(pilot=20, tbbo=4, july=12):
        raise ValueError("Unexpected V20 cross-clock calendar")
    return dates


def _seconds(data, day, source, count):
    folder = data / "m3_second" if source == "pilot" else data / "m18_ticks" / source
    a = np.load(folder / f"{day}.npy", allow_pickle=False)
    if a.ndim != 2 or a.shape[1] != 5 or not len(a):
        raise ValueError("Invalid ES seconds matrix")
    s, es, size, mes, qty = a.T
    present = ~np.isnan(mes)
    if (
        not np.isfinite(a[:, :3]).all()
        or (s % 1).any()
        or s[0] < 1
        or s[-1] > 82800
        or (np.diff(s) <= 0).any()
        or not np.array_equal(present, ~np.isnan(qty))
        or (source != "pilot" and present.any())
    ):
        raise ValueError("Invalid fine clock or unexpected MES data")
    for price, volume in ((es, size), (mes[present], qty[present])):
        if (
            not np.isfinite(price).all()
            or not np.isfinite(volume).all()
            or (price < PRICE_MIN).any()
            or (price > PRICE_MAX).any()
            or (price % 0.25).any()
            or (volume <= 0).any()
            or (volume % 1).any()
        ):
            raise ValueError("Invalid trade price or volume")
    a = a[s < 82800]
    if not len(a) or len(a) != count:
        raise ValueError("Second count differs from the registered V20 evidence")
    return a


def _inputs(events, scores, paths, dates):
    """Match on identifiers, never on DataFrame position or the price subsequently observed."""
    keys = KEY[:2]
    e = events.loc[events.date.isin(dates), [*keys, "d", "r", "mark"]]
    f = scores.loc[scores.date.isin(dates), [*keys, "full_side"]]
    p = paths[paths.date.isin(dates)]
    group = e.merge(f, on=keys, validate="1:1")
    if (
        len(group) != len(e)
        or len(group) != len(f)
        or not group.full_side.isin([-1, 0, 1]).all()
        or not group.d.isin([-1, 1]).all()
        or not group.r.ge(12).all()
        or not group.s.between(1, 82799).all()
        or not group.mark.between(PRICE_MIN * 4, PRICE_MAX * 4).all()
        or not (group[["s", "r", "mark"]] % 1).eq(0).all().all()
    ):
        raise ValueError("Inconsistent V21 contact, score or path IDs")
    original = _index(p)
    if set(original) != {
        (day, s, side, delay)
        for day, s in e[keys].itertuples(index=False, name=None)
        for side in (-1, 1)
        for delay in DELAYS
    }:
        raise ValueError("Inconsistent original V21 path IDs")
    return group.sort_values(keys), original


def _index(paths):
    return paths.set_index(KEY, verify_integrity=True).to_dict("index")


def _integer(value):
    if pd.isna(value):
        return None
    if not np.isfinite(value) or int(value) != value:
        raise ValueError("Expected a whole number")
    return int(value)


def _flag(value):
    if pd.isna(value) or value not in (0, 1):
        raise ValueError("Invalid interruption flag")
    return bool(value)


def _path(record, side, mark, mes=None):
    """Retain derived moves and times. Never release source trade records."""
    entry_s, entry = map(_integer, (record["entry_s"], record["entry"]))
    if (entry_s is None) != (entry is None):
        raise ValueError("Incomplete entry reference")
    result = dict(
        entry_s=entry_s,
        entry_gap=_flag(record["entry_gap"]),
        lag_ticks=side * (entry - int(mark)) if entry is not None else None,
        touch_s=_integer(record["touch_s"]),
    )
    for arm in ARMS:
        exit_s, price = map(_integer, (record[arm + "_exit_s"], record[arm + "_exit"]))
        reason = record[arm + "_reason"]
        gross = record[arm + "_gross"]
        move = mes_delta = None
        if reason == "unresolved":
            if exit_s is not None or price is not None or not pd.isna(gross):
                raise ValueError("An unpriced path received a value")
        else:
            if entry is None or price is None or exit_s is None or exit_s < entry_s:
                raise ValueError("Missing entry or invalid exit")
            move = side * (price - entry)
            if move * 125 != gross:
                raise ValueError("Gross does not reconcile to ticks")
            if mes is not None and entry_s in mes and exit_s in mes and not record[arm + "_gap"]:
                mes_delta = side * (mes[exit_s] - mes[entry_s]) - move
        result[arm] = dict(
            trigger_s=_integer(record[arm + "_trigger_s"]),
            exit_s=exit_s,
            reason=reason,
            gap=_flag(record[arm + "_gap"]),
            gross_ticks=move,
            mes_delta_ticks=mes_delta,
        )
    return result


def _case(key, original, full, thin, mes, original_mark, fine_mark):
    _, _, side, delay = key
    return dict(
        side=side,
        delay=delay,
        original=_path(original[key], side, original_mark),
        full=_path(full[key], side, fine_mark, mes),
        thin=_path(thin[key], side, fine_mark),
    )


def _day(data, day, source, count, events, original, horizon):
    fine = _seconds(data, day, source, count)
    path = data / "m2" / f"{day}.npy"
    coarse = read(path)[:, :2] if path.exists() else np.empty((0, 2))
    t, i, j = np.intersect1d(fine[:, 0], coarse[:, 0], assume_unique=True, return_indices=True)
    thin = fine[i, :2]
    present = np.isfinite(fine[:, 3])
    info = dict(
        date=day,
        source=source,
        coarse_seconds=len(coarse),
        es_seconds=len(fine),
        mes_seconds=int(present.sum()),
        common_seconds=len(t),
        equal_prices=int((thin[:, 1] == coarse[j, 1]).sum()),
    )
    if events.empty:
        return info, []
    idx = coarse[:, 0].searchsorted(events.s)
    if (
        (idx >= len(coarse)).any()
        or not np.array_equal(coarse[idx, 0], events.s)
        or not np.array_equal(coarse[idx, 1] * 4, events.mark)
    ):
        raise ValueError("Decision does not match an original ES observation")

    supported = events.loc[events.s.isin(t), ["date", "s", "d", "r", "mark"]].copy()
    if not supported.empty:
        supported["mark"] = (thin[t.searchsorted(supported.s), 1] * 4).astype(int)
        full = _index(replay(day, fine[:, :2], supported, horizon=horizon))
        sparse = _index(replay(day, thin, supported, horizon=horizon))
        mes = {int(s): int(p * 4) for s, p in fine[present][:, [0, 3]]}
    marks = dict(zip(supported.s, supported.mark, strict=True))
    rows = []
    for event in events.itertuples():
        s = int(event.s)
        row = dict(
            date=day,
            s=s,
            d=int(event.d),
            r=int(event.r),
            full_side=int(event.full_side),
            support="matched",
            decision_delta_ticks=None,
            paths=[],
        )
        if s not in marks:
            row["support"] = "absent" if fine[0, 0] <= s <= fine[-1, 0] else "outside"
        else:
            row["decision_delta_ticks"] = int(marks[s] - event.mark)
            row["paths"] = [
                _case((day, s, side, delay), original, full, sparse, mes, event.mark, marks[s])
                for side in (-1, 1)
                for delay in DELAYS
            ]
        rows.append(row)
    return info, rows


def _usable(path, arm):
    return not path["entry_gap"] and not path[arm]["gap"] and path[arm]["gross_ticks"] is not None


def _compare(cases, arm, reference):
    """Full one-second closes minus the indicated reference on clean paired paths only."""
    pairs = [(c["full"], c[reference]) for c in cases]
    clean = [(a, b) for a, b in pairs if _usable(a, arm) and _usable(b, arm)]
    changes = [a[arm]["gross_ticks"] - b[arm]["gross_ticks"] for a, b in clean]
    lags = [a["lag_ticks"] - b["lag_ticks"] for a, b in clean]
    missing = sum(a[arm]["gross_ticks"] is None or b[arm]["gross_ticks"] is None for a, b in pairs)
    return dict(
        paths=len(pairs),
        unpriced=missing,
        interrupted_priced=len(pairs) - missing - len(clean),
        paired=len(clean),
        entry_time_changed=sum(a["entry_s"] != b["entry_s"] for a, b in clean),
        lag_changed=sum(v != 0 for v in lags),
        lag_sum_abs_ticks=sum(map(abs, lags)) if clean else None,
        lag_delta_ticks=sum(lags) if clean else None,
        full_lag_ticks=sum(a["lag_ticks"] for a, _ in clean) if clean else None,
        full_gross_ticks=sum(a[arm]["gross_ticks"] for a, _ in clean) if clean else None,
        management_time_changed=sum(a["touch_s"] != b["touch_s"] for a, b in clean),
        trigger_time_changed=sum(a[arm]["trigger_s"] != b[arm]["trigger_s"] for a, b in clean),
        exit_time_changed=sum(a[arm]["exit_s"] != b[arm]["exit_s"] for a, b in clean),
        reason_changed=sum(a[arm]["reason"] != b[arm]["reason"] for a, b in clean),
        gross_changed=sum(v != 0 for v in changes),
        sum_abs_ticks=sum(map(abs, changes)) if clean else None,
        delta_ticks=sum(changes) if clean else None,
    )


def _comparison(cases, arm, pilot):
    full = [c["full"][arm] for c in pilot if _usable(c["full"], arm)]
    mes = [leg["mes_delta_ticks"] for leg in full if leg["mes_delta_ticks"] is not None]
    return dict(
        full_minus_original=_compare(cases, arm, "original"),
        full_minus_thin=_compare(cases, arm, "thin"),
        mes_minus_es=dict(
            pilot_paths=len(pilot),
            pilot_clean=len(full),
            paired=len(mes),
            changed=sum(x != 0 for x in mes),
            sum_abs_ticks=sum(map(abs, mes)) if mes else None,
            delta_ticks=sum(mes) if mes else None,
        ),
    )


def _summary(days, rows):
    pilot = {day["date"] for day in days if day["source"] == "pilot"}
    result = dict(
        dates=len(days),
        dates_with_coarse=sum(d["coarse_seconds"] > 0 for d in days),
        es_seconds=sum(d["es_seconds"] for d in days),
        mes_seconds=sum(d["mes_seconds"] for d in days),
        common_seconds=sum(d["common_seconds"] for d in days),
        equal_prices=sum(d["equal_prices"] for d in days),
    )
    for label in ("both_sides", "selected_side"):
        selected = label == "selected_side"
        population = [r for r in rows if not selected or r["full_side"] != 0]
        matched = [r for r in population if r["support"] == "matched"]
        by_delay = {}
        for delay in DELAYS:
            cases, subset = [], []
            for row in matched:
                for case in row["paths"]:
                    if case["delay"] != delay or selected and case["side"] != row["full_side"]:
                        continue
                    cases.append(case)
                    if row["date"] in pilot:
                        subset.append(case)
            by_delay[str(delay)] = {arm: _comparison(cases, arm, subset) for arm in ARMS}
        result[label] = dict(
            contacts=len(population),
            matched=len(matched),
            matched_dates=len({row["date"] for row in matched}),
            different_decision_price=sum(r["decision_delta_ticks"] != 0 for r in matched),
            outside=sum(r["support"] == "outside" for r in population),
            absent=sum(r["support"] == "absent" for r in population),
            by_delay=by_delay,
        )
    return result


def summarize(report):
    """Recompute diagnostics from released contact and path records."""
    days, rows = report["dates"], report["contacts"]
    result = {"all": _summary(days, rows)}
    for name in SOURCES:
        group = [d for d in days if d["source"] == name]
        dates = {d["date"] for d in group}
        result[name] = _summary(group, [r for r in rows if r["date"] in dates])
    return result


def _validate_path(item, s, delay, mes_allowed, horizon):
    entry, touch = item["entry_s"], item["touch_s"]
    due = s + horizon
    for value in (entry, touch, item["lag_ticks"]):
        if value is not None:
            _integer(value)
    if (
        (entry is None) != (item["lag_ticks"] is None)
        or (entry is None and not item["entry_gap"])
        or (entry is not None and not s + delay <= entry < due)
        or (touch is not None and (item["entry_gap"] or not entry < touch < due - delay))
        or (touch is None and item["static"] != item["trail"])
    ):
        raise ValueError("Invalid clock entry or management state")
    for arm in ARMS:
        leg = item[arm]
        at, end = leg["trigger_s"], leg["exit_s"]
        reason = leg["reason"]
        for value in (at, end, leg["gross_ticks"], leg["mes_delta_ticks"]):
            if value is not None:
                _integer(value)
        if (
            reason not in ("stop", "target", "time", "trail", "gap", "unresolved")
            or leg["gap"] != (reason in ("gap", "unresolved"))
            or (item["entry_gap"] and not leg["gap"])
            or (reason == "unresolved") != (end is None)
            or (end is None) != (leg["gross_ticks"] is None)
            or (at is not None and (entry is None or not entry < at < due))
            or (end is not None and (entry is None or not entry <= end < 82800))
            or (reason == "time" and end < due)
            or (reason == "trail" and (arm != "trail" or touch is None))
            or (reason == "time" and at is not None and at + delay < due)
            or (
                reason in ("stop", "target", "trail")
                and (at is None or end < at + delay or at + delay >= due)
            )
            or (leg["mes_delta_ticks"] is not None and (not mes_allowed or leg["gap"]))
        ):
            raise ValueError("Invalid clock exit or MES comparison")


def _same_prices(marks, event, row, case, tape):
    """Every use of one timestamp on one source must imply the same ES price."""
    fine = tape != "original"
    path = case[tape]
    side = case["side"]

    def check(s, ticks):
        key = event.date, fine, s
        if not PRICE_MIN * 4 <= ticks <= PRICE_MAX * 4 or marks.setdefault(key, ticks) != ticks:
            raise ValueError("Clock evidence implies inconsistent ES marks")

    mark = event.mark + (row["decision_delta_ticks"] if fine else 0)
    check(event.s, mark)
    if path["entry_s"] is None:
        return
    entry = mark + side * path["lag_ticks"]
    check(path["entry_s"], entry)
    for arm in ARMS:
        leg = path[arm]
        if leg["exit_s"] is not None:
            check(leg["exit_s"], entry + side * leg["gross_ticks"])


def _duration(horizon):
    if not isinstance(horizon, (int, np.integer)) or horizon not in (HOLD, 1800):
        raise ValueError("Expected 600 or 1800 whole seconds")
    return int(horizon)


def verify(report, events, scores, paths, *, horizon=HOLD):
    """Verify registration, parent labels and arithmetic without distributing raw tapes."""
    if _duration(horizon) != report.get("horizon_s", HOLD):
        raise ValueError("Unexpected clock horizon")
    dates = _calendar()
    events, original = _inputs(events, scores, paths, dates)
    if [(d["date"], d["source"], d["es_seconds"]) for d in report["dates"]] != [
        (day, *dates[day]) for day in sorted(dates)
    ]:
        raise ValueError("Clock calendar changed")
    matched = Counter(
        (row["date"], row["decision_delta_ticks"] == 0)
        for row in report["contacts"]
        if row["support"] == "matched"
    )
    counts = Counter(row["date"] for row in report["contacts"])
    for d in report["dates"]:
        if (
            not 0
            <= d["equal_prices"]
            <= d["common_seconds"]
            <= min(d["es_seconds"], d["coarse_seconds"])
            or not 0 <= d["mes_seconds"] <= d["es_seconds"]
            or (d["source"] != "pilot" and d["mes_seconds"])
            or counts[d["date"]] > d["coarse_seconds"]
            or matched[d["date"], True] > d["equal_prices"]
            or matched[d["date"], False] > d["common_seconds"] - d["equal_prices"]
        ):
            raise ValueError("Inconsistent second counts")
    marks = {}
    for event, row in zip(events.itertuples(), report["contacts"], strict=True):
        if any(getattr(event, k) != row[k] for k in ("date", "s", "d", "r", "full_side")):
            raise ValueError("Clock audit changed a signal")
        if row["support"] not in ("matched", "absent", "outside") or (
            (row["support"] == "matched") != (row["decision_delta_ticks"] is not None)
        ):
            raise ValueError("Unknown matched-clock status")
        expected = [(side, delay) for side in (-1, 1) for delay in DELAYS]
        if row["support"] != "matched":
            expected = []
        else:
            _integer(row["decision_delta_ticks"])
        if [(c["side"], c["delay"]) for c in row["paths"]] != expected:
            raise ValueError("Clock audit has missing or duplicated directions")
        for case in row["paths"]:
            key = tuple(row[k] if k in row else case[k] for k in KEY)
            if case["original"] != _path(original[key], case["side"], event.mark):
                raise ValueError("Original path changed")
            for name in ("original", "full", "thin"):
                mes_allowed = name == "full" and dates[event.date][0] == "pilot"
                _validate_path(case[name], event.s, case["delay"], mes_allowed, horizon)
                _same_prices(marks, event, row, case, name)
    if summarize(report) != report["summary"]:
        raise ValueError("Clock summary disagrees with released paths")


def audit(events, scores, paths, *, data=Path("data"), horizon=HOLD):
    """Retain all original decisions on the 36 prior dates, even when a clock cannot be matched."""
    horizon = _duration(horizon)
    dates = _calendar()
    group, original = _inputs(events, scores, paths, dates)
    report = dict(
        evidence="Familiar partial trade tapes. Fixed decisions, overlapping paths, no fills or account.",
        units="ES quarter-point ticks, seconds after the prior 18:00 Eastern.",
        dates=[],
        contacts=[],
    )
    if horizon != HOLD:
        report["horizon_s"] = horizon
    for day in sorted(dates):
        info, rows = _day(Path(data), day, *dates[day], group[group.date == day], original, horizon)
        report["dates"].append(info)
        report["contacts"].extend(rows)
    report["summary"] = summarize(report)
    verify(report, events, scores, paths, horizon=horizon)
    return report
