"""Fit all prespecified quarterly models and export parameters in plain JSON."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

from .m2_sim import sessions
from .m3_engine import features
from .m3_fit import VARIANTS, fit_range


def quarter(day):
    month = 1 + 3 * ((int(day[5:7]) - 1) // 3)
    return f"{day[:4]}-{month:02d}-01"


def load(folder, day):
    obj = json.loads(gzip.decompress((folder / f"{day}.json.gz").read_bytes()))
    if obj["date"] != day:
        raise ValueError("Wrong trading day")
    return obj


def training(folder, calendar, last):
    rows = []
    for day in calendar:
        if day >= last or not (folder / f"{day}.json.gz").exists():
            continue
        events = load(folder, day)["events"]
        for e in events:
            for plan in e["plans"]:
                f = plan["normal"]
                if f["reason"] != "unresolved":
                    rows.append(
                        dict(
                            date=day,
                            s=e["s"],
                            family=e["family"],
                            risk=plan["risk"],
                            x=features(e, plan),
                            gross=f["gross"],
                            cost=f["cost"],
                        )
                    )
    return rows


def run(folder, dst):
    days = sessions()
    asofs = sorted({quarter(d) for d in days if d >= "2021"})
    start = monotonic()
    rows = training(folder, days, asofs[-1])
    print(
        len(rows),
        "training actions",
        len(rows[0]["x"]),
        "predictors",
        round(monotonic() - start, 2),
        flush=True,
    )
    dst.mkdir(parents=True, exist_ok=True)
    # Export after each comparison so a partial calculation remains inspectable.
    for variant in VARIANTS:
        models = fit_range(rows, days, asofs, variants=[variant])
        for q, block in models.items():
            model = block[variant]
            if model["trained_through"] >= q:
                raise ValueError("Non-causal fit")
            (dst / f"{q}-{variant}.json").write_text(
                json.dumps(model, allow_nan=False, separators=(",", ":"))
            )
        print(variant, round(monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, default=Path("artifacts/m3events/main"))
    parser.add_argument("--dst", type=Path, default=Path("artifacts/model3/fits"))
    args = parser.parse_args()
    run(args.events, args.dst)
