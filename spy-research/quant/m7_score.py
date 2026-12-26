"""Explain the frozen Model 7 linear forecasts in dollars, using only Python 3.11+."""

import argparse
import csv
import gzip
import json
from dataclasses import dataclass
from math import fsum, isclose, isfinite
from pathlib import Path

COST = 3.72
YEARS = ("2025", "2026")


@dataclass(frozen=True)
class Term:
    name: str
    value: float
    z: float
    coefficient: float
    dollars: float


@dataclass(frozen=True)
class Forecast:
    intercept: float
    terms: list[Term]
    gross: float
    side: int


def score(model, values, pts, threshold):
    """Attribute signed long gross. Side zero means the offer failed the forecast screen."""
    names = model["columns"]
    if len(names) != len(values) or set(names) != set(values):
        raise ValueError("Predictors differ from fit")
    if not (6 <= pts <= 20 and pts % 0.25 == 0 and 0 <= threshold < float("inf")):
        raise ValueError("Invalid barrier or threshold")
    size = 5 * pts
    terms = []
    for name, mean, scale, coef in zip(
        names, model["mean"], model["scale"], model["coef"], strict=True
    ):
        value = values[name]
        if not all(map(isfinite, (value, mean, scale, coef))) or scale <= 0:
            raise ValueError(f"Invalid input for {name}")
        z = max(-4, min(4, (value - mean) / scale))
        terms.append(Term(name, value, z, coef, size * z * coef))
    intercept = size * model["intercept"]
    gross = fsum([intercept, *(term.dollars for term in terms)])
    if not isfinite(gross):
        raise ValueError("Nonfinite forecast")
    side = 0
    if abs(gross) - COST > threshold:
        side = 1 if gross > 0 else -1
    return Forecast(intercept, terms, gross, side)


def cases(root):
    """First ordinary submission each way and first failed screen in each final year."""
    selected = {}
    for file in ("ledger", "offers"):
        with gzip.open(root / f"{file}.csv.gz", "rt", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                year = row["date"][:4]
                if year not in YEARS:
                    continue
                if file == "ledger":
                    if row["policy"] != "linear" or row["scenario"] != "normal":
                        continue
                    side = int(row["side"])
                    threshold = float(row["threshold"])
                else:
                    side = 0
                    threshold = float(row["linear_limit"])
                    if abs(float(row["linear"])) - COST > threshold:
                        continue
                if (year, side) not in selected:
                    selected[year, side] = dict(
                        date=row["date"],
                        s=int(row["s"]),
                        trigger=int(row["trigger"]),
                        plan=row["plan"],
                        pts=float(row["pts"]),
                        threshold=threshold,
                        linear=float(row["linear"]),
                        side=side,
                    )
    if len(selected) != 3 * len(YEARS):
        raise ValueError("Missing historical examples")
    return sorted(selected.values(), key=lambda r: (r["date"], r["trigger"], r["s"]))


def verify(root, examples):
    fits = {y: json.loads((root / "fits" / f"{y}.json").read_text()) for y in YEARS}
    for row, example in zip(cases(root), examples, strict=True):
        year = row["date"][:4]
        model = fits[year]
        values = example["values"]
        if example != {**row, "values": values} or model["year"] != int(year) or len(values) != 113:
            raise ValueError("Example differs from published history")
        result = score(model["linear"], values, row["pts"], row["threshold"])
        if result.side != row["side"] or not isclose(
            result.gross, row["linear"], rel_tol=0, abs_tol=1e-10
        ):
            raise ValueError(f"Forecast mismatch for {row}")
        yield row, result


def show(row, result, full):
    label = {-1: "SHORT", 0: "CASH", 1: "LONG"}[result.side]
    print(f"\n{row['date']}  {row['plan']}  contact {row['s']}  trigger {row['trigger']}  {label}")
    print(
        f"  Barrier {row['pts']:.2f} points × 5 USD   intercept {result.intercept:+.6f} USD"
        f"   long gross {result.gross:+.6f} USD"
    )
    terms = sorted(result.terms, key=lambda t: -abs(t.dollars))
    n = len(terms) if full else 4
    print(f"  {'Feature':21} {'Value':>12} {'Clipped z':>11} {'Weight':>11} {'Long USD':>11}")
    for t in terms[:n]:
        print(f"  {t.name:21} {t.value:12.5g} {t.z:11.5f} {t.coefficient:11.6f} {t.dollars:+11.6f}")
    if terms[n:]:
        print(f"  Other {len(terms) - n} terms {fsum(t.dollars for t in terms[n:]):+.6f} USD")
    print(
        f"  After {COST:.2f} USD cost   long {result.gross - COST:+.6f}   "
        f"short {-result.gross - COST:+.6f}   threshold {row['threshold']:.6f}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--all", action="store_true", help="print all 113 terms for each example")
    args = parser.parse_args()
    examples = json.loads((args.root / "explanations.json").read_text())
    for row, result in verify(args.root, examples):
        show(row, result, args.all)
