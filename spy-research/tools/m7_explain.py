"""Extract worked examples from the private annual panels without refitting."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m7_learn import linear_features
from quant.m7_score import cases, verify
from tools.m7_panel import OUT, load


def build():
    examples = cases(OUT)
    keys = ["date", "s", "plan", "trigger"]
    panel = load([2025, 2026])
    matched = pd.DataFrame(examples)[keys].merge(panel, how="left", on=keys, validate="one_to_one")
    values = linear_features(matched).to_dict("records")
    for example, pts, features in zip(examples, matched.z_pts, values, strict=True):
        if pts != example["pts"]:
            raise ValueError("Panel barrier differs from replay")
        example["values"] = features
    for row, result in verify(OUT, examples):
        print(row["date"], row["trigger"], result.side, result.gross, row["linear"])
    return examples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    path.write_text(json.dumps(build(), indent=2, allow_nan=False) + "\n")
