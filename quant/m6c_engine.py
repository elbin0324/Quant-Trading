"""One simulated MES, three opportunities per session, no required entries."""

import numpy as np
import pandas as pd

from .m6_account import SCENARIOS
from .m6_exit import PLANS
from .m6_panel import META, PATH

WINDOWS = (55800, 66600)
HISTORY, MINIMUM = 63, 20
PERCENTILE = 0.25


def boundaries(trigger):
    return np.searchsorted(WINDOWS, trigger, side="right")


def thresholds(offers, scores):
    """Compute each day's thresholds from earlier peaks only, independently per window."""
    scores = np.asarray(scores, float)
    if scores.shape != (len(offers),) or not np.isfinite(scores).all():
        raise ValueError("Invalid window score")
    times = offers.trigger.to_numpy()
    if not ((times >= 0) & (times < 82800)).all():
        raise ValueError("Invalid trigger time")
    keys = pd.MultiIndex.from_arrays([offers.date, boundaries(times)], names=["date", "window"])
    top = pd.Series(scores, index=keys).groupby(level=["window", "date"]).max()
    # Shift on observed window dates, then roll. A missing window adds no observation.
    limit = (
        top.groupby(level="window")
        .transform(lambda s: s.shift().rolling(HISTORY, min_periods=MINIMUM).quantile(PERCENTILE))
        .clip(lower=0)
    )
    return limit.swaplevel().reindex(keys).to_numpy()


def trades(a, scenario, score, threshold, policy="pace"):
    pre, fee = SCENARIOS[scenario]
    score, threshold = np.asarray(score, float), np.asarray(threshold, float)
    if (
        score.shape != threshold.shape
        or score.shape != (len(a),)
        or not np.isfinite(score + threshold).all()
        or (threshold < 0).any()
    ):
        raise ValueError("Invalid per-trigger thresholds or scores")
    b = a.loc[score > threshold].copy()
    b["score"] = score[score > threshold]
    b["threshold"] = threshold[score > threshold]
    b["window"] = boundaries(b.trigger.to_numpy())
    b["order"] = b.plan.map(PLANS.index)
    b.sort_values(
        ["date", "trigger", "score", "s", "order"],
        ascending=[True, True, False, True, True],
        inplace=True,
        ignore_index=True,
    )
    if (b.trigger < b.s).any() or b.duplicated(["date", "s", "plan"]).any():
        raise ValueError("Invalid offer chronology")
    b["risk"] = (500 * b.pts).round().astype(int) + fee
    day = None
    cash = 3_000_000
    take = []
    for i, (date, contact, trigger, window, risk) in enumerate(
        b[["date", "s", "trigger", "window", "risk"]].itertuples(index=False, name=None)
    ):
        if day != date:
            day = date
            occupied = set()
            ready = daily = 0
        if (
            window in occupied
            or contact < ready
            or cash < 2_000_000
            or risk > min(12_000, 30_000 + daily)
        ):
            continue
        # Only the first feasible submission can reveal an outcome. All later
        # triggers for an old setup fail the fresh-contact test above.
        if trigger != b.at[i, pre + "trigger_s"]:
            raise ValueError("Trigger changed after the decision")
        reason = b.at[i, pre + "reason"]
        end = b.at[i, pre + "exit_s"]
        if not trigger < end <= 82800:
            raise ValueError("Exit clock before decision")
        take.append(i)
        if reason in ("unresolved", "cancel"):
            ready = 82800
            continue
        if reason not in ("stop", "trail", "target", "time", "gap"):
            raise ValueError("Unknown order result")
        pnl = round(100 * b.at[i, pre + "gross"]) - fee
        cash += pnl
        daily += pnl
        occupied.add(window)
        ready = 82800 if reason == "gap" else end + 300

    chosen = b.iloc[take].reset_index(drop=True)
    out = chosen[[*META, "plan", "trigger_mark", "score", "threshold", "window", "risk"]].copy()
    paths = chosen[[pre + k for k in PATH]].copy()
    paths.columns = PATH
    out = pd.concat([out, paths], axis=1)
    out["risk"] /= 100
    out["cost"] = np.where(out.reason.isin(["unresolved", "cancel"]), 0, fee / 100)
    out["net"] = (out.gross - out.cost).round(2)
    out["balance"] = (30_000 + out.net.fillna(0).cumsum()).round(2)
    out["policy"], out["scenario"] = policy, scenario
    if round(out.net.sum() * 100) != cash - 3_000_000 or out.duplicated(["date", "window"]).any():
        raise ValueError("Broken cash or fill limit")
    return out
