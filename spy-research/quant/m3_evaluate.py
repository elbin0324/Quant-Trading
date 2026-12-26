"""Apply fixed prior-quarter models, reconcile ledgers and replay one-second pairs."""

from __future__ import annotations

import csv
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .m2_sim import Limits, sessions
from .m3_engine import features
from .m3_fit import VARIANTS, explain, score_many
from .m3_train import load, quarter

POLICIES = (
    "full",
    "activity",
    "no_memory",
    "count_only",
    "no_context",
    "no_walls",
    "linear",
    "delay",
    "extra",
)


def trading_limit(limit, out):
    limit.record(out)
    if "exit" in out:
        limit.released = out["exit_s"] + 300


def pack(day, event, plan, score, out):
    omit = {"normal", "slow", "mes"}
    alt = next(
        (
            dict(other["normal"], plan=other["plan"])
            for other in event["plans"]
            if other["plan"] != plan["plan"]
        ),
        None,
    )
    return dict(
        date=day,
        id=f"{day}/{event['s']}/{plan['plan']}",
        **{k: event[k] for k in ("s", "mark", "side", "family", "price", "level")},
        **{k: v for k, v in plan.items() if k not in omit},
        **out,
        rank=score["rank"],
        threshold=score["threshold"],
        forecast=score["net"],
        failed_break=event["x"]["failed_break"],
        alternate=alt,
    )


def apply_day(day, events, scores, policy):
    limits = Limits()
    j = 0
    for ev in events:
        n = len(ev["plans"])
        options = scores[j : j + n]
        j += n
        if not limits.allows(ev["s"]):
            continue
        k = max(range(n), key=lambda i: options[i]["rank"])
        score = options[k]
        if not score["eligible" if policy == "full" else "ranked"]:
            continue
        plan = ev["plans"][k]
        out = plan["slow" if policy == "delay" else "normal"].copy()
        if policy == "extra" and "exit" in out:
            out["net"] = round(out["net"] - 2.50, 2)
            out["cost"] += 2.50
        trading_limit(limits, out)
        yield pack(day, ev, plan, score, out), ev, plan


def daily_scores(events, models):
    rows = [dict(x=features(e, p), risk=p["risk"]) for e in events for p in e["plans"]]
    return {name: score_many(model, rows) for name, model in models.items()}


def detail(day, tape, event, plan, model, out):
    a = int(tape[:, 0].searchsorted(event["s"] - 210))
    b = int(tape[:, 0].searchsorted(out["exit_s"] + 61))
    why = explain(model, features(event, plan), plan["risk"])
    return dict(
        event["detail"],
        trace=tape[a:b, :2].astype(float).tolist(),
        baseline=why["baseline"],
        expected_cost=why["cost"],
        contributions=sorted(why["contributions"].items(), key=lambda r: -abs(r[1]))[:8],
    )


def paired(stats, plan):
    es = plan["normal"]
    mes = plan.get("mes", {})
    if "exit" in es and "exit" in mes:
        stats["fills"] += 1
        stats["es_net"] += es["net"]
        stats["mes_net"] += mes["net"]
        stats["same_entry_second"] += int(es["entry_s"] == mes["entry_s"])
        stats["same_exit_reason"] += int(es["reason"] == mes["reason"])
        stats["abs_entry_pts"] += abs(es["entry"] - mes["entry"])


def variant_for(policy):
    return policy if policy in VARIANTS else "full"


def evaluate(events=Path("artifacts/m3events"), dst=Path("artifacts/model3"), data=Path("data")):
    days = [d for d in sessions() if d >= "2021"]
    scheduled = sessions()
    ledgers = {k: [] for k in POLICIES}
    unresolved, cancels = Counter(), Counter()
    details = {}
    byyear = defaultdict(Counter)
    totals = Counter()
    study = defaultdict(Counter)
    seconds = Counter(dict(sessions=0, samples=0, paired=0, fills=0, es_net=0, mes_net=0))
    allseconds = Counter()
    activityseconds = []
    forecasts = []
    audits = []
    for mode in ("main", "seconds"):
        last = None
        for day in scheduled:
            if not (events / mode / (day + ".json.gz")).exists():
                if (data / ("m2" if mode == "main" else "m3_second") / (day + ".npy")).exists():
                    raise ValueError(f"Missing cached session {day}")
                continue
            obj = load(events / mode, day)
            if mode == "main":
                totals.update(obj["stats"])
                byyear[day[:4]].update(obj["stats"])
            else:
                seconds.update(
                    sessions=1, paired=obj["stats"]["paired"], samples=obj["stats"]["samples"]
                )
            if day < "2021":
                continue
            q = quarter(day)
            if q != last:
                variants = VARIANTS if mode == "main" else ["full"]
                models = {
                    v: json.loads((dst / "fits" / f"{q}-{v}.json").read_text()) for v in variants
                }
                if any(m["asof"] != q or m["trained_through"] >= q for m in models.values()):
                    raise ValueError("Invalid fit date")
                last = q
                if mode == "main":
                    forecasts.append(
                        {
                            k: models["full"][k]
                            for k in (
                                "asof",
                                "trained_through",
                                "cal_intercept",
                                "cal_slope",
                                "threshold",
                                "n_train",
                                "n_calibration",
                            )
                        }
                    )
            stream = obj["events"]
            scores = daily_scores(stream, models)
            pos = 0
            for e in stream:
                size = len(e["plans"])
                batch = scores["full"][pos : pos + size]
                pos += size
                i = max(range(size), key=lambda j: batch[j]["rank"])
                pl = e["plans"][i]
                if mode == "seconds":
                    paired(allseconds, pl)
                    continue
                out = pl["normal"]
                if "exit" not in out:
                    totals["all_" + out["reason"]] += 1
                    continue
                group = e["family"]
                x = e["x"]
                keys = [
                    group,
                    "overall",
                    "memory" if x["mem_count"] else "no memory",
                    "repeated" if x["mem_count"] >= 2 else "fewer than two",
                    "MA in zone" if x["has_ma"] else "no MA in zone",
                    "wall in zone" if x["opt_wall"] else "wall elsewhere or missing",
                    "wall data" if x["opt_present"] else "no wall data",
                    "cash" if x["cash"] else "outside cash",
                    "ranked" if batch[i]["ranked"] else "below cutoff",
                ]
                for key in keys:
                    study[key].update(
                        count=1,
                        net=out["net"],
                        gross=out["gross"],
                        forecast=batch[i]["net"],
                        positive=int(batch[i]["net"] > 0),
                    )
            tape = None
            for policy in POLICIES if mode == "main" else ("activity", "full"):
                for row, ev, plan in apply_day(day, stream, scores[variant_for(policy)], policy):
                    if mode == "seconds":
                        if "exit" in row:
                            seconds[policy] += 1
                            if policy == "activity":
                                paired(seconds, plan)
                                activityseconds.append(dict(row, mes=plan.get("mes")))
                        else:
                            seconds[policy + "_" + row["reason"]] += 1
                        continue
                    if "exit" not in row:
                        (unresolved if row["reason"] == "unresolved" else cancels)[policy] += 1
                        audits.append(dict(policy=policy, **row))
                        continue
                    ledgers[policy].append(row)
                    if policy in ("activity", "full") and row["id"] not in details:
                        if tape is None:
                            tape = np.load(data / "m2" / f"{day}.npy", allow_pickle=False)
                        details[row["id"]] = detail(day, tape, ev, plan, models["full"], row)
            if day == days[-1] and mode == "main":
                print("Completed quarterly evaluations", flush=True)
    stats = dict(
        days=days,
        scheduled=len(scheduled),
        totals=totals,
        byyear=byyear,
        forecasts=forecasts,
        seconds=seconds,
        allseconds=allseconds,
        study=study,
        cancels=cancels,
        unresolved=unresolved,
        features=len(models["full"]["features"]),
        first=next(d for d in scheduled if (events / "main" / (d + ".json.gz")).exists()),
        last=scheduled[-1],
    )
    save(dst / "stats.json", stats)
    save(dst / "ledgers.json.gz", ledgers)
    save(dst / "detail.json.gz", details)
    save(dst / "audit.json", audits)
    save(dst / "seconds.json", activityseconds)
    for policy, rows in ledgers.items():
        print(
            policy, len(rows), round(sum(r["net"] for r in rows), 2), unresolved[policy], flush=True
        )
    columns = [
        "policy",
        "id",
        "date",
        "s",
        "side",
        "family",
        "level",
        "price",
        "plan",
        "mark",
        "entry_s",
        "entry",
        "target",
        "stop",
        "horizon",
        "exit_s",
        "exit",
        "reason",
        "hold_s",
        "gross",
        "cost",
        "net",
        "mfe_pts",
        "mae_pts",
        "forecast",
        "rank",
        "threshold",
    ]
    with (dst / "trades.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for policy, rows in ledgers.items():
            w.writerows(dict(r, policy=policy) for r in rows)


def save(path, obj):
    plain = json.dumps(obj, allow_nan=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(plain, mtime=0) if path.suffix == ".gz" else plain)


def read_json(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


if __name__ == "__main__":
    evaluate()
