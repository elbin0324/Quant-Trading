"""Post-study sensitivity to the last shrinkage step. No refitting or threshold search."""

import gzip

import numpy as np
import pandas as pd

from quant.m4_account import stats
from quant.m5_panel import dump
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_panel import OUT
from quant.m6_study import check, get
from quant.m6_trigger import orders
from tools.m6_joint_run import INDEX, execution


def serialize(frame, name):
    data = frame.to_csv(index=False).encode()
    (OUT / name).write_bytes(gzip.compress(data, mtime=0))


def probe(stage, years):
    a = pd.concat([execution(y) for y in years], ignore_index=True)
    days = get(OUT / f"{stage}.json")["days"]
    ref = get(OUT / "joint.json")[stage]["policies"]["joint"]
    if len(a) != ref["positive"] + int((a.score <= 0).sum()) or float(a.score.max()) != ref["peak"]:
        raise ValueError("Unexpected joint data")
    if (~np.isfinite(a.gross)).any() or a.reason.isin(["skip", "unresolved"]).any():
        raise ValueError("Incomplete opportunity comparison")
    a["net"] = (a.gross - np.where(a.reason == "cancel", 0, 3.72)).round(2)
    serialize(a[INDEX + ["score", "prior", "net"]], f"joint-scores-{stage}.csv.gz")
    err = {key: float(np.mean((a[key] - a.net) ** 2)) for key in ("score", "prior")}
    # Every opportunity competes here, letting simultaneous triggers and idle
    # time affect the portfolio only in the account replay below.
    top = a.score.groupby(a.date.str[:4]).rank(pct=True, method="average") > 0.90
    lift = a.loc[top, "net"].mean() - a.net.mean()
    peak = a.loc[a.score.idxmax(), INDEX + ["score", "net"]].to_dict()
    a["score"] = a.prior + 2 * (a.score - a.prior)
    result = dict(
        squared_error_usd2=err,
        net_per_trigger=float(a.net.mean()),
        highest_tenth_usd=float(a.loc[top, "net"].mean()),
        lift=float(lift),
        best=peak,
        positive=int((a.score > 0).sum()),
        scenarios={},
    )
    logs = []
    for scenario in SCENARIOS:
        b = orders(a, "joint", scenario)
        b["policy"] = "unshrunk"
        logs.append(b)
        r = stats(b, days)
        r.update(
            by_plan=b.plan.value_counts().to_dict(),
            annual=b.groupby(b.date.str[:4]).net.sum().round(2).to_dict(),
        )
        result["scenarios"][scenario] = r
        print(stage, scenario, r["n"], r["net"], flush=True)
    serialize(pd.concat(logs, ignore_index=True), f"unshrunk-{stage}.csv.gz")
    return result


if __name__ == "__main__":
    check()
    dump(OUT / "joint-sensitivity.json", {k: probe(k, v) for k, v in STAGES.items()})
