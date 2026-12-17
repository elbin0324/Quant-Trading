"""Run staged Model 2 research on chronological candidate files."""

import argparse
import json
from collections import Counter
from pathlib import Path

from .m2_batch import load
from .m2_eval import NAMES, closed, compare, forecast, print_rows

BASE = ("First setups", "first", {})
MODELS = ["linear", "blend"]


def plans(variants):
    return (
        [BASE]
        + [(NAMES[v], v, {}) for v in variants]
        + [(NAMES[v] + " • rank only", v, dict(rank_only=True)) for v in variants]
    )


def diagnostics(ledger):
    result = {}
    for key in ["kind", "source", "clock", "exit", "year"]:
        groups = {}
        for t in closed(ledger):
            label = {
                "clock": "cash" if 55800 <= t["s"] < 79200 else "overnight",
                "year": t["date"][:4],
                "exit": t["reason"],
            }.get(key, t.get(key))
            item = groups.setdefault(label, dict(count=0, gross=0, net=0, predicted=0))
            item["count"] += 1
            for k in ("gross", "net", "predicted"):
                item[k] = round(item[k] + ((t["expected"] or 0) if k == "predicted" else t[k]), 3)
        result[key] = groups
    return result


def research(cache, through, out):
    days, rows = load(cache, through)
    out.mkdir(exist_ok=False, parents=True)
    print(f"{len(days)} days, {len(rows):,} signals", Counter(r["kind"] for r in rows), flush=True)
    models = {}
    for year in range(2022, through + 1):
        for name in MODELS:
            model = forecast(days, rows, year, name)
            models[f"{name}-{year}"] = model
            print(
                name,
                year,
                model["n_train"],
                round(model["cal_slope"], 3),
                round(model["threshold"], 4),
                flush=True,
            )

    def save(name, obj):
        (out / name).write_text(json.dumps(obj, allow_nan=False, indent=2) + "\n")

    dev = compare(days, rows, 2022, 2023, "Development", plans(MODELS))
    print_rows(dev)
    save("development.json", [{**r, "groups": diagnostics(t)} for r, _, t in dev])
    save("models.json", models)
    if through == 2023:
        return
    valid = compare(
        days,
        rows,
        2024,
        2024,
        "Validation",
        [
            (NAMES[v] + label, v, opts)
            for v in MODELS
            for label, opts in [("", {}), (" • friction", {"extra": 2.5})]
        ],
    )
    print_rows(valid)
    save("validation.json", [{**r, "groups": diagnostics(t)} for r, _, t in valid])
    selection = {
        v: round(sum(r[0]["net"] for r in valid[2 * i : 2 * i + 2]) / 2, 2)
        for i, v in enumerate(MODELS)
    }
    winner = max(selection, key=selection.get)
    save("selection.json", dict(scores=selection, winner=winner))
    print("Selected", winner, selection, flush=True)
    if through == 2026:
        from .m2_release import release

        release(out, days, rows, models, winner, dev, valid, BASE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--through", type=int, choices=[2023, 2024, 2026], default=2023)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    research(args.cache, args.through, args.out)
