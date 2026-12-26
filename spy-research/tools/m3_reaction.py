"""Forecast the next eligible offer after an anticipate signal. See docs/m3-reaction.md."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from quant.m2_sim import sessions
from quant.m3_train import load

LABELS = ("reject", "break", "neither")
TIMING = {"mem_count", "mem_age", "mem_same", "mem_latest_same"}
COMPARISONS = (
    ("full", "count_only"),
    ("full", "no_memory"),
    ("count_only", "no_memory"),
    ("timing", "count_only"),
    ("path", "timing"),
    ("full", "path"),
)


def episodes(events):
    """One session, in engine order. Later offers supply labels only."""
    offers = {}
    first = {}
    previous = -1
    for e in events:
        start = e["detail"]["current"]["s"]
        if e["s"] <= previous or start > e["s"]:
            raise ValueError("Invalid event order")
        previous = e["s"]
        family = e["family"]
        if family == "anticipate":
            if start in offers or e["detail"]["current"]["touched"]:
                raise ValueError("Expected one pre-touch offer per approach")
            offers[start] = e["x"]
        elif start in offers and family in ("reject", "break"):
            first.setdefault(start, family)
    for start, x in offers.items():
        yield x, first.get(start, "neither")


def sample(folder):
    counts = Counter()
    months, values, labels = [], [], []
    names = None
    for day in sessions():
        if not (folder / f"{day}.json.gz").exists():
            continue
        obj = load(folder, day)
        if day >= "2021":
            counts["sessions"] += 1
            for family in ("anticipate", "reject", "break"):
                counts[family + "_triggers"] += obj["stats"].get("trigger_" + family, 0)
            counts.update(e["family"] for e in obj["events"])
        for x, label in episodes(obj["events"]):
            if names is None:
                names = sorted(x)
            if len(x) != len(names):
                raise ValueError("Feature schema changed")
            months.append(day[:7])
            values.append([x[k] for k in names])
            labels.append(LABELS.index(label))
    if not values or not np.isfinite(values).all():
        raise ValueError("Expected a nonempty cache with finite inputs")
    print("Evaluation archive", dict(counts))
    return names, np.array(months), np.array(values), np.array(labels)


def forecast(names, years, x, y):
    base = {k for k in names if not k.startswith("mem_")}
    fields = {
        "no_memory": base,
        "count_only": base | {"mem_count"},
        "timing": base | TIMING,
        "path": {k for k in names if k != "mem_vix" and not k.startswith("mem_vol_")},
        "full": set(names),
    }
    result = {key: np.full((len(y), 3), np.nan) for key in ("rates", *fields)}
    for year in range(2021, 2027):
        train, test = years < year, years == year
        if not test.any() or len(np.unique(y[train])) != 3:
            raise ValueError(f"Insufficient data for {year}")
        result["rates"][test] = np.bincount(y[train]) / train.sum()
        scaler = StandardScaler().fit(x[train])
        z_train = scaler.transform(x[train]).clip(-4, 4)
        z_test = scaler.transform(x[test]).clip(-4, 4)
        for key, keep in fields.items():
            cols = [k in keep for k in names]
            model = LogisticRegression(C=0.01, solver="lbfgs", max_iter=500, tol=1e-7)
            model.fit(z_train[:, cols], y[train])
            result[key][test] = model.predict_proba(z_test[:, cols])
    return result


def losses(p, y):
    errors = (p - np.eye(3)[y]) ** 2
    log_loss = -np.log(p[np.arange(len(y)), y].clip(1e-15, 1))
    return np.column_stack((errors.sum(axis=1), log_loss, errors[:, 0]))


def report(months, y, predictions):
    """Keep all models paired and weight each forecast equally, including in resamples."""
    scores = {key: losses(p, y) for key, p in predictions.items()}
    print("Observed", LABELS, np.bincount(y), np.bincount(y) / len(y))
    print("Model / Brier, log loss, reject Brier / mean probabilities")
    for key, p in predictions.items():
        print(key, scores[key].mean(axis=0), p.mean(axis=0))
    _, index = np.unique(months, return_inverse=True)
    counts = np.bincount(index)
    print(len(counts), "months. Differences / 95% paired month intervals")
    draws = np.random.default_rng(3107).integers(len(counts), size=(4000, len(counts)))
    n = counts[draws].sum(axis=1)
    for a, b in COMPARISONS:
        delta = scores[a] - scores[b]
        sums = np.zeros((len(counts), delta.shape[1]))
        np.add.at(sums, index, delta)
        means = sums[draws].sum(axis=1) / n[:, None]
        print(a, "-", b, delta.mean(axis=0), np.quantile(means, [0.025, 0.975], axis=0))
    print("Full rejection probability quintiles / n / forecast / observed")
    p = predictions["full"][:, 0]
    for group in np.array_split(np.argsort(p, kind="stable"), 5):
        print(len(group), p[group].mean(), (y[group] == 0).mean())


def run(folder):
    names, months, x, y = sample(folder)
    years = np.array([int(m[:4]) for m in months])
    repeat = x[:, names.index("mem_count")] > 0
    predictions = forecast(names, years, x, y)
    print("Warmup", np.bincount(y[years == 2020]))
    print("Year / n / repeat / outcomes / model scores in order", list(predictions))
    for year in range(2021, 2027):
        test = years == year
        print(year, test.sum(), repeat[test].sum(), np.bincount(y[test]))
        for key, p in predictions.items():
            print(key, losses(p[test], y[test]).mean(axis=0), p[test].mean(axis=0))
    for label, test in (("All", years > 2020), ("Repeat", (years > 2020) & repeat)):
        print(label, test.sum())
        report(months[test], y[test], {key: p[test] for key, p in predictions.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, default=Path("artifacts/m3events/main"))
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.events)
