"""Audit retrospective reassignments and attribution of approved orders in V13 and V14."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m13_account import ID, RISK_FIELDS, SCENARIOS, ordered, route
from tools.m13_challenge import DRAWS, SEED, Months

MODELS = {
    "v13": ("v13_signed_r", "v13_best", "v13_side", "v13-ledger"),
    "v14": ("signed_r", "best_side", "v14_side", "ledger"),
}
CELLS = {
    "reaction": ["date", "cash", "rule"],
    "risk": ["date", "cash", "side", "stop_band"],
    "intersection": ["date", "cash", "rule", "side", "stop_band"],
}
STATUS = ("filled", "occupied", "loss_budget", "floor", "halt", "cancel", "unresolved")
PATH = ("exit", "exit_s", "reason", "gross", "net", *RISK_FIELDS)
FIELDS = [
    *ID,
    "rule",
    "pts",
    *(field for score, best, gate, _ in MODELS.values() for field in (score, best, gate)),
    *(p + "_" + k for p, _ in SCENARIOS.values() for k in ("entry", "entry_s")),
    *(f"{p}_{s}_{k}" for p, _ in SCENARIOS.values() for s in ("long", "short") for k in PATH),
]


def fair_walk():
    """Exact expectation for a fair two-increment day. Approve only after a specified sign."""
    result = {}
    for condition in [-1, 1]:
        payoffs = [(y, (x + y) / 2) for x, y in product([-1, 1], repeat=2) if x == condition]
        actual, placebo = np.mean(payoffs, axis=0).tolist()
        result[str(condition)] = dict(actual=actual, placebo=placebo, lift=actual - placebo)
    return result


def observed(offers, ledger, model, scenario):
    """Replay the original ranking, recording the reason at each proposal's own clock."""
    score, best, gate, _ = MODELS[model]
    p, fee = SCENARIOS[scenario]
    q = ordered(offers.assign(edge_r=offers[score].abs(), v13_side=offers[gate]))
    q["side"] = q[best]
    q["active"] = q.v13_side.ne(0)
    q["cash"] = q.trigger.between(55800, 79200, inclusive="left")
    q["stop_band"] = np.searchsorted([10, 15], q.pts)
    if (
        not q.rule.isin([-1, 1]).all()
        or not q.side.isin([-1, 1]).all()
        or not np.isfinite(q.edge_r).all()
        or not q.pts.between(8, 20).all()
        or (q.active & q.v13_side.ne(q.side)).any()
    ):
        raise ValueError("Invalid signal or side")
    for field in ("reason", "net", "gross"):
        q[field] = np.where(q.side.eq(1), q[f"{p}_long_{field}"], q[f"{p}_short_{field}"])
    cancel = q.reason.eq("cancel")
    if (
        not q.reason.isin(["gap", "stop", "time", "cancel", "unresolved"]).all()
        or not q.net.isna().equals(q.reason.eq("unresolved"))
        or (cancel & q.net.ne(0)).any()
        or not np.allclose(
            q.net, q.gross - ~cancel * (fee / 100), rtol=0, atol=1e-9, equal_nan=True
        )
    ):
        raise ValueError("Invalid chosen-side net or outcome")
    log = []
    replay = route(q, "model", scenario, log=log, causal_status=True)
    actual = ledger[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
    pd.testing.assert_frame_equal(
        replay, actual.reset_index(drop=True), check_dtype=False, check_exact=True
    )
    if [(r["date"], r["trigger"]) for r in log] != list(
        q.loc[q.active, ["date", "trigger"]].itertuples(index=False, name=None)
    ):
        raise ValueError("Approval order mismatch")
    q["status"] = "pass"
    q.loc[q.active, "status"] = [r["status"] for r in log]
    sent = q.status.eq("sent")
    q.loc[sent, "status"] = np.where(
        q.loc[sent, "reason"].isin(["cancel", "unresolved"]), q.loc[sent, "reason"], "filled"
    )
    if model == "v14":
        # This diagnostic already ran in V14. A newly occupied account can miss
        # a funded fill, even if the only relaxed constraints were financial.
        shadow = route(q, "shadow", scenario, causal_status=True)
        saved = ledger[ledger.policy.eq("shadow") & ledger.scenario.eq(scenario)]
        pd.testing.assert_frame_equal(
            shadow, saved.reset_index(drop=True), check_dtype=False, check_exact=True
        )
        fills = shadow[~shadow.reason.isin(["cancel", "unresolved"])]
        q["shadow"] = pd.MultiIndex.from_frame(q[ID]).isin(pd.MultiIndex.from_frame(fills[ID]))
    return q


def matched(q, months, fields):
    """Keep k flags per group of known outcomes and each opportunity's preferred side."""
    known = q.net.notna()
    groups = q.loc[known].groupby(fields)
    control = groups.net.transform("mean").reindex(q.index)
    varied = groups.active.transform("mean").reindex(q.index).between(0, 1, inclusive="neither")
    approved = known & q.active
    values = dict(actual=q.net, placebo=control, lift=q.net - control)
    return {
        "all": months.means(approved.to_numpy(), **values),
        "varied": months.means((approved & varied).to_numpy(), **values),
    }


def routing(q, months):
    """Account for each known approval once, independent of its counterfactual overlap."""
    masks = {"approved": q.active, **{k: q.status.eq(k) for k in STATUS}}
    if not q.status.isin(STATUS).equals(q.active):
        raise ValueError("Unclassified approval")
    result = {}
    for key, mask in masks.items():
        known = (mask & q.net.notna()).to_numpy()
        result[key] = {
            "count": int(mask.sum()),
            "dates": int(q.date[known].nunique()),
            "sum": round(float(q.net[known].sum()), 2),
            **months.means(known, mean=q.net),
        }
    all_known, fills = result["approved"], result["filled"]
    if fills["n"]:
        for key in STATUS:
            group = result[key]
            group["contribution"] = (group["sum"] - group["n"] * fills["mean"]) / all_known["n"]
    return result


def shadow_comparison(q):
    """Count settled trades that survive or change on freeing the cash constraints."""
    masks = {
        "all": q.shadow,
        "displaced": ~q.shadow & q.status.eq("filled"),
        **{k: q.shadow & q.status.eq(k) for k in STATUS},
    }
    return {
        name: dict(n=int(mask.sum()), net=round(float(q.net[mask].sum()), 2))
        for name, mask in masks.items()
    }


def selection(offers, ledgers, days):
    """Same historical dates, opportunities and match fields for both gates."""
    if not days or days != sorted(set(days)) or not set(offers.date).issubset(days):
        raise ValueError("Invalid calendar")
    result = dict(draws=DRAWS, seed=SEED, fair_walk=fair_walk())
    for scenario in SCENARIOS:
        result[scenario] = {}
        for model in MODELS:
            q = observed(offers, ledgers[model], model, scenario)
            periods = result[scenario][model] = {}
            for name, start in (("all", ""), ("recent", "2025"), ("late_2026", "2026-08-01")):
                dates = [day for day in days if day >= start]
                if not dates:
                    continue
                a = q[q.date.isin(dates)]
                months = Months(dates, a.date)
                periods[name] = {
                    "opportunities": len(a),
                    "known": int(a.net.notna().sum()),
                    "routing": routing(a, months),
                    **{k: matched(a, months, fields) for k, fields in CELLS.items()},
                }
                if model == "v14":
                    periods[name]["shadow"] = shadow_comparison(a)
    return result


def published(root=Path("artifacts/model14")):
    def read(name, fields=None):
        return pd.read_csv(root / f"{name}.csv.gz", usecols=fields, float_precision="round_trip")

    ledgers = {model: read(spec[-1]) for model, spec in MODELS.items()}
    days = json.loads((root / "summary.json").read_text())["days"]
    return selection(read("offers", FIELDS), ledgers, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model14"))
    parser.add_argument("--out", type=Path, default=Path("artifacts/model15/selection.json"))
    args = parser.parse_args()
    data = published(args.root)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(data, allow_nan=False, indent=2) + "\n", encoding="utf-8")
