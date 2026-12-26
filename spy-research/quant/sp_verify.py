"""Verify a packaged SPY study without market data or optional packages."""

import argparse
import csv
import gzip
import json
from math import fsum, isclose
from pathlib import Path

from .output import digest


def check(condition, label):
    if not condition:
        raise ValueError(f"Failed reconciliation of {label}")


def close(a, b):
    return isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-8)


def validate(out):
    def read(name):
        return json.loads((out / name).read_text(encoding="utf-8"))

    def rows(name):
        with (out / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    for name, sha in read("sha256.json").items():
        check(Path(name).name == name and digest(out / name) == sha, name)
    results = read("results.json")
    primary = rows("trades.csv")
    check(len(primary) == results["stats"]["n_trades"], "primary count")
    check(close(fsum(float(t["net"]) for t in primary), results["stats"]["net"]), "primary net")
    check(close(fsum(results["daily"].values()), results["stats"]["net"]), "primary daily series")
    for study, prefix, header, ledger_name in (
        ("gamma", "", ["price_bp", "oi_bp", "gamma_bp", "scenario_bp"], "gamma-trades.csv"),
        (
            "seconds",
            "seconds-",
            ["levels_bp", "futures_bp", "oi_bp", "gamma_bp"],
            "seconds-trades.csv",
        ),
    ):
        stats = results[study]
        models = stats["models"]
        ledger = rows(ledger_name)
        selected = {}
        for i, model in enumerate(models):
            subset = [t for t in ledger if t["model"] == model["name"]]
            check(len(subset) == model["trades"], "trade count")
            for field in ("net", "gross"):
                check(
                    close(fsum(float(t[field]) for t in subset), model[field]), f"{study} {field}"
                )
            for t in subset:
                check(
                    close(float(t["gross"]) - float(t["impact"]) - float(t["fees"]), t["net"]),
                    "fill fees",
                )
                k = (t["date"], t["time"], i)
                check(k not in selected, "duplicate decision")
                selected[k] = float(t["forecast_bp"])
        squared = [0.0] * 4
        actual_count = 0
        count = 0
        with gzip.open(out / (prefix + "predictions.csv.gz"), "rt", newline="") as f:
            for r in csv.DictReader(f):
                count += 1
                present = bool(r["realized_bp"])
                actual_count += int(present)
                for i, col in enumerate(header):
                    forecast = float(r[col])
                    value = selected.pop((r["date"], r["time_et"], i), None)
                    if value is not None:
                        check(close(forecast, value), f"{study} trade forecast")
                    if present:
                        squared[i] += (float(r["realized_bp"]) - forecast) ** 2
        check(not selected, "unmatched signals")
        check(
            count == stats["decisions"]
            and count - actual_count == stats.get("missing_outcomes", 0),
            "coverage",
        )
        for s, model in zip(squared, models, strict=True):
            check(close((s / actual_count) ** 0.5, model["rmse"]), f"{study} prediction errors")
    seconds = results["seconds"]
    check(
        close(fsum(seconds["daily"].values()), seconds["models"][-1]["net"]), "seconds daily series"
    )
    effects = rows("seconds-explanations.csv")
    check(len(effects) == seconds["models"][-1]["trades"], "explanation count")
    for t in effects:
        check(
            close(
                fsum(
                    float(t[k + "_bp"]) for k in ("intercept", "levels", "futures", "oi", "gamma")
                ),
                t["forecast_bp"],
            ),
            "forecast contributions",
        )
    return sum(results[k]["decisions"] for k in ("gamma", "seconds"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    count = validate(args.path)
    print(f"Verified file hashes, ledgers, contributions and {count:,} decision times.")


if __name__ == "__main__":
    main()
