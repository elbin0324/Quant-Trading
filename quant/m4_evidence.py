"""Render the locked Model 4 experiment. No model or signal selection occurs here."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import m4_challenge, m4_learner
from .m2_sim import sessions
from .m4_account import fills, simulate
from .m4_replay import DATA, DEST, days_from, encode, panel, read_day
from .m4_revision import add
from .m4_study import dump, forecasts, read

REPLAY = {"blend", "revision", "raw", "opening"}


def get(path):
    return json.loads(path.read_text())


def seconds(chosen):
    days = days_from(DATA, True)
    a, coverage = panel(days, "seconds")
    when = days[-1][:4] + "-01-01"
    if not all(when <= d < when[:4] + "-07" for d in days):
        raise ValueError("The second check needs the appropriate half-year model")
    q = DEST / "fits"
    learned = m4_learner.score_many(get(q / f"{when}-learned.json"), a)
    a["learned"] = learned.score
    a["raw"] = learned.raw
    a["analogs"] = m4_challenge.score_many(get(q / f"{when}-analogs.json"), a).score
    a["chart"] = m4_learner.score_many(get(q / f"{when}-chart.json"), a).score
    result = {}
    for key, signal in forecasts(add(a)).items():
        rows = simulate(a, signal)
        closed = fills(rows)
        joint = a.loc[closed.index]
        match = joint[joint.mes_reason.isin(["stop", "target", "time", "gap"])]
        result[key] = dict(
            fills=len(match),
            es_net=round(float(match.net.sum()), 2),
            mes_net=round(float(match.mes_net.sum()), 2),
            attempted=len(rows),
            es_complete=len(closed),
            signal_dates=int(match.date.nunique()),
            unresolved=int((rows.reason == "unresolved").sum()),
        )
    stats = dict(
        sessions=len(days),
        samples=coverage["samples"],
        paired=coverage["paired"],
        **result[chosen],
        opening=result["opening"],
        comparisons=result,
    )
    dump(DEST / "seconds.json", stats)
    return stats


def pack(frame, ledgers, selected):
    needed = defaultdict(dict)
    policies = {k: [] for k in selected}
    replay = REPLAY | {selected[0]}
    for r in fills(ledgers).to_dict("records"):
        policy = r.pop("policy")
        day = r["date"]
        s = int(r["s"])
        key = (day, s, r["plan"])
        code = "/".join(map(str, key))
        item = dict(id=code, **r)
        if pd.isna(r["target"]):
            item["target"] = None
        if policy in replay:
            item.update({k: float(frame.at[key, k]) for k in ("learned", "analogs", "raw")})
            needed[day].setdefault((s, r["plan"]), []).append(item)
        policies[policy].append(item)
    details = {}
    for day, signals in sorted(needed.items()):
        a = np.load(DATA / "m2" / f"{day}.npy", allow_pickle=False)
        source = {e["s"]: e for e in read_day(day)["events"]}
        for (s, name), items in signals.items():
            e = source[s]
            record = e["actions"][name]
            d = e["detail"]
            mid = int(d["approach_s"])
            start = min(s - 180, mid - 30)
            end = record["exit_s"] + 60
            # Keep every sample around the interaction, entry and exit.
            ts = a[:, 0]
            left, right = ts.searchsorted([start, end + 1])
            indexes = np.arange(left, right)
            if len(indexes) > 480:
                pick = (
                    (ts[indexes] <= s + 90)
                    | (ts[indexes] >= record["exit_s"] - 60)
                    | (indexes % 6 == 0)
                )
                indexes = indexes[pick]
            trace = [[int(a[i, 0]), float(a[i, 1])] for i in indexes]
            for item in items:
                if item["net"] != record["net"] or item["s"] != e["s"]:
                    raise ValueError("Ledger does not match event outcomes")
                for field in ("stop_at_exit", "stop_trigger_s", "mae_pts", "mfe_pts"):
                    item[field] = record[field]
            alternatives = [
                [k, v.get("net")] for k, v in e["actions"].items() if v.get("exit") is not None
            ]
            details[items[0]["id"]] = dict(
                **d,
                trace=trace,
                thinned=bool(right - left > 480),
                alternatives=alternatives,
                x={k: round(float(v), 6) for k, v in e["x"].items()},
            )
    return policies, details


def data():
    test = get(DEST / "final.json")
    chosen = test["selection"]["chosen"]
    base = read(2026)
    cols = ["date", "s", "plan", "learned", "raw", "analogs"]
    frame = base[cols].set_index(["date", "s", "plan"]).sort_index()
    del base
    ledgers = pd.concat(
        [
            pd.read_csv(DEST / f"{phase}.csv", float_precision="round_trip")
            for phase in ("development", "final")
        ],
        ignore_index=True,
    )
    policies, details = pack(frame, ledgers, list(test["table"]))
    clock = sessions()
    study = get(DEST / "coverage-2026.json")
    c = study["counts"]
    coverage = dict(
        observed=c["days"],
        scheduled=len(clock),
        features=study["features"],
        **{k: c[k] for k in ("samples", "opportunities", "actions", "flow", "walls", "news")},
    )
    return dict(
        chosen=chosen,
        passed=test["passed"],
        qualified=test["selection"]["qualified"],
        coverage=coverage,
        days=[d for d in clock if d >= "2021"],
        policies=policies,
        details=details,
        seconds=seconds(chosen),
        stress=test["table"],
        hurdles=test["hurdles"],
    )


def seal():
    digest = {
        p.relative_to(DEST).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(DEST.rglob("*"))
        if p.is_file() and p.name != "sha256.json" and not p.name.startswith("actions-")
    }
    dump(DEST / "sha256.json", digest)


def render(payload):
    page = Path(__file__).with_name("m4_report.html").read_text()
    if page.count("__M4_JSON__") != 1:
        raise ValueError("Expected a single report placeholder")
    text = json.dumps(payload, allow_nan=False, default=encode, separators=(",", ":"))
    (DEST / "report.html").write_text(page.replace("__M4_JSON__", text.replace("<", r"\u003c")))
    print("Included", len(payload["details"]), "distinct trade examples.")
    seal()


if __name__ == "__main__":
    render(data())
