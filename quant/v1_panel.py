"""Clock-aligned, causal features and separated hypothetical SPY bracket outcomes."""

from dataclasses import dataclass, fields
from datetime import date
from itertools import chain
from pathlib import Path

import numpy as np

from . import v1_chart
from .sp_gamma import Surface, books
from .sp_setup import C, H, L, read_bars
from .v1_exits import ExitMarks, mark_exits

LAST = "2026-12-16"
GRID = np.arange(35, 376, 2)
SIDES = np.tile([1, -1], 3)
STOPS = np.repeat([1.25, 1.8, np.inf], 2)
TARGETS = np.repeat([1.75, 3, np.inf], 2)
HORIZON = np.repeat([3, 8, 5], 2)
POLICIES = ("Quick", "Runner", "Timed")
INPUTS = ("spy.csv.gz", "spy-options.csv.gz", "spy-2026.csv.gz", "spy-options-2026.csv.gz")


def load(source: Path, end=LAST):
    days, _ = read_bars(source / INPUTS[0], start="2013-01-01", end=end)
    extra = source / INPUTS[2]
    if end >= "2026-04-10" and extra.is_file():
        extension, _ = read_bars(extra, start="2026-04-10", end=end)
        for day, tape in extension.items():
            if len(tape):
                if len(days[day]):
                    raise ValueError("Overlapping SPY price sources")
                days[day] = tape
    paths = [source / INPUTS[1]]
    if end >= "2026" and (source / INPUTS[3]).is_file():
        paths.append(source / INPUTS[3])
    return days, paths


def lagged(days, paths):
    stream = chain.from_iterable(books(p) for p in paths)
    row = next(stream, None)
    older = recent = None
    for day in days:
        while row and row[0] < day:
            prior = row[0]
            row = next(stream, None)
            if row and row[0] <= prior:
                raise ValueError("Overlapping or out-of-order option books")
        yield day, recent, older
        older = recent
        recent = row[1] if row and row[0] == day else None


def unit(bars, history, t):
    """Mean true range over 10 minutes plus shrinkage to prior same-clock norms."""
    j = t[:, None] - np.arange(1, 11)

    def tr(v):
        prev = v[..., j - 1, C]
        return (np.maximum(v[..., j, H], prev) - np.minimum(v[..., j, L], prev)).mean(axis=-1)

    return np.maximum(0.04, 0.7 * tr(bars) + 0.3 * np.median(tr(np.asarray(history[-20:])), axis=0))


def widths(r):
    return (
        np.ceil(r[..., None] * STOPS * 100 - 1e-9),
        np.ceil(r[..., None] * TARGETS * 100 - 1e-9),
    )


def concentrations(table, t, bars, r, chart):
    """Compare the last five bars to walls computed before those bars."""
    p = bars[t - 1, C]
    old = bars[t - 6, C]
    window = t[:, None] - np.arange(1, 6)
    hi = bars[window, H].max(axis=1)
    lo = bars[window, L].min(axis=1)
    k = table["levels"]
    distance = (k[None, :] - p[:, None]) / r[:, None]
    kernel = np.exp(-0.5 * (distance / 2) ** 2)
    gross = table["calls"] + table["puts"]
    total = gross.sum(axis=1)
    n = len(t)
    g = {}
    info = {}
    for side in ("call", "put"):
        bucket = table[side + "s"]
        weight = bucket[:n] / bucket[:n].sum(axis=1, keepdims=True)
        oi = table["oi_" + side]
        raw = oi / oi.sum()
        wall = table[side + "_wall"]
        before = wall[n:]
        near = (weight * kernel).sum(axis=1)
        if side == "call":
            reject = (old < before) & (hi >= before) & (p < before)
            cross = (old < before) & (p >= before)
        else:
            reject = (old > before) & (lo <= before) & (p > before)
            cross = (old > before) & (p <= before)
        info[side] = wall[:n]
        info[side + "_share"] = weight.max(axis=1)
        for name, value in dict(
            dist=(wall[:n] - p) / r,
            shift=(wall[:n] - before) / r,
            top=weight.max(axis=1),
            oi_top=np.full(n, raw.max()),
            oi_near=(kernel * raw).sum(axis=1),
            oi_delta=table["delta_" + side][:n] / total[:n],
            near=near,
            pull=(kernel * weight * distance).sum(axis=1),
            reject=reject.astype(float),
            cross=cross.astype(float),
            retest=reject * chart["relative_volume"],
            near_pressure=near * chart["pressure"],
        ).items():
            g[f"{side}_{name}"] = value
    g["concentration"] = (gross[:n] * kernel).sum(axis=1) / total[:n]
    g["dollar_gamma"] = np.log(total[:n])
    g["repricing"] = np.log(total[:n] / total[n:])
    g["expiry_share"] = table["zero"][:n] / total[:n]
    g["imbalance"] = (table["calls"][:n] - table["puts"][:n]).sum(axis=1) / total[:n]
    for key in ("efficiency", "sweep", "breakout", "retest", "vwap", "relative_volume"):
        g["mass_" + key] = chart[key] * g["concentration"]
    g["expiry_move"] = chart["move3"] * g["expiry_share"]
    return g, info


def design(day, bars, history, t, surface):
    chart = v1_chart.features(bars, history, t)
    p = bars[t - 1, C]
    r = unit(bars, history, t)
    chart["weekday"] = np.full(len(t), date.fromisoformat(day).weekday(), float)
    chart["morning_trend"] = (bars[29, C] / bars[0, 0] - 1) * 10000 * (t / 390)
    chart["vol_trend"] = chart["relative_volume"] * chart["efficiency"]
    chart["pressure_reclaim"] = chart["pressure"] * chart["reclaim"]
    chart["vwap_r"] = chart["vwap"] * p / (10000 * r)
    chart["move_r"] = chart["move3"] * p / (10000 * r)
    chart["round_proximity"] = np.exp(-0.5 * (chart["round_1"] * p / (10000 * r)) ** 2)
    chart["pressure_round"] = chart["round_proximity"] * chart["pressure"]
    gamma, info = {}, {}
    if surface is not None:
        if surface.day != day or surface.asof >= day:
            raise ValueError("Invalid time for options context")
        tab = surface.reprice(np.r_[t, t - 5], np.r_[p, bars[t - 6, C]])
        gamma, info = concentrations(tab, t, bars, r, chart)
    for cols in (chart, gamma, info):
        if any(len(v) != len(t) or not np.isfinite(v).all() for v in cols.values()):
            raise ValueError("Invalid feature")
    return chart, gamma, info, r


@dataclass
class Panel:
    dates: np.ndarray
    t: np.ndarray
    spot: np.ndarray
    risk: np.ndarray
    chart: np.ndarray
    gamma: np.ndarray
    info: np.ndarray
    marks: ExitMarks
    delayed: ExitMarks
    schema: list
    audit: dict

    @property
    def has_book(self):
        return np.isfinite(self.gamma[:, 0])

    @property
    def outcomes(self):
        return (self.marks.exit_px - self.marks.entry_px) * SIDES / self.risk[:, None]


def build(days, paths):
    if list(days) != sorted(days):
        raise ValueError("Days must be chronological")
    history = []
    previous = None
    gap = 0
    audit = {}
    schema = [None, None, None]
    blocks = []
    for day, book, older in lagged(days, paths):
        tape = days[day]
        t = GRID[GRID <= len(tape)]
        if day >= "2014" and len(history) >= 20 and len(t):
            surface = None
            if previous is not None and len(previous) == 390:
                surface = Surface.prepare(day, previous[-1, C], book, older)
            a, b, c, r = design(day, tape, history, t, surface)
            values = []
            for j, group in enumerate((a, b, c)):
                if group:
                    if schema[j] is None:
                        schema[j] = list(group)
                    if list(group) != schema[j]:
                        raise ValueError("Feature order changed")
                    values.append(np.column_stack(list(group.values())))
                else:
                    values.append(None)
            stop, target = widths(r)
            marks = [
                mark_exits(tape, t[:, None], SIDES, stop, target, HORIZON, delay=i) for i in (1, 2)
            ]
            blocks.append((np.full(len(t), day), t, tape[t - 1, C], r, *values, *marks))
            if day >= "2020":
                audit[day] = dict(
                    minutes=len(tape),
                    decisions=len(t),
                    chain=surface.asof if surface else None,
                    match=surface.matched if surface else None,
                )
        elif day >= "2020":
            audit[day] = dict(
                minutes=len(tape),
                decisions=0,
                chain=None,
                reason="short or absent prefix" if not len(t) else "warming history",
            )
        if len(tape) == 390:
            history = (history + [tape])[-20:]
            gap = 0
        else:
            gap += 1
            if gap > 5:
                history = []
        previous = tape
    if not all(schema):
        raise ValueError("Need SPY and historical options inputs")

    def stack(i):
        return np.concatenate(
            [
                b[i] if b[i] is not None else np.full((len(b[0]), len(schema[i - 4])), np.nan)
                for b in blocks
            ]
        )

    def join(i):
        return ExitMarks(
            **{
                f.name: np.concatenate([getattr(b[i], f.name) for b in blocks])
                for f in fields(ExitMarks)
            }
        )

    return Panel(*(stack(i) for i in range(7)), join(7), join(8), schema, audit)
