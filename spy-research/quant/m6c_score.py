"""Offline trigger scoring for a prepared, historical feature record. No orders."""

import argparse
import json
from datetime import date
from math import floor, fsum, isfinite
from pathlib import Path


def score(model, record):
    day = date.fromisoformat(record["date"])
    year = day.year
    if not model["latest"] < model["cutoff"] == f"{year - 1}-10-01":
        raise ValueError("Use the annual model trained before the calibration quarter")
    trigger, contact = record["trigger"], record["s"]
    if not 0 <= contact <= trigger < 82800 or int(trigger) != trigger or int(contact) != contact:
        raise ValueError("Invalid decision clocks")
    window = int(trigger >= 55800) + int(trigger >= 66600)
    if window != record["window"]:
        raise ValueError("Incorrect trigger window")
    history = record["earlier_peaks"]
    if not 20 <= len(history) <= 63 or any(
        d >= day.isoformat() or d < model["cutoff"] for d in history
    ):
        raise ValueError("Need 20 to 63 earlier window peaks from this model")
    levels = sorted(history.values())
    if not all(map(isfinite, levels)):
        raise ValueError("Invalid peak")
    t = (len(levels) - 1) * 0.25
    i = floor(t)
    limit = max(0.0, levels[i] + (t - i) * (levels[i + 1] - levels[i]))
    values = record["features"]
    if set(values) != set(model["features"]) or not all(map(isfinite, values.values())):
        raise ValueError("Incomplete or invalid feature set")
    z = [
        min(4.0, max(-4.0, (values[k] - center) / scale))
        for k, center, scale in zip(model["features"], model["mean"], model["scale"], strict=True)
    ]
    z.extend([z[a] * z[b] for a, b in model["pairs"]])
    plan = model["plans"][record["plan"]]
    estimate = plan["intercept"] + fsum(a * b for a, b in zip(z, plan["coef"], strict=True))
    pts = record["pts"]
    if not isfinite(estimate) or not 3 <= pts <= 20 or pts % 0.25:
        raise ValueError("Invalid estimate or initial risk")
    gross = estimate * 5 * pts
    result = dict(
        date=str(day),
        plan=record["plan"],
        window=window,
        score=estimate,
        threshold=limit,
        exceeds_threshold=estimate > limit,
        gross_usd=gross,
        net_after_round_trip=gross - 3.72,
        clears_cost=gross > 3.72,
    )
    if "reference" in record:
        for k in ("score", "threshold"):
            x = record["reference"][k]
            if not isfinite(x) or abs(result[k] - x) > 1e-10:
                raise ValueError(f"Unexpected reference {k}")
        result["reference_checked"] = True
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("example", type=Path)
    path = cli.parse_args().example
    record = json.loads(path.read_bytes())
    fit = path.parent / "fits" / (str(date.fromisoformat(record["date"]).year) + ".json")
    print(json.dumps(score(json.loads(fit.read_bytes()), record), indent=2, allow_nan=False))
