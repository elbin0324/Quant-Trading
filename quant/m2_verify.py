"""Check the published S&P 500 futures research without external packages or raw history."""

import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from math import isclose
from pathlib import Path

from . import m2_fit, m2_twoside


def hashes(folder):
    return {
        f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(folder.rglob("*"))
        if f.is_file() and f.name != "sha256.json"
    }


def check(condition, where):
    if not condition:
        raise ValueError(f"Failed verification at {where}")


def same(a, b):
    if type(a) is float and type(b) is float:
        return isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)
    return a == b


def audit(ledger, summary):
    completed = defaultdict(list)
    attempts = Counter()
    dates = defaultdict(list)
    for row in ledger:
        i = int(row["experiment"])
        date = row["date"]
        check(0 <= i < len(summary) and summary[i]["name"] == row["strategy"], "strategy identity")
        key = i, date
        attempts[key] += 1
        check(attempts[key] <= 5, "attempt cap")
        if row["reason"] in {"unresolved", "cancel"}:
            continue
        side = int(row["side"])
        gross = (Decimal(row["exit"]) - Decimal(row["entry"])) * 5 * side
        cost = Decimal(row["cost"])
        check(side in (-1, 1) and cost in {Decimal("3.72"), Decimal("6.22")}, "side or cost")
        check(
            gross == Decimal(row["gross"]) and gross - cost == Decimal(row["net"]),
            "trade arithmetic",
        )
        check(int(row["s"]) + 6 <= int(row["entry_s"]) < int(row["exit_s"]), "fill order")
        previous = dates[key]
        if previous:
            check(int(previous[-1]["exit_s"]) + 600 <= int(row["s"]), "cooldown")
        check(len(previous) < 3 and sum(Decimal(t["net"]) for t in previous) > -100, "day limits")
        previous.append(row)
        completed[i].append(gross - cost)
    for i, item in enumerate(summary):
        check(
            len(completed[i]) == item["trades"] and sum(completed[i]) == Decimal(str(item["net"])),
            item["name"],
        )


def verify(folder):
    def read(f):
        return json.loads((folder / f).read_text())

    check(hashes(folder) == read("sha256.json"), "file integrity")
    models = read("models.json")
    for name, model in models.items():
        check(
            model == read(f"models/{name}.json") and model["asof"] < str(model["year"]), "fit date"
        )
    count = 0
    days = Counter()
    last = None
    with gzip.open(folder / "signals.jsonl.gz", "rt") as f:
        for line in f:
            row = json.loads(line)
            day = row["date"]
            key = day, row["s"]
            check(last is None or last < key, "candidate order")
            last = key
            days[day] += 1
            check(
                set(row["scores"]) == ({"linear", "blend", "two"} if day >= "2022" else set()),
                "model coverage",
            )
            for name, stored in row["scores"].items():
                model = models[f"{name}-{day[:4]}"]
                algo = m2_twoside if name == "two" else m2_fit
                risk = row["follow"]["risk"] if name == "two" else row["risk"]
                got = algo.score(model, row["features"], risk)
                check(
                    got.keys() == stored.keys() and all(same(v, stored[k]) for k, v in got.items()),
                    key,
                )
                count += 1
    with (folder / "calendar.csv").open(newline="") as f:
        calendar = {r["date"]: int(r["candidates"]) for r in csv.DictReader(f)}
        check(days == Counter(calendar), "daily count")
    stats = read("results.json")
    with (folder / "experiments.csv").open(newline="") as f:
        audit(csv.DictReader(f), stats["portfolios"])
    return f"Verified {len(models)} models, {sum(days.values()):,} setups, {count:,} forecasts and {len(stats['portfolios'])} portfolio summaries."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(verify(parser.parse_args().folder))
