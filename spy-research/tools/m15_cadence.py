"""Apply the frozen first-visit model to partial 2026 ES transaction closes."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m3_replay import days_from, tape
from quant.m5_panel import dump
from quant.m5_quality import roll_window
from quant.m12_execution import DELAYS, FEES
from quant.m15_cadence import PANEL, observe, scored

DATA = Path("data")
ROOT = Path("artifacts/model15")


def rebuild(data):
    records, coverage = [], {}
    for day in days_from(data, True):
        raw, mes = tape(data, day, True)
        if roll_window(day):
            coverage[day] = dict(roll=True, marks=len(raw))
            continue
        rows, audit = observe(day, raw, mes, data=data)
        coverage[day] = audit
        if rows is not None:
            records.append(rows)
    return pd.concat(records, ignore_index=True), coverage


def _approvals(rows, model):
    side = rows[model + "_side"]
    a = rows[side.ne(0)]
    out = dict(approved=len(a), days=a.date.nunique())
    for pre, delay in DELAYS.items():
        reason = a[pre + "_split_reason"]
        paid = reason.isin(["time", "gap"])
        gross = a[model + "_side"] * a.d * a[pre + "_gross"]
        charge = FEES[delay] * paid
        out[pre] = dict(
            cancel=int(reason.eq("cancel").sum()),
            unresolved=int(reason.eq("unresolved").sum()),
            priced=int(paid.sum()),
            gross=round(float(gross.sum()), 2),
            costs=round(float(charge.sum()), 2),
            net=round(float((gross - charge).sum()), 2),
        )
    mes = USD * a[model + "_side"] * (a.mes_split - a.mes_entry)
    out["mes"] = dict(
        priced=int(mes.count()),
        gross=round(float(mes.sum()), 2),
        net=round(float((mes - FEES[6]).sum()), 2),
    )
    return out


def _scores(rows):
    hits = rows.q_result.isin(["break", "reject"])
    q = rows.q[hits]
    out = dict(
        eligible=len(rows),
        dates=rows.date.nunique(),
        crossings=int(hits.sum()),
        expiry=int(rows.q_result.eq("expiry").sum()),
        unknown=int(rows.q_result.eq("unknown").sum()),
        by_entry=int(rows.trigger.le(rows.n_entry_s).sum()),
        bounded=int(rows.q.count()),
        direct=_approvals(rows, "direct"),
        hit=_approvals(rows, "hit"),
    )
    for key in ("p0", "p_hit"):
        right = (1 + np.sign(rows[key][hits] - 0.5) * (2 * q - 1)) / 2
        squared = (rows[key] - rows.q) ** 2
        out[key] = dict(
            crossing_accuracy=float(right.mean()) if len(right) else None,
            bounded_mse=float(squared.mean()) if squared.count() else None,
        )
    return out


def summary(panel, coverage):
    days = {k: v for k, v in coverage.items() if not v.get("roll")}
    out = dict(
        files=len(coverage),
        nonroll=len(days),
        first=min(days),
        last=max(days),
        mes_seconds=sum(d["mes_seconds"] for d in days.values()),
        common_seconds=sum(d["common_seconds"] for d in days.values()),
    )
    for arm, rows in panel.groupby("arm"):
        source = "three" if arm == "locked" else arm
        daily = {day: d[source] for day, d in days.items()}
        by_day = rows.groupby("date").size().to_dict()
        expected = {k: v["eligible"] for k, v in daily.items() if v["eligible"]}
        if by_day != expected:
            raise ValueError("Cadence coverage and visit records disagree")
        out[arm] = _scores(rows)
        if arm != "locked":
            for k in ("marks", "gaps", "available", "visits", "instant"):
                out[arm][k] = sum(v[k] for v in daily.values())
            out[arm]["exclusive_seconds"] = out[arm]["available"] - out["common_seconds"]
    return out


def predictions(root, *, data=None):
    csv, report = root / "cadence.csv.gz", root / "cadence-coverage.json"
    fit = json.loads((root / "learn.json").read_text())["fits"]["2026"]
    if data is not None:
        panel, coverage = rebuild(data)
    else:
        released = pd.read_csv(csv, float_precision="round_trip")
        panel = released[["arm", *PANEL, "mes_entry", "mes_split"]]
        coverage = json.loads(report.read_text())["days"]
    out = scored(panel, fit)
    if data is not None:
        out.to_csv(csv, index=False, compression={"method": "gzip", "mtime": 0})
    else:
        pd.testing.assert_frame_equal(
            released[out.columns], out, check_dtype=False, check_exact=True
        )
    dump(report, dict(days=coverage, summary=summary(out, coverage)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rebuild", action="store_true", help="Reobserve private one-second files")
    args = cli.parse_args()
    predictions(ROOT, data=DATA if args.rebuild else None)
