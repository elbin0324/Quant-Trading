"""Export trusted local Model 6 fits and verify every calibrated contact offline."""

import json
import sys

import numpy as np

from quant import m6_predict as portable
from quant.m6_learn import RAW
from quant.m6_panel import OUT, read
from quant.m6_train import EV, KEY, PLANS, inputs, load

DEST = OUT / "portable"


def _tree(estimator):
    tree = estimator.tree_
    nodes = []
    for j in range(tree.node_count):
        if tree.children_left[j] == -1:
            nodes.append([-1, *tree.value[j, :, 0].tolist()])
        else:
            nodes.append(
                [
                    int(tree.feature[j]),
                    float(tree.threshold[j]),
                    int(tree.children_left[j]),
                    int(tree.children_right[j]),
                ]
            )
    return nodes


def convert(model, calibration, sessions):
    groups = []
    for g in model["groups"]:
        groups.append(
            dict(
                indices=g["indices"],
                mean=g["mean"].tolist(),
                scale=g["scale"].tolist(),
                center=g["center"].tolist(),
                base=g["base"].tolist(),
                coef=g["coef"].T.tolist(),
                trees=[_tree(t) for t in g["trees"].estimators_],
            )
        )
    obj = dict(
        schema=portable.SCHEMA,
        asof=model["asof"],
        trained_through=model["trained_through"],
        sessions=sorted(set(sessions)),
        features=model["features"],
        plans=list(PLANS),
        calibration=calibration,
        groups=groups,
    )
    portable.validate(obj, model["asof"])
    return obj


def _write(name, obj):
    path = DEST / f"{name}.json"
    encoded = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
    if path.exists():
        if path.read_bytes() != encoded:
            raise ValueError(f"Existing export differs at {path}")
    else:
        path.write_bytes(encoded)
    return portable.read(path)


def verify(model, x, saved):
    """Exercise the public scalar kernel on every archived feature vector."""
    if (
        not x[KEY].equals(saved[KEY])
        or not saved["asof"].eq(model["asof"]).all()
        or set(model["sessions"]) != set(x.date)
    ):
        raise ValueError("Prediction keys or cutoff mismatch")
    data = x[model["features"]].to_numpy(float).tolist()
    actual = np.asarray([portable.evaluate(model, row) for row in data])
    expected = saved[RAW + EV].to_numpy(float).reshape(actual.shape)
    errors = np.abs(actual - expected)
    if not np.isfinite(errors).all() or errors.max() > portable.TOL:
        raise ValueError(f"Score mismatch {errors.max()}")
    choices = [portable.decision(row.tolist()) for row in actual[:, 3]]
    for row, pair in zip(expected[:, 3], choices, strict=True):
        best = PLANS[int(row.argmax())]
        if pair != (best, best if row.max() > 0 else "cash"):
            raise ValueError("Engine ranking or decision mismatch")
    return errors.max(axis=(0, 2))


def _example(label, best, x, saved):
    idx = x.index[(x.date == best["date"]) & (x.s == best["s"])]
    if len(idx) != 1:
        raise ValueError("Worked contact missing")
    row = x.loc[idx[0]]
    values = saved.loc[idx[0], EV].to_numpy(float)
    if not np.array_equal(values, best["scores"]) or PLANS[values.argmax()] != best["plan"]:
        raise ValueError("Report and saved predictions differ")
    example = dict(
        date=best["date"],
        s=int(best["s"]),
        features={k: float(row[k]) for k in x if k.startswith("x_")},
        expected_scores=dict(zip(PLANS, best["scores"], strict=True)),
    )
    return portable.predict(_write(label + "-example", example), DEST)


def export():
    DEST.mkdir(exist_ok=True)
    samples = {
        k: portable.read(OUT / (k + ".json"))["routing"]["best"] for k in ("development", "final")
    }
    errors, checked, examples = [], {}, {}
    for year in range(2021, 2027):
        x = inputs(read("events", [year]))
        saved = read("pred", [year])
        if not x[KEY].equals(saved[KEY]):
            raise ValueError("Mismatched predictions")
        for month in ("01", "07"):
            q = f"{year}-{month}-01"
            use = saved["asof"] == q
            rows = x.loc[use]
            # load verifies local estimator bytes against the private fit digest.
            model, calibration = load(q)
            if list(rows.columns[len(KEY) :]) != model["features"] or model["asof"] != q:
                raise ValueError("Feature or model mismatch")
            obj = _write(q, convert(model, calibration, rows.date))
            portable.validate(obj, q)
            errors.append(verify(obj, rows, saved.loc[use]))
            checked[q] = len(rows)
            print(q, len(rows), "verified", file=sys.stderr, flush=True)
        if sum(n for q, n in checked.items() if q.startswith(str(year))) != len(x):
            raise ValueError("Missing evaluation rows")
        for label, best in samples.items():
            if best["date"].startswith(str(year)):
                examples[label] = _example(label, best, x, saved)
    if examples.keys() != samples.keys():
        raise ValueError("Incomplete worked examples")
    maximum = np.max(errors, axis=0).tolist()
    return dict(
        rows=sum(checked.values()),
        folds=checked,
        max_error=dict(zip(("mean", "ridge", "trees", "ev"), maximum, strict=True)),
        examples=examples,
    )


if __name__ == "__main__":
    print(json.dumps(export(), allow_nan=False, indent=2))
