"""V23 robustness at two original timestamps on the registered one-second samples."""

from pathlib import Path

import numpy as np

from . import m21_clock
from .m2_sim import read
from .m4_quotes import PRICE_MAX, PRICE_MIN
from .m23_events import CUTOFF, RANGES, TOLERANCE, WAIT

KEY = ["date", "s"]
FIELDS = [*KEY, "sweep_s", "sweep_mark", "kind", "level_tick", "band", "d", "mark", "rule"]


def _setups(report, events, scores):
    dates = {d["date"] for d in report["dates"]}
    subset = events.loc[events.date.isin(dates), FIELDS]
    sides = scores.loc[scores.date.isin(dates), [*KEY, "base_side", "full_side"]]
    panel = subset.merge(sides, on=KEY, validate="1:1").sort_values(KEY)
    ticks = panel[["sweep_s", "sweep_mark", "level_tick", "band"]]
    if (
        len(panel) != len(report["contacts"])
        or not panel.rule.isin([-1, 1]).all()
        or not panel.full_side.eq(panel.rule).all()
        or not (panel.base_side.eq(0) | panel.base_side.eq(panel.rule)).all()
        or not panel.kind.isin(RANGES).all()
        or panel.duplicated(["date", "kind", "d"]).any()
        or not panel.sweep_s.ge(panel.kind.map({k: v[1] for k, v in RANGES.items()})).all()
        or not panel.s.le(CUTOFF).all()
        or not np.isfinite(ticks).all().all()
        or not (ticks % 1).eq(0).all().all()
        or not panel.band.ge(2).all()
        or not panel.sweep_mark.between(PRICE_MIN * 4, PRICE_MAX * 4).all()
        or not panel.level_tick.between(PRICE_MIN * 4, PRICE_MAX * 4).all()
        or not (panel.s - panel.sweep_s).between(WAIT, WAIT + TOLERANCE).all()
        or not (panel.d * (panel.sweep_mark - panel.level_tick) >= panel.band).all()
        or not (panel.rule * (panel.mark - panel.level_tick) >= panel.band).all()
    ):
        raise ValueError("Inconsistent V23 sweep, response or side")
    return panel


def _sweeps(data, setups):
    """Only an exact ending second can corroborate a snapshot. Keep missing observations."""
    calendar = m21_clock._calendar()
    for day, group in setups.groupby("date", sort=False):
        coarse = read(data / "m2" / f"{day}.npy")
        fine = m21_clock._seconds(data, day, *calendar[day])
        for row in group.itertuples():
            i = coarse[:, 0].searchsorted(row.sweep_s)
            k = coarse[:, 0].searchsorted(row.sweep_s + WAIT)
            if (
                i == len(coarse)
                or coarse[i, 0] != row.sweep_s
                or coarse[i, 1] * 4 != row.sweep_mark
                or k == len(coarse)
                or coarse[k, 0] != row.s
            ):
                raise ValueError("Sweep or first response does not match a snapshot")
            j = fine[:, 0].searchsorted(row.sweep_s)
            if j < len(fine) and fine[j, 0] == row.sweep_s:
                yield int(fine[j, 1] * 4 - row.sweep_mark)
            else:
                yield None


def _check(event, row, delta):
    if (event.date, event.s) != (row["date"], row["s"]):
        raise ValueError("Sweep and response IDs differ")
    reached = response = None
    if delta is not None:
        if type(delta) is not int or not PRICE_MIN * 4 <= event.sweep_mark + delta <= PRICE_MAX * 4:
            raise ValueError("Invalid alternative sweep move")
        reached = bool(event.d * (event.sweep_mark + delta - event.level_tick) >= event.band)
    if row["decision_delta_ticks"] is not None:
        distance = event.mark + row["decision_delta_ticks"] - event.level_tick
        response = 1 if distance >= event.band else -1 if distance <= -event.band else 0
    return dict(
        kind=event.kind,
        sweep_s=int(event.sweep_s),
        sweep_delta_ticks=delta,
        sweep_reached=reached,
        response_side=response,
        model_side=int(event.base_side),
    )


def _counts(rows):
    sweep = [r for r in rows if r["check"]["sweep_reached"] is not None]
    decision = [r for r in rows if r["check"]["response_side"] is not None]
    both = [r for r in decision if r["check"]["sweep_reached"] is not None]
    confirmed = [r for r in both if r["check"]["sweep_reached"]]

    def responses(group):
        return dict(
            observed=len(group),
            same=sum(r["check"]["response_side"] == r["full_side"] for r in group),
            neutral=sum(r["check"]["response_side"] == 0 for r in group),
            opposite=sum(r["check"]["response_side"] == -r["full_side"] for r in group),
        )

    return dict(
        contacts=len(rows),
        sweep_observed=len(sweep),
        sweep_reached=sum(r["check"]["sweep_reached"] for r in sweep),
        decision=responses(decision),
        both_observed=len(both),
        decision_after_matched_sweep=responses(confirmed),
    )


def _extra(report):
    rows = report["contacts"]
    model = [r for r in rows if r["check"]["model_side"]]
    groups = {
        "all": rows,
        "model": model,
        "follow": [r for r in rows if r["d"] == r["full_side"]],
        "fade": [r for r in rows if r["d"] != r["full_side"]],
    }
    for kind in ("pre", "open"):
        groups[kind] = [r for r in rows if r["check"]["kind"] == kind]
    return dict(
        confirmation={key: _counts(v) for key, v in groups.items()},
        model=m21_clock.summarize(dict(dates=report["dates"], contacts=model)),
    )


def verify(report, events, scores, paths):
    """Verify the released calculations and rule, without access to the private tapes."""
    m21_clock.verify(report, events, scores, paths, horizon=1800)
    setups = _setups(report, events, scores)
    for event, row in zip(setups.itertuples(), report["contacts"], strict=True):
        if row["check"] != _check(event, row, row["check"]["sweep_delta_ticks"]):
            raise ValueError("Alternative crossing or response changed")
    for key, result in _extra(report).items():
        if result != report[key]:
            raise ValueError("Alternative clock summary changed")


def audit(events, scores, paths, data=Path("data")):
    """Freeze coarse levels, prescribed sides and model vetoes. Never reroute from fine marks."""
    report = m21_clock.audit(events, scores, paths, data=data, horizon=1800)
    setups = _setups(report, events, scores)
    for event, row, delta in zip(
        setups.itertuples(), report["contacts"], _sweeps(Path(data), setups), strict=True
    ):
        row["check"] = _check(event, row, delta)
    report.update(_extra(report))
    verify(report, events, scores, paths)
    return report
