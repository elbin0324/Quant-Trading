"""Causal participation calibration and independent continuous MES accounts."""

from collections import Counter, deque

import numpy as np
import pandas as pd

from .m4_account import START, fills, stats
from .m12_account import ID, LEDGER, RISK_FIELDS, SCENARIOS, account_stats, marked

POLICIES = ("model", "economic", "rule", "inverse", "shadow")
ORDER = ["date", "trigger", "edge_r", "s", "d", "stage"]
HISTORY = 63
GRID = 200


def ordered(rows):
    if rows.duplicated(ID).any():
        raise ValueError("Duplicate proposal")
    return rows.sort_values(
        ORDER, ascending=[True, True, False, True, True, True], ignore_index=True
    )


def threshold(sorted_values, k):
    """Empirical tail boundary, retaining all ties. No current-day inputs."""
    if not 1 <= k <= GRID or len(sorted_values) == 0:
        raise ValueError("Expected a populated history and a valid tail fraction")
    return sorted_values[(GRID - k) * len(sorted_values) // GRID]


def calibrate(cal, days):
    """Prior quarter only. Replay occupancy and outcomes' status, never dollars."""
    if not days or list(days) != sorted(set(days)) or not set(cal.date).issubset(days):
        raise ValueError("Invalid calibration dates")
    q = ordered(cal)
    values = np.sort(q.edge_r.to_numpy(float))
    if not np.isfinite(values).all() or not len(values) or values.min() < 0:
        raise ValueError("Invalid opportunity ranking history")
    direction = q.best_side.to_numpy()
    if not np.isin(direction, [-1, 1]).all():
        raise ValueError("Invalid side")
    starts = q.trigger.to_numpy()

    def selected(field):
        return np.where(direction == 1, q["n_long_" + field], q["n_short_" + field])

    releases, reasons = selected("exit_s"), selected("reason")
    if (starts >= releases).any():
        raise ValueError("Invalid release")
    observations = list(zip(q.date, starts, q.edge_r, releases, reasons, strict=True))
    n = len(days)
    best = None
    for k in range(1, GRID + 1):
        cutoff = threshold(values, k)
        previous = None
        trades = Counter()
        for day, t, edge, end, reason in observations:
            if edge < cutoff:
                continue
            if day != previous:
                previous, free = day, 0
            if t < free:
                continue
            free = 82800 if reason in ("gap", "unresolved") else end
            if reason not in ("cancel", "unresolved"):
                trades[day] += 1
        total = sum(trades.values())
        outside = n - sum(1 <= i <= 3 for i in trades.values())
        objective = (5 * total - 9 * n) ** 2 + 25 * n * outside
        if best is None or objective < best["objective"]:
            best = dict(
                k=k,
                n=len(values),
                sessions=n,
                total=total,
                outside=outside,
                objective=objective,
                cutoff=float(cutoff),
            )
    if best["cutoff"] <= 0:
        raise ValueError("No directional signal at fitted cutoff")
    return best


def thresholds(history, days, k):
    """Update the score distribution once per session. Empty dates also age out."""
    if list(days) != sorted(set(days)) or not set(history.date).issubset(days):
        raise ValueError("Invalid score calendar")
    if not np.isfinite(history.edge_r).all() or (history.edge_r < 0).any():
        raise ValueError("Invalid ranking value")
    prior = deque(maxlen=HISTORY)
    blocks = {d: rows.edge_r.tolist() for d, rows in history.groupby("date")}
    out = {}
    for day in days:
        vals = sorted(v for group in prior for v in group)
        if vals:
            out[day] = threshold(vals, k)
        prior.append(blocks.get(day, ()))
    return out


def gate(panel, limits):
    f = panel.copy()
    f["cutoff"] = f.date.map(limits)
    if not (f.cutoff > 0).all():
        raise ValueError("No strictly positive historical cutoff")
    f["v13_side"] = np.where(f.edge_r >= f.cutoff, f.best_side, 0).astype(np.int8)
    return ordered(f)


def proposals(frame, policy):
    if policy in ("model", "shadow"):
        return frame.v13_side.to_numpy()
    if policy == "economic":
        return np.where(frame.score > 0, frame.best_side, 0)
    if policy in ("rule", "inverse"):
        return np.where(frame.v13_side != 0, frame.rule * (1 if policy == "rule" else -1), 0)
    raise ValueError("Unknown policy")


def route(panel, policy, scenario, *, log=None, causal_status=False, extra_exits=()):
    """Use one position, financial risk limits and no trade count in the decision."""
    prefix, fee = SCENARIOS[scenario]
    signs = proposals(panel, policy)
    if not np.isin(signs, [-1, 0, 1]).all():
        raise ValueError("Invalid side")
    fields = [*ID, "pts", "edge_r"]
    orders = ordered(panel[fields].assign(side=signs, idx=np.arange(len(signs))).loc[signs != 0])
    if orders.empty:
        return pd.DataFrame(columns=LEDGER)
    if (
        not orders.pts.between(8, 20).all()
        or (orders.pts % 0.25).any()
        or (orders.s > orders.trigger).any()
    ):
        raise ValueError("Invalid execution input")
    choices = {
        v: tuple(
            panel[f"{prefix}_{side}_{name}"].to_numpy() for name in ("reason", "exit_s", "net")
        )
        for v, side in ((1, "long"), (-1, "short"))
    }
    balance = int(START * 100)
    day = None
    chosen = []
    for row in orders.itertuples(index=False):
        if day != row.date:
            day, released, locked, today = row.date, 0, False, 0
        planned = round(row.pts * 500) + fee
        block = None
        # Frozen V13 reports categorize the entire period around a gap as
        # halted. New studies only report a halt once the gap exit occurs.
        if locked and (not causal_status or row.trigger >= released):
            block = "halt"
        elif row.trigger < released:
            block = "occupied"
        elif policy != "shadow":
            if planned > balance - 2_000_000:
                block = "floor"
            elif planned > min(12_000, 30_000 + today):
                block = "loss_budget"
        if log is not None:
            log.append(dict(date=day, trigger=row.trigger, status=block or "sent"))
        if block:
            continue
        chosen.append(row.idx)
        reasons, ends, nets = choices[row.side]
        released = int(ends[row.idx])
        reason = reasons[row.idx]
        if released <= row.trigger or reason not in (
            "time",
            "stop",
            "gap",
            "cancel",
            "unresolved",
            *extra_exits,
        ):
            raise ValueError("Invalid settlement")
        locked = reason in ("gap", "unresolved")
        if reason not in ("cancel", "unresolved"):
            net = round(nets[row.idx] * 100)
            today += net
            balance += net
    if not chosen:
        return pd.DataFrame(columns=LEDGER)
    q = panel.iloc[chosen].reset_index(drop=True)
    side = signs[chosen]
    r = q[ID + ["pts"]].assign(side=side, policy=policy, scenario=scenario)
    for key in ("entry", "entry_s"):
        r[key] = q[f"{prefix}_{key}"]
    for key in ("reason", "gross", "net", "exit", "exit_s", *RISK_FIELDS):
        r[key] = np.where(side == 1, q[f"{prefix}_long_{key}"], q[f"{prefix}_short_{key}"])
    r["risk"] = (5 * r.pts + fee / 100).round(2)
    r["cost"] = np.where(r.reason.isin(["cancel", "unresolved"]), 0.0, fee / 100)
    if (
        not np.allclose(r.gross - r.cost, r.net, atol=1e-7, rtol=0, equal_nan=True)
        or round(100 * r.net.sum()) + int(START * 100) != balance
    ):
        raise ArithmeticError("Bad cash reconciliation")
    return r[LEDGER]


def activity(rows, days):
    counts = fills(rows).groupby("date").size().reindex(days, fill_value=0).to_numpy(int)
    good = (counts >= 1) & (counts <= 3)
    hist = np.bincount(counts.clip(max=4), minlength=5)
    width = min(60, len(counts))
    rolling = np.convolve(good.astype(int), np.ones(width, dtype=int), mode="valid")
    return {
        "hist": hist.tolist(),
        "in_band": int(good.sum()),
        "share": float(good.mean()),
        "median": float(np.median(counts)),
        "maximum": int(counts.max()),
        "rolling_min": int(rolling.min()),
        "rolling_max": int(rolling.max()),
        "pass": bool(1 <= counts.mean() <= 3 and good.mean() > 0.5),
    }


def summarize(rows, days):
    result = account_stats(rows, days)
    result["activity"] = activity(rows, days)
    for year, item in result["annual"].items():
        block = [d for d in days if d.startswith(year)]
        item["activity"] = activity(rows[rows.date.isin(block)], block)
    recent = [d for d in days if d >= "2025"]
    if recent:
        part = rows[rows.date.isin(recent)]
        latest = stats(part, recent)
        latest.pop("ending")
        result["recent"] = {
            **latest,
            "marked_drawdown": marked(part),
            "activity": activity(part, recent),
        }
    return result


def verdict(result):
    primary = result["normal"]
    pace = primary["activity"]["pass"] and primary["recent"]["activity"]["pass"]
    financial = {}
    for key, a in result.items():
        checks = dict(
            net=a["net"] > 0,
            concentration=a["ex_two"] > 0,
            years=sum(r["net"] > 0 for r in a["annual"].values()) >= 4,
            complete=a["unresolved"] == 0,
            uncertainty=a["ci"][0] > 0,
        )
        financial[key] = {**checks, "pass": all(checks.values())}
    return {
        "activity": pace,
        "economics": financial,
        "pass": pace and all(v["pass"] for v in financial.values()),
    }
