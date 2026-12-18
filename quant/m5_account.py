"""Choose one side and horizon using only the current forecasts, then account for its path."""

import numpy as np
import pandas as pd

from .m4_account import START, Budget
from .m5_panel import KEYS, META, OUT, SUFFIX
from .m5_train import LEARNERS

NAMES = ("stack", *LEARNERS, "uncalibrated", "active", "follow", "fade", "revision")
CANDIDATES = (*NAMES[:5], "revision")
COST = 3.72
STRESS = {
    "normal": (False, COST),
    "fees": (False, 6.22),
    "delay": (True, COST),
    "both": (True, 6.22),
}
FIELDS = ("entry_s", "entry", "exit_s", "exit", "stop", "stop_trigger_s", "reason", "gross")


def predictions(through):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        return (
            db.read_parquet(str(OUT / f"predictions-{through}.parquet"))
            .order("date,s,minutes")
            .df()
        )


def decision(frame, name):
    """Return side, priority and the two gross estimates. Nonpositive priorities abstain."""
    c = frame.common.to_numpy(float)
    minimum = COST
    if name in ("follow", "fade"):
        direction = frame.side.to_numpy(int) * (1 if name == "follow" else -1)
        priority = (frame.minutes.to_numpy() == 10).astype(float)
        return direction, priority, np.full(len(c), np.nan), np.full(len(c), np.nan)
    if name in LEARNERS:
        d = frame["scaled_" + name].to_numpy(float)
        if name != "structure":
            c = np.zeros(len(frame))
    elif name == "revision":
        d = frame.rev_stack.to_numpy(float)
        c = frame.rev_common.to_numpy(float)
    elif name == "stack":
        d = frame["stack"].to_numpy(float)
    elif name in ("active", "uncalibrated"):
        d = frame.average.to_numpy(float)
        if name == "active":
            c = np.zeros(len(frame))
            minimum = frame.cutoff.to_numpy(float)
        else:
            minimum = 6.22
    else:
        raise ValueError("Unknown rule")
    if not (
        np.isfinite(d).all()
        and np.isfinite(c).all()
        and (c <= 0).all()
        and np.isfinite(minimum).all()
    ):
        raise ValueError("Invalid forecast")
    return np.sign(d).astype(int), abs(d) + c - minimum, d, c


def checks(frame):
    if (
        frame.duplicated(KEYS).any()
        or not pd.MultiIndex.from_frame(frame[KEYS]).is_monotonic_increasing
    ):
        raise ValueError("Expected unique chronological decisions")
    if (
        not frame.side.isin((-1, 1)).all()
        or not frame.minutes.isin((10, 30)).all()
        or not ((frame.pts > 0) & (frame.pts <= 20) & (frame.pts % 0.25 == 0)).all()
    ):
        raise ValueError("Unexpected market side or risk")


def simulate(frame, signal, scenario="normal"):
    """Pass checks(frame) once before sharing a chronologically sorted table across policies."""
    slow, cost = STRESS[scenario]
    pre = "slow_" if slow else ""
    signs, priority, d, c = signal
    if not (np.isfinite(priority).all() and np.isin(signs[priority > 0], (-1, 1)).all()):
        raise ValueError("Invalid trade direction")
    ss = frame.s.to_numpy(int)
    dates = frame.date.to_numpy()
    risk = np.round(frame.pts.to_numpy(float) * 5 + cost, 2)
    ix = np.flatnonzero(priority > 0)
    cuts = np.flatnonzero((ss[ix[1:]] != ss[ix[:-1]]) | (dates[ix[1:]] != dates[ix[:-1]])) + 1
    budget = Budget()
    selected = []
    facts = {
        side: {k: frame[pre + name + "_" + k].to_numpy() for k in FIELDS}
        for side, name in SUFFIX.items()
    }
    for batch in np.split(ix, cuts) if len(ix) else ():
        k = batch[0]
        if not budget.allows(dates[k], ss[k]):
            continue
        allowed = batch[risk[batch] <= budget.risk_limit()]
        if not len(allowed):
            continue
        # Candidates sorted shortest first, so a tie goes to the shorter hold.
        j = allowed[np.argmax(priority[allowed])]
        action = facts[signs[j]]
        reason = action["reason"][j]
        gross = action["gross"][j]
        exit_s = action["exit_s"][j]
        if (
            reason not in ("cancel", "stop", "time", "gap", "unresolved")
            or not ss[j] < exit_s <= 82800
            or (reason == "cancel" and gross != 0)
            or (reason == "unresolved") != bool(pd.isna(gross))
        ):
            raise ValueError("Invalid execution")
        net = 0 if reason in ("cancel", "unresolved") else round(gross - cost, 2)
        budget.record(reason, exit_s, net)
        selected.append(j)
    keep = np.asarray(selected, dtype=int)
    rows = (
        frame.iloc[keep][[*META, "quality", *LEARNERS]].rename(columns={"side": "detector"}).copy()
    )
    rows["side"] = signs[keep]
    rows["risk"] = risk[keep]
    rows["D"] = d[keep]
    rows["C"] = c[keep]
    for k in FIELDS:
        rows[k] = np.where(signs[keep] > 0, facts[1][k][keep], facts[-1][k][keep])
    rows["cost"] = np.where(rows.reason.isin(["cancel", "unresolved"]), 0.0, cost)
    rows["net"] = (rows.gross - rows.cost).round(2)
    rows["balance"] = (START + rows.net.fillna(0).cumsum()).round(2)
    if abs(START + rows.net.sum() - budget.balance) > 0.001:
        raise ArithmeticError("Account mismatch")
    return rows
