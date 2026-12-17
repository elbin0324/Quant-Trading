"""Run staged Model 2 research on chronological candidate files."""

import argparse
import json
from collections import Counter
from pathlib import Path

from .m2_eval import NAMES, closed, compare, forecast, print_rows
from .m2_paths import paired

BASE = ("First setups", "first", {})
MODELS = ["linear", "blend", "two"]


def plans(variants):
    return (
        [BASE]
        + [(NAMES[v], v, {}) for v in variants]
        + [(NAMES[v] + " • rank only", v, dict(rank_only=True)) for v in variants]
    )


ACTIVE = {
    "linear": ("linear", {"rank_only": True}),
    "blend": ("blend", {"rank_only": True}),
    "two": ("two", {"rank_only": True}),
    "activity": ("two", {"activity": True}),
}


def active_name(k):
    return "Activity control" if k == "activity" else NAMES[k] + " • rank only"


def choose(valid, keys, activity=False):
    metrics = {}
    for i, k in enumerate(keys):
        pair = [v[0] for v in valid[2 * i : 2 * i + 2]]
        qualified = all(
            x["trades"] >= x["days"] and x["typical"] >= 1 and not x["unresolved"] for x in pair
        )
        if not activity or qualified:
            metrics[k] = sum(round(x["net"] * 100) for x in pair) / (200 * pair[0]["days"])
    return metrics, max(metrics, key=metrics.get) if metrics else "activity"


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


def research(cache, through, out, tape=Path("data/m2")):
    days, rows = paired(cache, through, tape)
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

    dev = compare(
        days,
        rows,
        2022,
        2023,
        "Development",
        plans(MODELS) + [("Activity control", "two", {"activity": True})],
    )
    print_rows(dev)
    save("development.json", [{**r, "groups": diagnostics(t)} for r, _, t in dev])
    save("models.json", models)
    save(
        "paths.json",
        {
            str(y): {
                label: dict(
                    Counter(
                        (r if label == "bracket" else r[label])["reason"]
                        for r in rows
                        if r["date"].startswith(str(y))
                    )
                )
                for label in ("bracket", "follow", "fade")
            }
            for y in range(2020, through + 1)
        },
    )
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
    activity = compare(
        days,
        rows,
        2024,
        2024,
        "Validation",
        [
            (active_name(k) + label, v, opts | extra)
            for k, (v, opts) in ACTIVE.items()
            for label, extra in [("", {}), (" • stress", {"extra": 2.50})]
        ],
    )
    print_rows(valid + activity)
    save("validation.json", [{**r, "groups": diagnostics(t)} for r, _, t in valid + activity])
    selection, winner = choose(valid, MODELS)
    eligible, study = choose(activity, ACTIVE, True)
    save(
        "selection.json", dict(scores=selection, winner=winner, active_scores=eligible, study=study)
    )
    print("Selected", winner, selection, study, eligible, flush=True)
    if through == 2026:
        from .m2_release import release

        release(
            out,
            days,
            rows,
            models,
            winner,
            dev,
            valid + activity,
            BASE,
            tape,
            study,
            ACTIVE,
            active_name,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--through", type=int, choices=[2023, 2024, 2026], default=2023)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tape", type=Path, default=Path("data/m2"))
    args = parser.parse_args()
    research(args.cache, args.through, args.out, args.tape)
