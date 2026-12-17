"""Causal one-contract USD research account and whole-month uncertainty."""

from dataclasses import dataclass
from math import isfinite

import numpy as np
import pandas as pd

START = 30_000.0
NAMES = ("blend", "learned", "analogs", "agree", "opening", "raw", "chart", "clock")


@dataclass
class Budget:
    balance: float = START
    day: str = ""
    daily: float = 0
    attempts: int = 0
    fills: int = 0
    released: int = 0
    locked: bool = False

    def allows(self, day, s):
        if day != self.day:
            if day < self.day:
                raise ValueError("Nonmonotone session")
            self.day = day
            self.daily = self.attempts = self.fills = self.released = 0
            self.locked = False
        return (
            not self.locked
            and self.attempts < 5
            and self.fills < 3
            and self.balance >= 20_000
            and self.daily > -300
            and s >= self.released
        )

    def risk_limit(self):
        return min(120, round(300 + self.daily, 2))

    def record(self, reason, end, net):
        self.attempts += 1
        self.released = end + 1
        if reason in ("unresolved", "gap"):
            self.locked = True
        if reason not in ("unresolved", "cancel"):
            self.fills += 1
            self.released = end + 300
            self.daily = round(self.daily + net, 2)
            self.balance = round(self.balance + net, 2)


def simulate(panel, score, *, slow=False, extra=False):
    """Use outcomes only after the chosen action. Release time blocks intervening offers."""
    if not panel.index.equals(pd.RangeIndex(len(panel))):
        raise ValueError("Reset index before simulation")
    values = np.asarray(score, float)
    if values.shape != (len(panel),) or not np.isfinite(values).all():
        raise ValueError("One finite ex ante score per row required")
    risk = panel.risk.to_numpy(float)
    ss = panel.s.to_numpy(int)
    dates = panel.date.to_numpy()
    names = panel.plan.to_numpy()
    if (
        not panel.date.is_monotonic_increasing
        or np.any((dates[1:] == dates[:-1]) & (np.diff(ss) < 0))
        or (ss != panel.s).any()
    ):
        raise ValueError("Input must be chronological in whole seconds")
    indexes = np.flatnonzero(values > 0)
    split = (
        np.flatnonzero((np.diff(ss[indexes]) != 0) | (dates[indexes[1:]] != dates[indexes[:-1]]))
        + 1
    )
    prefix = "slow_" if slow else ""
    reasons = panel[prefix + "reason"].to_numpy()
    end = panel[prefix + "exit_s"].to_numpy()
    gross = panel[prefix + "gross"].to_numpy()
    costs = 6.22 if extra else 3.72
    remaining = Budget()
    chosen = []
    for batch in np.split(indexes, split) if len(indexes) else ():
        first = batch[0]
        day, s = dates[first], ss[first]
        if not remaining.allows(day, s):
            continue
        limit = remaining.risk_limit()
        candidates = [i for i in batch if 0 < risk[i] <= limit]
        if not candidates:
            continue
        i = min(candidates, key=lambda j: (-values[j], names[j]))
        reason = reasons[i]
        if not (isfinite(end[i]) and (isfinite(gross[i]) or reason == "unresolved")):
            raise ValueError("Missing attempt data")
        if (
            end[i] <= s
            or reason not in {"stop", "target", "time", "gap", "unresolved", "cancel"}
            or (reason == "cancel" and gross[i] != 0)
            or (reason == "unresolved" and isfinite(gross[i]))
        ):
            raise ValueError("Invalid outcome")
        net = round(gross[i] - costs, 2) if reason not in ("cancel", "unresolved") else 0
        remaining.record(reason, end[i], net)
        chosen.append(i)
    columns = [
        "date",
        "s",
        "family",
        "level",
        "price",
        "side",
        "mark",
        "lo",
        "hi",
        "plan",
        "target",
        "stop",
        "horizon",
        "risk",
        "x_atr",
        "x_strength",
    ]
    rows = panel.loc[chosen, columns].copy()
    for key in ("entry_s", "entry", "exit_s", "exit", "reason", "gross"):
        rows[key] = panel.loc[chosen, prefix + key]
    rows["score"] = values[chosen]
    rows["cost"] = np.where(rows.reason.isin(["cancel", "unresolved"]), 0.0, costs)
    rows["net"] = (rows.gross - rows.cost).round(2)
    rows["balance"] = (START + rows.net.fillna(0).cumsum()).round(2)
    if not np.isclose(remaining.balance, START + rows.net.sum(), rtol=0, atol=0.005):
        raise ArithmeticError("Mismatched cash")
    return rows


def fills(rows):
    return rows.loc[~rows.reason.isin(["cancel", "unresolved"])]


def daily_pnl(rows, days):
    return fills(rows).groupby("date").net.sum().reindex(days, fill_value=0.0).to_numpy(float)


def interval(net, days):
    # Resample full calendar months with their actual counts of scheduled days.
    _, index = np.unique([d[:7] for d in days], return_inverse=True)
    totals = np.bincount(index, weights=net)
    sizes = np.bincount(index)
    draws = np.random.default_rng(4017).integers(len(totals), size=(5000, len(totals)))
    return np.quantile(
        totals[draws].sum(axis=1) / sizes[draws].sum(axis=1), [0.025, 0.975]
    ).tolist()


def stats(rows, days):
    if not len(days) or len(set(days)) != len(days) or not set(rows.date).issubset(set(days)):
        raise ValueError("Calendar must include each session exactly once")
    r = fills(rows)
    n = len(r)
    net = float(r.net.sum())
    path = np.r_[0, r.net.cumsum().to_numpy(float)]
    daily = daily_pnl(r, days)
    return dict(
        n=n,
        attempts=len(rows),
        unresolved=int((rows.reason == "unresolved").sum()),
        gaps=int((rows.reason == "gap").sum()),
        sessions=len(days),
        active=int(r.date.nunique()),
        gross=round(float(r.gross.sum()), 2),
        cost=round(float(r.cost.sum()), 2),
        net=round(net, 2),
        ending=round(START + net, 2),
        drawdown=round(float(np.max(np.maximum.accumulate(path) - path)), 2),
        per_day=net / len(days),
        ci=interval(daily, days),
        hit=float((r.net > 0).mean()) if n else None,
        hold=float((r.exit_s - r.entry_s).median()) if n else None,
        worst_day=float(min(daily)),
        frequency=n / len(days),
        per_fill=net / n if n else None,
        net_without_best_day=round(net - max(daily), 2),
    )
