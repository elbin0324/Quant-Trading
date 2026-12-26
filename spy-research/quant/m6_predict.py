"""Replay one Model 6 contact from portable JSON with the Python standard library."""

import argparse
import json
from array import array
from datetime import date
from math import fsum, isfinite
from pathlib import Path

PLANS = ("touch", "delay", "reject", "sweep", "break", "retest")
SCHEMA = "m6-net-1"
TOL = 1e-10


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def read(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=_unique)


def cutoff(day):
    if (
        not isinstance(day, str)
        or date.fromisoformat(day).isoformat() != day
        or not "2021-01-01" <= day <= "2026-12-11"
    ):
        raise ValueError("Expected an archived session date between 2021-01-01 and 2026-12-11")
    return day[:4] + ("-01-01" if day[5:7] < "07" else "-07-01")


def _numbers(seq, size):
    if len(seq) != size or any(type(v) not in (int, float) or not isfinite(v) for v in seq):
        raise ValueError(f"Expected {size} finite numbers")


def _tree(nodes, width, outputs):
    if not nodes:
        raise ValueError("Empty tree")
    for i, row in enumerate(nodes):
        if row[0] == -1:
            _numbers(row[1:], outputs)
        else:
            feature, threshold, left, right = row
            if (
                type(feature) is not int
                or not 0 <= feature < width
                or not isfinite(threshold)
                or any(type(j) is not int or not i < j < len(nodes) for j in (left, right))
            ):
                raise ValueError("Invalid tree branch")


def validate(model, q):
    """Verify chronology, dimensions and branch bounds before traversing a model."""
    features = model["features"]
    cal = model["calibration"]
    if (
        model["schema"] != SCHEMA
        or tuple(model["plans"]) != PLANS
        or model["asof"] != q
        or model["trained_through"] >= q
        or not cal
        or cal["asof"] != q
        or cal["trained_through"] >= q
        or set(cal["plans"]) != set(PLANS)
        or not features
        or sorted(set(features)) != features
        or not all(k.startswith("x_") for k in features)
        or not model["sessions"]
        or any(cutoff(day) != q for day in model["sessions"])
    ):
        raise ValueError("Model unavailable or incompatible with requested half-year")
    for spec in cal["plans"].values():
        beta = spec["beta"]
        _numbers(beta, 2)
        if min(beta) < 0 or sum(beta) > 1 or spec["trained_through"] >= q:
            raise ValueError("Invalid calibration")
    seen = []
    for g in model["groups"]:
        ix = g["indices"]
        seen.extend(ix)
        if not ix or not g["trees"] or len(g["coef"]) != len(ix):
            raise ValueError("Missing model parameters")
        _numbers(g["base"], len(ix))
        for row in (g["mean"], g["scale"], g["center"], *g["coef"]):
            _numbers(row, len(features))
        if min(g["scale"]) <= 0:
            raise ValueError("Invalid scaling")
        for tree in g["trees"]:
            _tree(tree, len(features), len(ix))
    if sorted(seen) != list(range(len(PLANS))):
        raise ValueError("Missing or duplicate plan")


def evaluate(model, values):
    """Score an ordered feature vector with validated parameters. No market paths."""
    base, linear, forest, net = [[0.0] * len(PLANS) for _ in range(4)]
    for g in model["groups"]:
        z = [
            min(4.0, max(-4.0, (v - m) / sd)) - c
            for v, m, sd, c in zip(values, g["mean"], g["scale"], g["center"], strict=True)
        ]
        # sklearn trees compare float32 predictors with double-precision splits.
        x = array("f", z)
        ix = g["indices"]
        for nodes in g["trees"]:
            row = nodes[0]
            while row[0] != -1:
                row = nodes[row[2] if x[row[0]] <= row[1] else row[3]]
            for k, j in enumerate(ix):
                forest[j] += row[k + 1]
        for k, j in enumerate(ix):
            base[j] = g["base"][k]
            linear[j] = base[j] + fsum(a * b for a, b in zip(z, g["coef"][k], strict=True))
            forest[j] /= len(g["trees"])
            a, b = model["calibration"]["plans"][PLANS[j]]["beta"]
            net[j] = base[j] + a * (linear[j] - base[j]) + b * (forest[j] - base[j])
    return base, linear, forest, net


def decision(scores):
    """Earliest plan in table order wins a positive tie. Cash wins at zero."""
    j = scores.index(max(scores))
    return PLANS[j], PLANS[j] if scores[j] > 0 else "cash"


def predict(record, folder):
    day, second = record["date"], record["s"]
    q = cutoff(day)
    if type(second) is not int or not 0 <= second < 82800:
        raise ValueError("Invalid session second")
    model = read(Path(folder) / f"{q}.json")
    validate(model, q)
    if day not in model["sessions"]:
        raise ValueError("No archived contacts on this date")
    features = record["features"]
    if not isinstance(features, dict) or set(features) != set(model["features"]):
        raise ValueError("Expected the exact contact feature names in the model")
    x = [features[k] for k in model["features"]]
    _numbers(x, len(model["features"]))
    scores = evaluate(model, x)[-1]
    _numbers(scores, len(PLANS))
    best, action = decision(scores)
    result = dict(
        date=day,
        s=second,
        asof=q,
        trained_through=model["trained_through"],
        scores=dict(zip(PLANS, scores, strict=True)),
        best_plan=best,
        decision=action,
    )
    if "expected_scores" in record:
        expected = record["expected_scores"]
        if not isinstance(expected, dict) or set(expected) != set(PLANS):
            raise ValueError("Expected one reference score per plan")
        _numbers(expected.values(), len(PLANS))
        if any(abs(expected[p] - v) > TOL for p, v in result["scores"].items()):
            raise ValueError("Replayed scores differ from reference")
        result["reference_checked"] = True
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("contact", type=Path)
    cli.add_argument("--models", type=Path, help="Model directory (default: beside the contact)")
    args = cli.parse_args()
    try:
        prediction = predict(read(args.contact), args.models or args.contact.parent)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        AttributeError,
    ) as err:
        cli.error(str(err))
    print(json.dumps(prediction, indent=2, allow_nan=False))
