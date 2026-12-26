"""Paired V27 decision clocks and marked MES settlements, without account routing."""

import hashlib
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from . import m21_paths, m21_traces
from .m21_account import TICK
from .m23_events import KEY, META

ROOT = Path("artifacts")
EVAL = "2021-01-04"
HOLD = 1800


class Outcome(NamedTuple):
    """Aggregate cents, absolute release and actionable review seconds."""

    net: int
    gross: int
    release: int
    halt: bool
    mae: int
    mfe: int
    dd: int
    touch: int | None


def _check(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Changed V27 source {path}")
    return path


def _source(root, version, name):
    folder = root / f"model{version}"
    hashes = json.loads((folder / "sha256.json").read_text())
    return _check(folder / name, hashes[name])


def _events(root, version):
    path = _source(root, version, "events.csv.gz")
    e = pd.read_csv(path, usecols=META, float_precision="round_trip")[META]
    sweep = version == 24
    timing = (
        e.s.eq(e.sweep_s) & e.mark.eq(e.sweep_mark) & e.d.eq(e.rule)
        if sweep
        else (e.s - e.sweep_s).between(60, 69)
    )
    if (
        e.duplicated(KEY).any()
        or e.duplicated(["date", "kind", "d"]).any()
        or not (
            timing
            & e.d.isin((-1, 1))
            & e.rule.isin((-1, 1))
            & e.kind.isin(("open", "pre"))
            & e.sweep_s.ge(e.freeze_s)
            & e.r.ge(12)
            & e.band.ge(2)
            & ((e.sweep_mark - e.level_tick) * e.d >= e.band)
            & ((e.mark - e.level_tick) * e.rule >= e.band)
        ).all()
    ):
        raise ValueError(f"Invalid V{version} clock or geometry")
    return e.assign(phase="sweep" if sweep else "response")


def _paired(e, p):
    if (
        len(p) != 4 * len(e)
        or p.duplicated(m21_paths.KEY).any()
        or not p.side.isin((-1, 1)).all()
        or not p.delay.isin(m21_paths.DELAYS).all()
        or not pd.MultiIndex.from_frame(p[KEY]).isin(pd.MultiIndex.from_frame(e[KEY])).all()
    ):
        raise ValueError("Expected both directions and delays on each V27 clock")
    if p[["entry", *(arm + "_net" for arm in m21_paths.ARMS)]].isna().any().any():
        raise ValueError("Unpriced V27 commitment, cannot evaluate entire population")


def _archive(root, version):
    e = _events(root, version)
    p = pd.read_csv(_source(root, version, "paths.csv.gz"), float_precision="round_trip")
    _paired(e, p)
    return e, p


def _origins(sweeps, responses):
    """A response can refer to a different level only after simultaneous breaches."""
    link = responses.merge(
        sweeps, how="left", on=["date", "sweep_s"], validate="m:1", suffixes=("", "_first")
    )
    same = link.kind.eq(link.kind_first)
    for col in ("freeze_s", "level_tick", "high_tick", "low_tick", "band", "r"):
        same &= link[col].eq(link[col + "_first"])
    collision = link.kind.eq("pre") & link.kind_first.eq("open") & link.collision_first.gt(0)
    if not (
        link.sweep_mark.eq(link.sweep_mark_first) & link.d.eq(link.d_first) & (same | collision)
    ).all():
        raise ValueError("Response lacks a matching earlier breach or recorded collision")


def _combine(archives):
    _origins(archives[24][0], archives[23][0])
    events, paths = [], []
    for v in (24, 23):
        e, p = archives[v]
        if v == 23:
            # Do not append response metadata or its later availability to a breach.
            same = e.merge(events[0][[*KEY, "mark"]], on=KEY, how="left", validate="1:1")
            if not (same.mark_y.isna() | same.mark_x.eq(same.mark_y)).all():
                raise ValueError("Same-second V23 and V24 observations disagree")
            e = e.loc[same.mark_y.isna()]
            p = p.merge(e[KEY], on=KEY, validate="m:1")
        events.append(e)
        paths.append(p)
    return (
        pd.concat(events).sort_values(KEY, ignore_index=True),
        pd.concat(paths).sort_values(m21_paths.KEY, ignore_index=True),
    )


def population(root=ROOT):
    """Union first breaches and nonneutral responses. A same-second breach wins."""
    return _combine({v: _archive(Path(root), v) for v in (24, 23)})


def _signals(e):
    return e[KEY].assign(full_side=e.d, base_side=0)


def supplement(root=ROOT, *, data=Path("data")):
    """Explicitly archive only the missing V23 seed observations from verified ES files."""
    root, data = Path(root), Path(data)
    e = _events(root, 23)
    seed = e.loc[e.date < EVAL]
    coverage = json.loads(_source(root, 23, "coverage.json").read_text())
    hashes = {row["date"]: row["sources"]["m2"] for row in coverage}
    for day in seed.date.unique():
        _check(data / "m2" / f"{day}.npy", hashes[day])
    dest = root / "model27" / "seed.json.gz"
    dest.parent.mkdir(exist_ok=True, parents=True)
    m21_traces.record(seed, _signals(seed), dest, data=data, horizon=HOLD)
    return dest


def _merge(a, b):
    """Unify observed seconds from two archives without inventing intermediate marks."""
    tape = np.concatenate((a, b))
    tape = tape[np.argsort(tape[:, 0])]
    first = np.r_[True, np.diff(tape[:, 0]) != 0]
    if np.any(~first[1:] & (np.diff(tape[:, 1]) != 0)):
        raise ValueError("V23 and V24 mark the same second at different prices")
    return tape[first]


def verify(e, p, root=ROOT):
    """Rebuild every original clock (even displaced responses) and return ES tapes in ticks."""
    root = Path(root)
    archives = {v: _archive(root, v) for v in (24, 23)}
    for supplied, original, keys in zip(
        (e, p), _combine(archives), (KEY, m21_paths.KEY), strict=True
    ):
        ordered = supplied[original.columns].sort_values(keys, ignore_index=True)
        if not ordered.equals(original):
            raise ValueError("Supplied V27 events or paths differ from the source archives")

    tapes = {}
    for v, (events, paths) in archives.items():
        source = _source(root, v, "traces.json.gz")
        groups = (
            [(events, source)]
            if v == 24
            else [
                (events[events.date < EVAL], root / "model27" / "seed.json.gz"),
                (events[events.date >= EVAL], source),
            ]
        )
        for rows, file in groups:
            # This checks the complete 30-minute order sequence, including first
            # due fills, pre-decision staleness, actionable touches and gaps.
            restored = m21_traces.recover(rows, _signals(rows), file, paths, horizon=HOLD)
            for day, raw in restored.items():
                ticks = (raw * (1, 4)).astype(np.int64)
                tapes[day] = _merge(tapes[day], ticks) if day in tapes else ticks
    for row in archives[23][0].itertuples(index=False):
        t, ticks = tapes[row.date].T
        i = t.searchsorted(row.sweep_s)
        if t[i] != row.sweep_s or ticks[i] != row.sweep_mark:
            raise ValueError("Archive disagrees at the original sweep")
        if t[t.searchsorted(row.sweep_s + 60)] != row.s:
            raise ValueError("Response missed its first possible observation")
    return tapes


def _measure(values, gross, release, halt, touch):
    """Include the pre-entry zero mark when measuring pathwise peak-to-trough risk."""
    low, high = int(values.min()), int(values.max())
    drop = int((np.maximum.accumulate(values) - values).max())
    return Outcome(
        int(values[-1]), gross, release, halt, -low, max(high, 0), max(-low, drop), touch
    )


def _branches(path, tape):
    """Yield all attainable sizes and exit recipes. Already sold units remain flat."""
    t, ticks = tape.T
    cost = m21_paths.FEES[path.delay]
    arms = {"flat": "early", "static": "static", "trail": "trail"}
    touch = None if pd.isna(path.touch_s) else int(path.touch_s)
    start = int(t.searchsorted(path.entry_s))
    exits = {k: int(getattr(path, arm + "_exit_s")) for k, arm in arms.items()}
    stop = {k: int(t.searchsorted(at)) - start for k, at in exits.items()}
    prices = ticks[start : start + max(stop.values()) + 1]
    one = (prices - int(path.entry)) * (TICK * int(path.side)) - cost
    units = {}
    for mode, arm in arms.items():
        gross = int(getattr(path, arm + "_gross"))
        halt = bool(path.entry_gap or getattr(path, arm + "_gap"))
        values = one[: stop[mode] + 1]
        u = _measure(values, gross, exits[mode], halt, touch)
        if u.net != gross - cost or u.net != getattr(path, arm + "_net"):
            raise ArithmeticError("V27 single-unit marks disagree with archived settlement")
        units[mode] = u
        for q in (1, 2, 3):
            yield (
                q,
                mode,
                Outcome(
                    q * u.net, q * u.gross, u.release, u.halt, q * u.mae, q * u.mfe, q * u.dd, touch
                ),
            )

    early, trail = units["flat"], units["trail"]
    release, halt = max(early.release, trail.release), early.halt or trail.halt
    last = max(stop["flat"], stop["trail"])
    for q in (2, 3):
        # Freeze each leg at its own *fill*, never at its instruction.
        values = q * one[: last + 1]
        for mode, count in (("flat", 1), ("trail", q - 1)):
            k = stop[mode]
            values[k:] += count * (one[k] - one[k : last + 1])
        gross = early.gross + (q - 1) * trail.gross
        outcome = _measure(values, gross, release, halt, touch)
        if outcome.net != gross - q * cost:
            raise ArithmeticError("V27 split marks disagree with leg settlements")
        yield q, "split", outcome


def settlement(e, p, root=ROOT):
    """Price decision branches only. No information here is supplied to the entry actor."""
    tapes = verify(e, p, root)
    return {
        (r.date, r.s, r.delay, r.side, q, mode): value
        for r in p.itertuples(index=False)
        for q, mode, value in _branches(r, tapes[r.date])
    }


def audit_legacy(e, outcomes, root=ROOT):
    """Compare all common funded rows to the earlier account engine, including split risk.

    Counts here are ledger rows. One clock can occur in multiple books.
    """
    reports = {}
    for v, name, phase in (
        (24, "hold_ledger", "sweep"),
        (23, "ledger", "response"),
        (23, "mirror_ledger", "response"),
    ):
        path = _source(Path(root), v, name + ".csv.gz")
        ledger = pd.read_csv(path, low_memory=False)
        clocks = e.loc[e.phase == phase, KEY]
        sent = ledger.loc[ledger.status == "sent"].merge(clocks, on=KEY, validate="m:1")
        for row in sent.itertuples(index=False):
            mode = "split" if row.early_qty else row.runner
            key = row.date, row.s, row.scenario, row.side, row.qty, mode
            previous = Outcome(
                row.net_cents,
                row.gross_cents,
                row.release_s,
                bool(row.gap),
                row.mae_cents,
                row.mfe_cents,
                row.drawdown_cents,
                None if pd.isna(row.touch_s) else row.touch_s,
            )
            if previous != outcomes[key]:
                raise ArithmeticError(f"V{v} {name} settlement differs at {key}")
        reports[f"v{v}_{name}"] = dict(rows=len(sent), split=int(sent.early_qty.eq(1).sum()))
    return reports
