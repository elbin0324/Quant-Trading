"""Explain the existing Model 8 reaction forecast and its most frequent overrides."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m6_account import STAGES
from quant.m7_account import IDENTITY
from quant.m7_learn import COST
from quant.m7_state import PLANS
from quant.m8_learn import PRIMARY, block, signal, transform
from tools.m8_panel import load

TERMS = "reject_side impulse final_move duration absorption churn same gap5400 opening_move".split()


def contributions(spec, x, cue):
    """Return all centered logit terms. Positive values favor opposing the conventional side."""
    parts = pd.DataFrame(transform(spec, x) * spec["coef"], index=x.index, columns=x.columns)
    parts["intercept"] = spec["intercept"]
    return parts.mul(-cue, axis=0)


def explain(a, v, model):
    """Reconstruct all trigger forecasts and retain group sums plus selected terms."""
    if not a[IDENTITY].equals(v[IDENTITY]) or not np.array_equal(a.z_pts, v.pts):
        raise ValueError("Offer alignment")
    cue = np.where(a.plan.isin(["break", "retest"]), a.d, -a.d)
    np.testing.assert_array_equal(cue, v.cue)
    clock, trend = block(a), block(a, True)
    spec = model[PRIMARY]
    parts = contributions(spec, block(a, True, True), cue)
    groups = {
        "clock": [*clock, "intercept"],
        "market": list(trend.columns.difference(clock.columns))
        + "fear vix_trend skew_pressure vvix_trend gap_risk breadth_risk".split(),
        "label": [p + "_side" for p in PLANS],
        "interactions": [p + "_trend" for p in PLANS]
        + ["opposing_trend", "aligned_trend", "breadth"],
        "path": "impulse final_move efficiency recoil penetration duration dwell retests wick body close".split(),
        "activity": "pressure fast_pressure absorption volume churn".split(),
        "level": (
            "drive compression ma confluence competition forward_space no_obstacle_seen count "
            "same previous_volume previous_recovery previous_wick previous_displacement"
        ).split(),
    }
    if sorted(sum(groups.values(), [])) != sorted(parts.columns):
        raise ValueError("The attribution must cover each term exactly once")
    result = pd.DataFrame({"group_" + k: parts[cols].sum(axis=1) for k, cols in groups.items()})
    eta = -cue * result.sum(axis=1)
    q = 1 / (1 + np.exp(-eta))
    magnitude = np.exp(signal(model["magnitude"], clock).clip(-4, 1))
    gross = magnitude * (2 * q - 1) * 5 * a.z_pts
    errors = {}
    for key, estimate in (("magnitude", magnitude), ("q_reaction", q), (PRIMARY, gross)):
        np.testing.assert_allclose(estimate, v[key], atol=1e-10, rtol=0)
        errors[key] = float(np.max(abs(estimate - v[key])))
    return result.join(parts[TERMS].add_prefix("term_")), errors


def join_fills(offers, trades):
    keys = "forecast q side score threshold gross net cost".split()
    a = offers.merge(trades[IDENTITY + keys], on=IDENTITY, how="left", validate="one_to_one")
    a["filled"] = a.side.notna()
    a["opposed"] = a.cue * a[PRIMARY] < 0
    a["passed"] = a[PRIMARY].abs() - COST > a.reaction_limit
    a["cue_net"] = (a.gross * a.side * a.cue - a.cost).round(2)
    q = a[a.filled]
    if (
        len(q) != len(trades)
        or not q.passed.all()
        or not q.side.eq(np.sign(q[PRIMARY])).all()
        or not q.cost.eq(COST).all()
        or not q.net.eq((q.gross - q.cost).round(2)).all()
        or not q.threshold.eq(q.reaction_limit).all()
        or not q.forecast.eq(q[PRIMARY]).all()
        or not q.q.eq(q.q_reaction).all()
        or not q.score.eq(q.forecast.abs() - COST).all()
    ):
        raise ValueError("Executed forecast differs from the recorded offer")
    return a


def counts(a):
    return dict(n=len(a), opposed=int(a.opposed.sum()))


def support(a):
    """Count agreement of each signed subtotal with the actual override."""
    q = a[a.opposed]
    out = counts(a)
    if "group_clock" in q:
        out.update(
            path_support=int((q.group_path + q.group_activity > 0).sum()),
            context_support=int((q.group_market + q.group_clock > 0).sum()),
        )
    return out


def summarize(a):
    """Compare an unchanged set of triggers, selected trades and their matched cue sides."""
    r = a[a.filled]
    opp = r[r.opposed]

    def earnings(v):
        return dict(
            n=len(v),
            losses=int((v.net < 0).sum()),
            net=round(float(v.net.sum()), 2),
            cue_net=round(float(v.cue_net.sum()), 2),
            predicted=round(float(v.score.sum()), 2),
        )

    out = dict(
        triggers=counts(a),
        passed=counts(a[a.passed]),
        filled=counts(r),
        overrides=earnings(opp),
        longs=earnings(opp[opp.side == 1]),
        shorts=earnings(opp[opp.side == -1]),
    )
    if "group_clock" in a:
        for name, v in (("all", a), ("opposed", opp), ("agreed", r[~r.opposed])):
            groups = v.filter(regex="^group_")
            context = v.group_market + v.group_clock
            path = v.group_path + v.group_activity
            out[name] = dict(
                n=len(v),
                total=float(groups.sum(axis=1).mean()),
                mean=v.filter(regex="^(group_|term_)").mean().to_dict(),
                path_positive=int((path > 0).sum()),
                context_positive=int((context > 0).sum()),
                q_against=float(np.where(v.cue == 1, 1 - v.q_reaction, v.q_reaction).mean()),
            )
    return out


def audit(folder, published=False):
    book = pd.read_csv(folder / "ledger.csv.gz", float_precision="round_trip")
    trades = book[book.policy.eq(PRIMARY) & book.scenario.eq("normal")]
    offers = pd.read_csv(folder / "offers.csv.gz", float_precision="round_trip")
    parts, annual = [], {}
    for year, chunk in offers.groupby(offers.date.str[:4]):
        model = json.loads((folder / "fits" / f"{year}.json").read_text())
        spec = model[PRIMARY]
        coef = dict(zip(spec["fields"], spec["coef"], strict=True))
        annual[year] = {"coefficients": {k: coef[k] for k in TERMS}}
        v = chunk.reset_index(drop=True)
        if not published:
            extra, errors = explain(load([year]), v, model)
            annual[year]["max_error"] = errors
            v = v.join(extra)
        parts.append(v)
    a = join_fills(pd.concat(parts, ignore_index=True), trades)
    rejected = a[a.plan.eq("reject")]
    for year, chunk in rejected.groupby(rejected.date.str[:4]):
        annual[year]["rejections"] = summarize(chunk)
    periods = {}
    for stage, years in STAGES.items():
        v = a[a.date.str[:4].isin(map(str, years))]
        periods[stage] = dict(
            all=support(v[v.filled]),
            plans={k: support(b) for k, b in v[v.filled].groupby("plan")},
            rejections=summarize(v[v.plan.eq("reject")]),
        )
    return dict(annual=annual, periods=periods)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=Path("artifacts/model8"))
    cli.add_argument("--published", action="store_true", help="Skip private feature reconstruction")
    args = cli.parse_args()
    print(json.dumps(audit(args.folder, args.published), indent=2, allow_nan=False))
