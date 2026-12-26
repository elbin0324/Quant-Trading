"""Reuse the Model 7 ledger and produce matched forecast and account diagnostics."""

import numpy as np
import pandas as pd

from .m4_account import daily_pnl, fills, interval
from .m7_account import IDENTITY, PATH, STATE, account, summary
from .m8_learn import MASK, NAMES, PRIMARY

CONTROLS = ("long", "cue", "drift")
PARENTS = dict(zip(NAMES, ("null", *NAMES[:-1]), strict=True))


def assemble(a, pred):
    if (
        not a[IDENTITY].equals(pred[IDENTITY])
        or a.duplicated(IDENTITY).any()
        or not np.array_equal(a.z_pts, pred.pts)
    ):
        raise ValueError("Misaligned offers")
    return pd.concat([pred, a[STATE + PATH + ["slow_" + k for k in PATH]]], axis=1)


def route(a, name, scenario, *, long_only=False):
    """Use symmetric paths. Controls follow the same entry screen with independent capital."""
    policy = PRIMARY if name in CONTROLS else name
    b = a.copy()
    side = np.sign(b[policy])
    if name == "long" or long_only:
        side = np.ones(len(b))
    elif name in ("cue", "drift"):
        side = b[name]
    b["linear"] = side * b[policy].abs()
    b["linear_limit"] = b[policy + "_limit"]
    # Carry the original forecast through the two extra M7 export fields.
    b["blend"] = b[policy]
    b["trees"] = b["q_" + policy]
    r = (
        account(b, "linear", scenario)
        .drop(columns="linear")
        .rename(columns={"blend": "forecast", "trees": "q"})
    )
    r["policy"] = name
    return r


def describe(rows, dates):
    stats = summary(rows, dates)
    r = fills(rows)
    daily = daily_pnl(rows, dates)
    stats["net_without_best_two"] = round(float(daily.sum() - np.sort(daily)[-2:].sum()), 2)
    stats["lost"] = int((r.net < 0).sum())
    stats["stops"] = int(((r.net < 0) & r.reason.eq("stop")).sum())
    stats["flipped"] = int(((r.gross >= 0) & (r.net < 0)).sum())
    stats["predicted"] = round(float((r.forecast * r.side - r.cost).sum()), 2)
    return stats


def paired(a, b, dates):
    diff = daily_pnl(a, dates) - daily_pnl(b, dates)
    return dict(change=round(float(diff.sum()), 2), ci=interval(diff, dates))


def score_summary(b, name, parent):
    """Paired direction loss, equally timed, with a block bootstrap on entire months."""
    risk = 5 * b.pts.to_numpy()
    y = b.gross.to_numpy() / risk
    q = b["q_" + name].to_numpy()
    old_q = 0.5 if parent == "null" else b["q_" + parent].to_numpy()
    pred = b[name].to_numpy() / risk
    old_pred = 0 if parent == "null" else b[parent].to_numpy() / risk
    w = abs(y)
    if w.sum() == 0:
        return None

    def brier(p):
        return w * (p - (y > 0)) ** 2

    delta = brier(q) - brier(old_q)
    mse = (pred - y) ** 2 - (old_pred - y) ** 2
    _, month = np.unique(b.date.str[:7], return_inverse=True)
    count = np.bincount(month)
    amount = np.bincount(month, weights=w)
    draws = np.random.default_rng(8123).integers(len(count), size=(5000, len(count)))

    def ci(value, weight):
        nom = np.bincount(month, weights=value)[draws].sum(axis=1)
        den = weight[draws].sum(axis=1)
        return np.quantile(nom[den > 0] / den[den > 0], [0.025, 0.975]).tolist()

    def diff(mask):
        if w[mask].sum() == 0:
            return None
        return dict(
            n=int(mask.sum()),
            days=int(b.date[mask].nunique()),
            direction=float(delta[mask].sum() / w[mask].sum()),
            payoff=float(mse[mask].mean()),
        )

    groups = {
        "overnight": b.window == 0,
        "morning": b.window == 1,
        "afternoon": b.window == 2,
        "small": b.pts <= 10,
        "medium": (b.pts > 10) & (b.pts <= 15),
        "large": b.pts > 15,
        "same_day": b.o_zero == 1,
        "later": (b.o_zero == 0) & (b.o_known == 1),
    }
    return dict(
        parent=parent,
        n=len(b),
        days=int(b.date.nunique()),
        months=len(count),
        direction=float(delta.sum() / w.sum()),
        direction_ci=ci(delta, amount),
        payoff=float(mse.mean()),
        payoff_ci=ci(mse, count),
        share_loss=float(brier(q).sum() / w.sum()),
        gross_mse=float(((pred - y) ** 2).mean()),
        groups={k: diff(m.to_numpy()) for k, m in groups.items()},
    )


def diagnostics(a, runs, dates):
    comparisons = {}
    resolved = a[a.gross.notna()]
    for name, parent in PARENTS.items():
        available = a[MASK[name]].eq(1) if name in MASK else pd.Series(True, index=a.index)
        take = a[available & a.gross.notna()]
        info = dict(
            matched=score_summary(take, name, parent),
            annual_days=a.loc[available].groupby(a.date.str[:4]).date.nunique().to_dict(),
        )
        if parent != "null":
            for scenario in ("normal", "both"):
                info[scenario] = paired(runs[name, scenario], runs[parent, scenario], dates)
        if name in MASK:
            if not np.array_equal(a.loc[~available, name], a.loc[~available, parent]):
                raise ValueError("Uncovered signal changed")
            altered = (a[name].abs() - 3.72 > a[name + "_limit"]) != (
                a[parent].abs() - 3.72 > a[parent + "_limit"]
            )
            info["indirect"] = int((~available & altered).sum())
            info["direct"] = int((available & altered).sum())
            control = route(a, name, "normal", long_only=True)
            info["long_only"] = dict(
                summary=describe(control, dates), **paired(runs[name, "normal"], control, dates)
            )
            info["vs_clock"] = score_summary(take, name, "clock")
        comparisons[name] = info
    main = runs[PRIMARY, "normal"]
    matched = fills(main).merge(
        a[IDENTITY + ["cue", "drift"]], how="left", on=IDENTITY, validate="one_to_one"
    )
    controls = {}
    for k in CONTROLS:
        side = 1 if k == "long" else matched[k]
        amount = (matched.gross * matched.side * side - matched.cost * abs(side)).sum()
        controls[k] = dict(
            matched=round(float(amount), 2), **paired(main, runs[k, "normal"], dates)
        )
    return dict(
        comparisons=comparisons,
        controls=controls,
        clock=score_summary(resolved, PRIMARY, "clock"),
        null=score_summary(resolved, PRIMARY, "null"),
        unresolved=len(a) - len(resolved),
        cancels=int(a.reason.eq("cancel").sum()),
    )
