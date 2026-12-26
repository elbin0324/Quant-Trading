"""Chronological one-MES routing. A wait never reserves capacity."""

import numpy as np
import pandas as pd

from .m4_account import START, daily_pnl, fills, interval, stats

POLICIES = ("follow", "fade", "v10", "confirmed", "geometry", "always", "v11", "late", "v12")
SCENARIOS = {"normal": ("n", 372), "both": ("z", 622)}
ID = ["date", "s", "d", "stage", "trigger"]
RISK_FIELDS = ["low", "high", "intra_drawdown"]
LEDGER = [
    "policy",
    "scenario",
    *ID,
    "side",
    "entry_s",
    "entry",
    "exit_s",
    "exit",
    "reason",
    "gross",
    "cost",
    "net",
    "risk",
    "pts",
    *RISK_FIELDS,
]


def intent(panel, policy):
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    if policy == "v12":
        return panel.v12_side.to_numpy()
    field = {
        "follow": "d",
        "fade": "d",
        "v10": "rule",
        "confirmed": "rule",
        "geometry": "geom_trade",
        "always": "best_side",
        "v11": "trade_side",
        "late": "trade_side",
    }[policy]
    stage = int(policy in ("confirmed", "late"))
    sign = -1 if policy == "fade" else 1
    return np.where(panel.stage.to_numpy() == stage, sign * panel[field].to_numpy(), 0)


def route(panel, policy, scenario):
    """Select orders in (date, decision, touch, approach) order. Money in cents."""
    prefix, fee = SCENARIOS[scenario]
    side = intent(panel, policy)
    if not np.isin(side, [-1, 0, 1]).all():
        raise ValueError("Invalid side")
    take = np.flatnonzero(side)
    book = panel[ID + ["pts"]].iloc[take].assign(side=side[take], pos=take)
    if book.duplicated(["date", "s", "d"]).any():
        raise ValueError("Multiple orders for a parent")
    book = book.sort_values(["date", "trigger", "s", "d"])
    if not len(book):
        return pd.DataFrame(columns=LEDGER)
    if (
        (book.trigger < book.s).any()
        or not book.pts.between(3, 20).all()
        or (book.pts % 0.25).any()
    ):
        raise ValueError("Invalid proposal")
    # Only look up the selected side's outcomes after commitment.
    paths = {
        k: tuple(panel[f"{prefix}_{name}_{col}"].to_numpy() for col in ("exit_s", "reason", "net"))
        for k, name in [(1, "long"), (-1, "short")]
    }
    chosen = []
    balance = int(START * 100)
    current = None
    for day, trigger, pts, sign, pos in book[["date", "trigger", "pts", "side", "pos"]].itertuples(
        index=False, name=None
    ):
        if current != day:
            current, locked, daily, released = day, False, 0, 0
        risk = int(500 * pts) + fee
        if locked or trigger < released or risk > min(12000, 30000 + daily, balance - 2_000_000):
            continue
        chosen.append(pos)
        exits, reasons, nets = paths[sign]
        released = int(exits[pos])
        reason = reasons[pos]
        if released <= trigger or reason not in {"cancel", "unresolved", "gap", "time", "stop"}:
            raise ValueError("Invalid order outcome")
        locked = reason in ("gap", "unresolved")
        if reason not in ("cancel", "unresolved"):
            value = round(nets[pos] * 100)
            daily += value
            balance += value

    out = panel.iloc[chosen].reset_index(drop=True)
    sign = side[chosen]
    rows = out[ID + ["pts"]].assign(policy=policy, scenario=scenario, side=sign)
    for col in ("entry_s", "entry"):
        rows[col] = out[f"{prefix}_{col}"]
    for col in ["exit_s", "exit", "reason", "gross", "net", *RISK_FIELDS]:
        rows[col] = np.where(sign == 1, out[f"{prefix}_long_{col}"], out[f"{prefix}_short_{col}"])
    rows["cost"] = np.where(rows.reason.isin(["cancel", "unresolved"]), 0.0, fee / 100)
    rows["risk"] = (rows.pts * 5 + fee / 100).round(2)
    if not np.allclose(rows.net, rows.gross - rows.cost, rtol=0, atol=1e-6, equal_nan=True):
        raise ValueError("Net disagrees with the cost assumption")
    if round(100 * rows.net.sum()) + int(START * 100) != balance:
        raise ArithmeticError("Account mismatch")
    return rows[LEDGER]


def marked(rows):
    """Use intratrade extrema, preserving their order via intratrade drawdown."""
    r = fills(rows)
    if not len(r):
        return 0.0
    if not np.isfinite(r[RISK_FIELDS].to_numpy(float)).all():
        raise ValueError("Missing path bound")
    start = np.r_[0.0, r.net.to_numpy(float).cumsum()[:-1]] - r.cost.to_numpy(float)
    peak_before = np.maximum.accumulate(np.r_[0.0, start + r.high.to_numpy(float)])[:-1]
    return round(
        float(max(r.intra_drawdown.max(), (peak_before - start - r.low.to_numpy(float)).max())), 2
    )


def account_stats(rows, days):
    result = stats(rows, days)
    result["marked_drawdown"] = marked(rows)
    daily = daily_pnl(rows, days)
    result["ex_two"] = round(float(daily.sum() - np.sort(daily)[-2:].sum()), 2)
    r = fills(rows)
    result["canceled"] = int((rows.reason == "cancel").sum())
    result["max_per_day"] = int(r.date.value_counts().max()) if len(r) else 0
    result["annual"] = {}
    for year in sorted({d[:4] for d in days}):
        subdays = [d for d in days if d.startswith(year)]
        sample = rows.loc[rows.date.isin(subdays)]
        partial = stats(sample, subdays)
        partial.pop("ending")
        partial["marked_drawdown"] = marked(sample)
        result["annual"][year] = partial
    return result


def gates(a, rows, immediate, days):
    delta = daily_pnl(rows, days) - daily_pnl(immediate, days)
    improvement = interval(delta, days)
    checks = dict(
        net=a["net"] > 0,
        ex_two=a["ex_two"] > 0,
        years=sum(x["net"] > 0 for x in a["annual"].values()) >= 4,
        complete=a["unresolved"] == 0,
        ci=a["ci"][0] > 0,
        vs_v11_ci=improvement[0] > 0,
    )
    return {**checks, "pass": all(checks.values()), "improvement": improvement}


def accounts(panel, days, policies=POLICIES):
    if not set(panel.date).issubset(days):
        raise ValueError("Scores outside evaluation calendar")
    books = {p: {s: route(panel, p, s) for s in SCENARIOS} for p in policies}
    results = {
        p: {s: account_stats(book, days) for s, book in pair.items()} for p, pair in books.items()
    }
    tests = {s: gates(results["v12"][s], books["v12"][s], books["v11"][s], days) for s in SCENARIOS}
    rows = pd.concat(
        [x for book in books.values() for x in book.values() if len(x)], ignore_index=True
    )
    return rows, {
        "days": list(days),
        "accounts": results,
        "gates": tests,
        "pass": all(v["pass"] for v in tests.values()),
    }
