"""One real-time decision stream. Exit choice and budget reservations precede fill lookup."""

import numpy as np
import pandas as pd

from .m4_account import daily_pnl, fills, interval
from .m6_account import SCENARIOS
from .m6c_engine import boundaries, thresholds
from .m9_exit import EXITS

PRIMARY = "joint"
SCREENS = ("joint", "base", "simple", "rule")
POLICIES = (*SCREENS, "first", "switch", *("fix_" + k for k in EXITS))
ID = "date s plan trigger".split()
BASIS = ID + ["family", "side"]
INFO = (
    BASIS
    + "d atr z_pts struct_pts struct_capped anchor trigger_mark lo hi price mark quality level parent_plan parent_trigger parent_submitted sweep".split()
)
TERMS = "stop_pts target_pts max_minutes".split()
PATH = (
    "entry_s entry exit_s exit stop target barrier_s reason gross low high intra_drawdown".split()
)
LEDGER = [
    "policy",
    "scenario",
    *BASIS,
    "window",
    "method",
    "score",
    "threshold",
    "risk",
    *TERMS,
    *PATH,
    "cost",
    "net",
    "balance",
]
COST = 3.72


def forecast(a, outputs):
    """Derive the joint decision from conservative gains. Use a separate rule control."""
    if not a.index.equals(outputs.index) or not np.isfinite(outputs.to_numpy(float)).all():
        raise ValueError("Nonfinite forecasts or misalignment")
    direction = np.where(a.family.isin(["fail_break", "rejection"]), -a.d, a.d)
    if not (a.side == direction).all() or not a.side.isin([-1, 1]).all():
        raise ValueError("Nonconventional trade side")
    q = pd.concat([a[INFO], outputs], axis=1)
    q["window"] = boundaries(a.trigger.to_numpy())
    values = q[["score_" + k for k in EXITS]].to_numpy()
    q["choice"] = np.asarray(EXITS)[values.argmax(axis=1)]
    q["joint"] = values.max(axis=1)
    q["rule"] = np.where(q.family.isin(["fail_break", "rejection"]), q.ev_quick, q.ev_runner)
    return q


def screen(q, key):
    return q[key] if key in ("joint", "rule") else q["score_" + key]


def limits(q, year):
    if (
        not q.date.is_monotonic_increasing
        or q.date.max() >= str(year + 1)
        or q.date.min() < f"{year - 1}-10-01"
    ):
        raise ValueError("Not an annual forecast block")
    live = q.date >= str(year)
    result = q.loc[live].copy()
    for key in SCREENS:
        result[key + "_limit"] = thresholds(q, screen(q, key) - COST)[live]
    if not np.isfinite(result[[k + "_limit" for k in SCREENS]].to_numpy()).all():
        raise ValueError("Threshold history missing")
    return result.reset_index(drop=True)


def instructions(q, policy, scenario):
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    fee = SCENARIOS[scenario][1]
    key = "joint" if policy.startswith("fix_") else "base" if policy == "switch" else policy
    b = q[BASIS + ["window"]].copy()
    if policy == "first":
        b["score"] = b["threshold"] = 0.0
    else:
        b["score"] = screen(q, key) - COST
        b["threshold"] = q[key + "_limit"]
        if not np.isfinite(b.score + b.threshold).all() or (b.threshold < 0).any():
            raise ValueError("Invalid threshold")
    if policy in ("joint", "switch"):
        b["method"] = q.choice
    elif policy == "rule":
        b["method"] = np.where(q.family.isin(["fail_break", "rejection"]), "quick", "runner")
    else:
        b["method"] = policy[4:] if policy.startswith("fix_") else "base"
    width = np.where(b.method.isin(["base", "uncap"]), q.z_pts, q.struct_pts)
    if (
        not b.method.isin(EXITS).all()
        or not np.isfinite(width).all()
        or (width % 0.25).any()
        or min(width) < 4
        or max(width) > 20
    ):
        raise ValueError("Bad plan or stop width")
    b["stop_pts"] = width
    b["risk"] = (np.rint(500 * width) + fee) / 100
    if policy != "first":
        b = b[b.score > b.threshold]
    return b.sort_values(
        ["date", "trigger", "score", "s", "plan"], ascending=[True, True, False, True, True]
    )


def settle(order, paths, scenario):
    """Attach realized outcomes only to orders requested by the account."""
    fee = SCENARIOS[scenario][1] / 100
    parts = []
    for key in EXITS:
        part = order[order.method == key]
        if part.empty:
            continue
        r = paths[key].loc[part.index]
        if not np.array_equal(r.stop_pts, part.stop_pts):
            raise ValueError("Executed risk differs from instruction")
        parts.append(pd.concat([part, r[TERMS[1:] + PATH]], axis=1))
    if parts:
        b = pd.concat(parts).loc[order.index].copy()
    else:
        b = order.reindex(columns=[*order.columns, *TERMS[1:], *PATH]).copy()
    b["cost"] = np.where(b.reason.isin(["cancel", "unresolved"]), 0.0, fee)
    b["net"] = (b.gross - b.cost).round(2)
    b["balance"] = (30000 + b.net.fillna(0).cumsum()).round(2)
    return b


def route(q, paths, policy, scenario):
    """Consume the chosen path only after dispatch. Later opportunities see its release time."""
    if not q.index.is_unique or not all(q.index.equals(x.index) for x in paths.values()):
        raise ValueError("Misaligned execution tables")
    b = instructions(q, policy, scenario)
    cash = 3_000_000
    day = None
    accepted = []
    for row in b.itertuples():
        if day != row.date:
            day = row.date
            used = set()
            ready = daily = 0
        if (
            row.window in used
            or row.s < ready
            or cash < 2_000_000
            or round(row.risk * 100) > min(12_000, 30_000 + daily)
        ):
            continue
        i = row.Index
        accepted.append(i)
        path = paths[row.method]
        reason = path.at[i, "reason"]
        when = path.at[i, "exit_s"]
        if not row.s <= row.trigger < when <= 82800:
            raise ValueError("Invalid order time")
        if reason in ("cancel", "unresolved"):
            ready = 82800
            continue
        if reason not in ("gap", "time", "stop", "target", "trail", "stall"):
            raise ValueError("Unknown exit")
        used.add(row.window)
        net = round(path.at[i, "gross"] * 100) - SCENARIOS[scenario][1]
        cash += net
        daily += net
        ready = 82800 if reason == "gap" else when + 300
    out = settle(b.loc[accepted], paths, scenario)
    out["policy"] = policy
    out["scenario"] = scenario
    if round(out.net.sum() * 100) + 3_000_000 != cash or out.duplicated(["date", "window"]).any():
        raise ValueError("Ledger does not reconcile")
    return out[LEDGER]


def paired(a, b, dates):
    delta = daily_pnl(a, dates) - daily_pnl(b, dates)
    return dict(change=round(float(delta.sum()), 2), ci=interval(delta, dates))


def decomposition(q, paths, primary, other, policy, scenario, dates):
    """Force the other exit on exactly the reference entries, including overlapping paths."""
    orig = fills(primary)
    all_orders = instructions(q, policy, scenario)
    fixed = settle(all_orders.loc[orig.index], paths, scenario)
    if not fixed[["entry_s", "entry", "side"]].equals(orig[["entry_s", "entry", "side"]]):
        raise ValueError("Same-entry comparison changed a fill")
    change = paired(other, primary, dates)
    info = dict(
        **change,
        compared=len(fixed),
        unresolved=int(fixed.net.isna().sum()),
        fixed_net=None,
        fixed_change=None,
        availability_change=None,
    )
    if info["unresolved"] or any(x.reason.eq("unresolved").any() for x in [primary, other]):
        return info
    diff = fixed.net - orig.net
    effect = round(float(diff.sum()), 2)
    by_family = {}
    for family, rows in orig.groupby("family"):
        alt = fixed.loc[rows.index]
        by_family[family] = dict(
            n=len(rows),
            old_net=round(float(rows.net.sum()), 2),
            new_net=round(float(alt.net.sum()), 2),
            change=round(float(diff.loc[rows.index].sum()), 2),
        )
    return dict(
        info,
        fixed_net=round(float(fixed.net.sum()), 2),
        fixed_change=effect,
        availability_change=round(change["change"] - effect, 2),
        fixed_ci=paired(fixed, orig, dates)["ci"],
        rescued=int(((orig.net < 0) & (fixed.net > 0)).sum()),
        forfeited=int(((orig.net > 0) & (fixed.net < 0)).sum()),
        improved=round(float(diff.clip(lower=0).sum()), 2),
        worsened=round(float(diff.clip(upper=0).sum()), 2),
        families=by_family,
    )
