"""One chronological decision stream, shared capital and matched long/short exits."""

import numpy as np
import pandas as pd

from .m4_account import stats
from .m6_account import SCENARIOS
from .m6c_engine import boundaries
from .m7_learn import COST, NAMES
from .m7_state import PLANS

IDENTITY = "date s plan trigger".split()
STATE = "trigger_mark atr level price lo hi mark d quality".split()
PATH = "entry_s entry exit_s exit reason barrier_s gross".split()


def assemble(events, forecasts):
    a = events[IDENTITY + STATE + ["z_pts"] + PATH + ["slow_" + k for k in PATH]].rename(
        columns={"z_pts": "pts"}
    )
    if not a[IDENTITY].equals(forecasts[IDENTITY]) or a[IDENTITY].duplicated().any():
        raise ValueError("Misaligned forecast")
    frame = pd.concat([a, forecasts.drop(columns=IDENTITY)], axis=1)
    frame["window"] = boundaries(frame.trigger.to_numpy())
    return frame


def account(a, name, scenario, control=None):
    if name not in NAMES or control not in (None, "long", "short", "opposite"):
        raise ValueError("Unknown policy")
    pre, fee = SCENARIOS[scenario]
    score = a[name].abs() - COST
    limit = a[name + "_limit"]
    if not np.isfinite(score + limit).all() or (limit < 0).any() or (a.trigger < a.s).any():
        raise ValueError("Invalid forecast or decision time")
    b = a.loc[score > limit].copy()
    b["score"] = score.loc[b.index]
    b["threshold"] = limit.loc[b.index]
    b["order"] = b.plan.map(PLANS.index)
    b["risk"] = (500 * b.pts).round().astype(int) + fee
    b["side"] = np.sign(b[name]).astype(int)
    if control in ("long", "short"):
        b["side"] = 1 if control == "long" else -1
    if control == "opposite":
        b["side"] = -b.side
    b.sort_values(
        ["date", "trigger", "score", "s", "order"],
        ascending=[True, True, False, True, True],
        inplace=True,
        ignore_index=True,
    )
    cash = 3_000_000
    day = None
    selections = []
    for i, (date, contact, trigger, window, risk, side) in enumerate(
        b[["date", "s", "trigger", "window", "risk", "side"]].itertuples(index=False, name=None)
    ):
        if day != date:
            day = date
            used = set()
            daily = ready = 0
        if (
            window in used
            or contact < ready
            or cash < 2_000_000
            or risk > min(12_000, 30_000 + daily)
        ):
            continue
        outcome = b.at[i, pre + "reason"]
        end = b.at[i, pre + "exit_s"]
        if not trigger < end <= 82800:
            raise ValueError("Unexpected exit clock")
        selections.append(i)
        if outcome in ("cancel", "unresolved"):
            ready = 82800
            continue
        if outcome not in ("time", "upper", "lower", "gap"):
            raise ValueError("Unknown exit")
        used.add(window)
        pnl = side * round(100 * b.at[i, pre + "gross"]) - fee
        cash += pnl
        daily += pnl
        ready = 82800 if outcome == "gap" else end + 300
    rows = b.iloc[selections].reset_index(drop=True)
    out = rows[
        IDENTITY + STATE + ["pts", "window", "score", "threshold", "side", "risk", *NAMES]
    ].copy()
    out["trigger_s"] = out.trigger
    for k in PATH:
        out[k] = rows[pre + k]
    out["stop"] = out.entry - out.side * out.pts
    out["target"] = out.entry + out.side * out.pts
    barrier = out.reason.isin(["upper", "lower"])
    winning = (out.reason == "upper") == (out.side == 1)
    out.loc[barrier, "reason"] = np.where(winning[barrier], "target", "stop")
    out["gross"] *= out.side
    out["cost"] = np.where(out.reason.isin(["unresolved", "cancel"]), 0, fee / 100)
    out["net"] = (out.gross - out.cost).round(2)
    out["balance"] = (30000 + out.net.fillna(0).cumsum()).round(2)
    out["risk"] /= 100
    out["policy"] = control or name
    out["scenario"] = scenario
    if round(out.net.sum() * 100) != cash - 3_000_000 or out.duplicated(["date", "window"]).any():
        raise ValueError("Reconciliation failure")
    return out


def summary(rows, dates):
    report = stats(rows, dates)
    done = rows[~rows.reason.isin(["cancel", "unresolved"])]
    counts = done.groupby("date").size().reindex(dates, fill_value=0)
    if counts.max() > 3:
        raise ValueError("Daily limit")
    report.update(
        counts=np.bincount(counts, minlength=4).tolist(),
        coverage=float((counts > 0).mean()),
        annual={},
        longs=int((done.side > 0).sum()),
        plans=done.plan.value_counts().to_dict(),
        windows=np.bincount(done.window.to_numpy(int), minlength=3).tolist(),
    )
    for y in sorted({d[:4] for d in dates}):
        series = counts[counts.index.str[:4] == y]
        subset = done[done.date.str.startswith(y)]
        report["annual"][y] = dict(
            counts=np.bincount(series, minlength=4).tolist(),
            scheduled=len(series),
            trades=len(subset),
            net=round(float(subset.net.sum()), 2),
            frequency=float(series.mean()),
            coverage=float((series > 0).mean()),
        )
    return report


def qualifies(year):
    return 1 <= year["frequency"] <= 3 and year["coverage"] >= 0.8


def choose(tables):
    def rank(name):
        t = tables[name]
        base = t["normal"]
        years = list(base["annual"].values())
        n = sum(qualifies(y) for y in years)
        return (
            all(v["unresolved"] == 0 for v in t.values()),
            n,
            0 if n == len(years) else min(y["coverage"] for y in years),
            base["ci"][0],
        )

    return max(NAMES, key=rank)
