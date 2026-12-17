"""Bind the research decision to the development estimates and exact decision code."""

import hashlib
import json
from pathlib import Path

MODULES = (
    "m4_freeze",
    "m4_account",
    "m4_challenge",
    "m4_context",
    "m4_exits",
    "m4_hypothesis",
    "m4_learner",
    "m4_market",
    "m4_replay",
    "m4_revision",
    "m4_study",
    "m4_touch",
    "m4_train",
    "m3_levels",
    "m3_engine",
    "m3_replay",
    "m2_sim",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def state(folder):
    return dict(
        actions=digest(folder / "actions-2024.csv.gz"),
        source={name: digest(Path(__file__).with_name(name + ".py")) for name in MODULES},
        fits={
            p.name: digest(p) for p in sorted((folder / "fits").glob("*.json")) if p.name < "2025"
        },
    )


def verify(folder, extended=None):
    record = json.loads((folder / "selection.json").read_text())
    frozen = state(folder)
    if len(frozen["fits"]) != 24 or any(record.get(k) != v for k, v in frozen.items()):
        raise ValueError("Historical study or its inputs changed after selection")
    if extended is not None:
        import pandas as pd

        from .m4_study import read

        old = read(2024, folder)
        prefix = extended[extended.date < "2025"]
        pd.testing.assert_frame_equal(old, prefix, check_dtype=False, check_exact=True)
    return record
