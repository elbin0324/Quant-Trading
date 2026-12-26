"""Retrospective diagnosis of frozen V16 probabilities. No strategy reranking or fit."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .m15_learn import initial_visits, outcomes
from .m16_learn import DESIGNS, ID


def pairs(scores, labels):
    """Return twice the concordant count (one for a tie) and all +/- pairs."""
    if (
        not scores.index.equals(labels.index)
        or not labels.isin([True, False]).all()
        or not np.isfinite(scores).all()
    ):
        raise ValueError("Expected paired known labels and finite scores")
    k = int(labels.sum())
    ranks = scores.rank(method="average")
    points = int(round(2 * ranks[labels.astype(bool)].sum())) - k * (k + 1)
    return points, k * (len(labels) - k)


def score_one(group, key):
    """Keep expiries in the actual rejection target, remove them only in diagnostics."""
    score = group[key + "_reject"]
    known = group.q_result
    moved = known.ne("expiry")
    reject = known.eq("reject")
    if not known.isin(["reject", "expiry", "break"]).all() or not score.between(0, 1).all():
        raise ValueError("Check forecast support")
    return dict(
        n=len(group),
        rejected=int(reject.sum()),
        expired=int((~moved).sum()),
        probability=float(score.mean()),
        brier=float(((score - reject.astype(float)) ** 2).mean()),
        pairs={
            "rejection": pairs(score, reject),
            "direction_given_cross": pairs(score[moved], reject[moved]),
            "rejection_vs_expiry": pairs(score[reject | ~moved], reject[reject | ~moved]),
            "any_cross": pairs(score, moved),
        },
    )


def summarize(blocks):
    size = sum(r["n"] for r in blocks)
    pooled = {k: sum(r[k] for r in blocks) for k in ("n", "rejected", "expired")}
    for k in ("probability", "brier"):
        pooled[k] = sum(r[k] * r["n"] for r in blocks) / size
    excess = {}
    for k in ("rejection", "direction_given_cross", "rejection_vs_expiry", "any_cross"):
        total = sum(r["pairs"][k][1] for r in blocks)
        points = sum(r["pairs"][k][0] for r in blocks)
        pooled[k] = points / (2 * total) if total else None
        excess[k] = points - total
    if excess["rejection"] != excess["direction_given_cross"] + excess["rejection_vs_expiry"]:
        raise ArithmeticError("Crossing and expiry pair sets must partition the fitted task")
    pooled["expiry_share_of_excess"] = (
        excess["rejection_vs_expiry"] / excess["rejection"] if excess["rejection"] else None
    )
    return pooled


def diagnose(home=Path("artifacts")):
    f = pd.read_csv(home / "model16/learn.csv.gz", float_precision="round_trip")
    v = initial_visits(pd.read_csv(home / "model15/timing.csv.gz", float_precision="round_trip"))
    v = v.loc[v.date.ge("2021-01-01")].reset_index(drop=True)
    if not f[ID].equals(v[ID]):
        raise ArithmeticError("Labeled population and forecasts differ")
    labels = outcomes(v)
    f = f.assign(q_result=labels.q_result, gross=labels.n_gross, year=f.date.str[:4])
    calendar = json.loads((home / "model16/accounts.json").read_text())["days"]
    dates = f.groupby("date").size().reindex(calendar, fill_value=0)
    if int(dates.sum()) != len(f) or not v.n_split_reason.isin(["time", "gap"]).all():
        raise ArithmeticError("Date or payoff missing")
    result = dict(
        visits=len(f),
        scheduled=len(calendar),
        days_with_contact=int(dates.gt(0).sum()),
        unknown=int(f.q_result.eq("unknown").sum()),
        designs={},
        interpretation="Frozen earlier-year fits. AUC compares within-year pairs. "
        "Groups are retrospective descriptions, not available trading filters.",
    )
    for key in DESIGNS:
        forecasts = f[key + "_reject"]
        # Use fractional mids of tied ranks. A whole tie goes to a single bin.
        bins = np.floor(
            (forecasts.groupby(f.year).rank(method="average") - 0.5)
            / f.groupby("year").date.transform("size")
            * 5
        ).astype(int)
        known = f.q_result.ne("unknown")
        blocks = {year: score_one(group, key) for year, group in f[known].groupby("year")}
        groups = []
        for i in range(5):
            frame = f[bins.eq(i)]
            part = frame[frame.q_result.ne("unknown")]
            if part.empty:
                raise ValueError("Empty diagnostic group")
            groups.append(
                dict(
                    n=len(frame),
                    known=len(part),
                    score=float(frame[key + "_reject"].mean()),
                    gross_follow=float(frame.gross.mean()),
                    rejected=int(part.q_result.eq("reject").sum()),
                    expired=int(part.q_result.eq("expiry").sum()),
                    broke=int(part.q_result.eq("break").sum()),
                )
            )
        result["designs"][key] = dict(
            pooled=summarize(list(blocks.values())),
            years={y: summarize([b]) for y, b in blocks.items()},
            approvals={p: int(f[p + "_" + key + "_side"].ne(0).sum()) for p in ("early", "wide")},
            days_with_approval={
                p: int(f.loc[f[p + "_" + key + "_side"].ne(0), "date"].nunique())
                for p in ("early", "wide")
            },
            groups=groups,
        )
    return result


if __name__ == "__main__":
    r = diagnose()
    base = Path("artifacts/model20")
    base.mkdir(exist_ok=True)
    (base / "forecasts.json").write_text(json.dumps(r, indent=2, allow_nan=False) + "\n")
    print(r["visits"], r["days_with_contact"], r["unknown"])
    for k, d in r["designs"].items():
        print(k, d["pooled"])
    print(r["designs"]["full"]["groups"])
