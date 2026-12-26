"""V10 directional contrasts on the complete opportunity file, before capital limits."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from tools.m12_challenge import DRAWS, SEED, Months

KEY = ["date", "s", "d"]
COLUMNS = [
    *KEY,
    "stage",
    "trigger",
    "kind",
    "rule",
    *(
        f"{p}_{side}_{field}"
        for p in ("n", "z")
        for side in ("long", "short")
        for field in ("gross", "net")
    ),
]


def _stages(panel):
    if (
        panel.empty
        or panel.duplicated([*KEY, "stage"]).any()
        or not panel.stage.isin([0, 1]).all()
        or not panel.rule.isin([-1, 0, 1]).all()
        or not panel.d.isin([-1, 1]).all()
    ):
        raise ValueError("Expected unique, oriented return and recheck rows")
    if not panel.loc[panel.stage.eq(1), "kind"].isin(["break", "reject", "timeout"]).all():
        raise ValueError("Unknown recheck type")
    a, b = (panel[panel.stage == k].set_index(KEY) for k in (0, 1))
    if not b.index.isin(a.index).all():
        raise ValueError("Recheck without a parent")
    a, b = a.reset_index(), b.reindex(a.index).reset_index()
    if (
        not (a.kind.eq("return") & a.s.eq(a.trigger)).all()
        or (b.trigger <= a.s).any()
        or not (b.rule.fillna(0) == a.d * b.kind.map({"break": 1, "reject": -1}).fillna(0)).all()
    ):
        raise ValueError("Unexpected vote or recheck clock")
    return a, b


def _period(a, b, prefix):
    months = Months(a.date)
    d = a.d.to_numpy()
    all_rows = np.ones(len(a), bool)
    strength = d * a.rule.to_numpy()
    later = b.rule.fillna(0).to_numpy()

    def check(frame, mask, side):
        # A random side earns the midpoint of the two protected gross outcomes.
        # A pass earns zero under both rules, including a missing recheck.
        long, short, lnet, snet = (
            frame[f"{prefix}_{col}"].to_numpy(float)
            for col in ("long_gross", "short_gross", "long_net", "short_net")
        )
        live = side != 0
        priced = np.isfinite([long, short, lnet, snet]).all(axis=0)
        known = mask & (~live | priced)
        edge = np.where(live, side * (long - short) / 2, 0)
        gross = np.where(live, (long + short) / 2 + edge, 0)
        net = np.where(side == 1, lnet, np.where(side == -1, snet, 0))
        out = months.means(known, edge=edge, gross=gross, net=net)
        out.update(
            missing_pair=int((mask & ~known).sum()),
            pass_count=int((mask & ~live).sum()),
            cancel=int((known & live & (gross == net)).sum()),
        )
        return out

    # Follow the approach as a diagnostic on the two groups the rules skip.
    # Each confirmation group is priced only from its *later* decision.
    return dict(
        parents=len(a),
        absent=int(b.kind.isna().sum()),
        stronger=check(a, strength == 1, d),
        weaker=check(a, strength == -1, -d),
        split_follow=check(a, strength == 0, d),
        breakout=check(b, b.kind.eq("break").to_numpy(), d),
        rejection=check(b, b.kind.eq("reject").to_numpy(), -d),
        timeout_follow=check(b, b.kind.eq("timeout").to_numpy(), d),
        attack_rule=check(a, all_rows, a.rule.to_numpy()),
        confirmation_rule=check(b, all_rows, later),
    )


def study(panel):
    a, b = _stages(panel)
    recent = a.date.ge("2025-01-01")
    out = dict(seed=SEED, draws=DRAWS)
    for scenario, prefix in (("normal", "n"), ("both", "z")):
        out[scenario] = dict(all=_period(a, b, prefix))
        if recent.any():
            out[scenario]["recent"] = _period(a.loc[recent], b.loc[recent], prefix)
    return out


if __name__ == "__main__":
    path = Path("artifacts/model12/offers.csv.gz")
    print(json.dumps(study(pd.read_csv(path, usecols=COLUMNS)), allow_nan=False, indent=2))
