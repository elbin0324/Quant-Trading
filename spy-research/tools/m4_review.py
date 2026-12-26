"""Reconcile the interactive review to the ledgers and reproduce post-test diagnostics offline."""

import argparse
import csv
import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import mean

from quant.m4_verify import check, read, verify


def reconcile(folder):
    verify(folder)
    # JSON only. Never execute code from a saved report.
    text = (folder / "report.html").read_text(encoding="utf-8")
    tag = "const report = "
    check(text.count(tag) == 1, "dashboard marker")
    obj, _ = json.JSONDecoder().raw_decode(text, text.index(tag) + len(tag))
    del text
    final = read(folder / "final.json")
    check(obj["stress"] == final["table"] and obj["passed"] == final["passed"], "summary")
    check(obj["chosen"] == final["selection"]["chosen"], "frozen policy")
    check(obj["seconds"] == read(folder / "seconds.json"), "one-second evidence")
    records = {}
    for stage in ("development", "final"):
        with (folder / (stage + ".csv")).open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["reason"] in ("cancel", "unresolved"):
                    continue
                id_ = f"{r['date']}/{int(float(r['s']))}/{r['plan']}"
                key = (r["policy"], id_)
                check(key not in records, "duplicate ledger entry")
                records[key] = r
    seen = set()
    for policy, rows in obj["policies"].items():
        for t in rows:
            id_ = t["id"]
            r = records.pop((policy, id_))
            for k, v in r.items():
                if k == "policy":
                    continue
                if k in ("date", "family", "level", "plan", "reason"):
                    check(t[k] == v, f"{id_} {k}")
                else:
                    check(t[k] == (float(v) if v else None), f"{id_} {k}")
            if policy not in ("blend", "revision", "opening", "raw"):
                continue
            seen.add(id_)
            d = obj["details"][id_]
            check(d["x"]["mem_count"] == len(d["recent"]), f"{id_} visits")
            check(d["approach_s"] < d["touch_s"] < t["s"] < t["entry_s"], f"{id_} chronology")
            check(dict(d["alternatives"])[t["plan"]] == t["net"], f"{id_} alternative")
            trace = dict(d["trace"])
            check(list(trace) == sorted(trace) and len(trace) == len(d["trace"]), "trace order")
            check(trace[t["s"]] == t["mark"] and trace[t["entry_s"]] == t["entry"], "signal")
            if t["reason"] != "target":
                check(trace[t["exit_s"]] == t["exit"], "exit")
            expected = {
                "blend": (t["learned"] + t["analogs"]) / 2,
                "opening": 1.0,
                "raw": t["raw"],
                "revision": t["raw"],
            }
            check(isclose(t["score"], expected[policy], abs_tol=1e-10), f"{id_} score")
    check(not records and seen == set(obj["details"]), "dashboard coverage")
    return obj


def review(obj):
    trades = obj["policies"][obj["chosen"]]
    test = [t for t in trades if t["date"] >= "2025"]
    d = obj["details"]
    print(len(d), "distinct traces matched. Final trades:", len(test))
    print(
        "Average forecasts",
        {k: round(mean(t[k] for t in test), 3) for k in ("learned", "analogs", "score")},
    )
    print(
        "Negative calibrated and positive analog",
        sum(t["learned"] < 0 < t["analogs"] for t in test),
    )
    print("Loss beyond planned risk", sum(t["net"] < -t["risk"] for t in test))
    print("Active dates grouped by fills", dict(Counter(Counter(t["date"] for t in test).values())))
    for k in ("family", "plan"):
        print(k, dict(Counter(t[k] for t in test)))

    def total(rows):
        return sum(round(t["net"] * 100) for t in rows) / 100

    for k in ("cash", "wall_level"):
        part = [t for t in test if d[t["id"]]["x"][k]]
        print(k, len(part), total(part))
    for year in range(2021, 2027):
        rows = [t for t in trades if t["date"].startswith(str(year))]
        for flag in (False, True):
            part = [t for t in rows if bool(d[t["id"]]["recent"]) == flag]
            print(year, "prior probe" if flag else "no prior probe", len(part), total(part))
    for name in ("clock", "runner", "scalp", "structure"):
        pairs = [
            (t, v)
            for t in test
            for k, v in d[t["id"]]["alternatives"]
            if k == name and v is not None
        ]
        print(
            name,
            len(pairs),
            "chosen",
            total(t for t, v in pairs),
            "alternative",
            sum(round(v * 100) for t, v in pairs) / 100,
        )
    months = sorted(set(t["date"][:7] for t in test))
    print("Months", {m: total(t for t in test if t["date"][:7] == m) for m in months})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=Path("artifacts/model4"))
    review(reconcile(cli.parse_args().folder))
