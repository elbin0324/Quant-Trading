"""Exploratory integrated reaction experiment. Original study stays frozen."""

import argparse
import gzip

import numpy as np
import pandas as pd

from quant.m4_account import stats
from quant.m5_panel import dump, write_table
from quant.m6_account import SCENARIOS, STAGES
from quant.m6_exit import PLANS
from quant.m6_panel import META, OUT, PATH, STORE, read
from quant.m6_study import check, get
from quant.m6_train import KEY, inputs, outcomes
from quant.m6_trigger import orders

INDEX = KEY + ["plan", "trigger"]


def table(year, name):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        tab = (
            db.read_parquet(str(STORE / f"{year}-{name}.parquet")).order("date,trigger,s,plan").df()
        )
    if tab.duplicated(KEY + ["plan"]).any():
        raise ValueError("Duplicate trigger")
    return tab


def examples(year):
    a = read("events", [year])
    offers = table(year, "offers")
    x = inputs(a)
    y = outcomes(a)
    triggers = a[[p + "_trigger_s" for p in PLANS]]
    if triggers.count().sum() != len(offers):
        raise ValueError("Missing offers")
    ix = pd.MultiIndex.from_frame(a[KEY]).get_indexer(pd.MultiIndex.from_frame(offers[KEY]))
    col = offers.plan.map(PLANS.index).to_numpy()
    if (ix < 0).any() or not np.array_equal(triggers.to_numpy()[ix, col], offers.trigger):
        raise ValueError("Misaligned training offer")
    # No row is dropped using a later outcome, including a cancellation.
    fields = offers.drop(columns="trigger_mark")
    fields["y"] = y.to_numpy()[ix, col]
    return pd.concat([fields, x.drop(columns=KEY).iloc[ix].reset_index(drop=True)], axis=1)


def fit():
    from quant.m6_joint import forecast

    frame = pd.concat([examples(year) for year in range(2020, 2027)], ignore_index=True)
    print("Full matrix", frame.shape, flush=True)
    if not frame.date.is_monotonic_increasing:
        raise ValueError("Dates out of order")
    for year in range(2021, 2027):
        cutoff = f"{year}-01-01"
        i, j = frame.date.searchsorted([cutoff, f"{year + 1}-01-01"])
        train = frame.iloc[:i]
        test = frame.iloc[i:j]
        # Physically remove evaluation labels from the learner's view.
        work = frame.iloc[:j].copy()
        work.loc[i:, "y"] = np.nan
        result = test[INDEX].copy()
        result["score"] = forecast(work, cutoff)
        del work
        known = train.y.notna()
        d = (np.datetime64(cutoff) - train.date.to_numpy("datetime64[D]")).astype(int)
        w = np.exp2(-d / 730.0)
        means = {}
        for p in PLANS:
            group = known & (train.plan == p)
            means[p] = np.average(train.loc[group, "y"], weights=w[group])
        result["prior"] = test.plan.map(means)
        if not np.isfinite(result[["prior", "score"]].to_numpy()).all():
            raise ValueError("Nonfinite forecasts")
        write_table(STORE / f"{year}-scored.parquet", result)
        print(year, "scored", len(result), "after", len(train), flush=True)


def execution(year):
    a = read("events", [year])
    offers = table(year, "offers")
    scores = table(year, "scored")
    if not offers[INDEX].equals(scores[INDEX]):
        raise ValueError("Score keys mismatch")
    parts = []
    for p in PLANS:
        selection = a[p + "_trigger_s"].notna()
        frame = a.loc[selection, META].copy()
        frame["plan"] = p
        frame["trigger"] = a.loc[selection, p + "_trigger_s"].astype(int)
        for pre in ("", "slow_"):
            for k in PATH:
                frame[pre + k] = a.loc[selection, pre + p + "_" + k]
        parts.append(frame)
    paths = pd.concat(parts, ignore_index=True)
    scores["trigger_mark"] = offers.trigger_mark
    merged = scores.merge(paths, on=INDEX, how="outer", validate="1:1", indicator=True)
    if not merged._merge.eq("both").all():
        raise ValueError("Missing execution or prediction")
    return merged.drop(columns="_merge")


def evaluate(stage, years):
    a = pd.concat([execution(y) for y in years], ignore_index=True)
    days = get(OUT / f"{stage}.json")["days"]
    result = dict(offers=len(a), contacts=int(a[KEY].drop_duplicates().shape[0]), policies={})
    ledgers = []
    for policy in ("joint", "prior"):
        field = "score" if policy == "joint" else "prior"
        candidate = a[a[field] > 0]
        summary = dict(positive=len(candidate), peak=float(a[field].max()), plans={}, scenarios={})
        for p in PLANS:
            pool = a[a.plan == p]
            summary["plans"][p] = dict(offers=len(pool), positive=int((pool[field] > 0).sum()))
        for scenario in SCENARIOS:
            ledger = orders(a, policy, scenario)
            report = stats(ledger, days)
            report["by_plan"] = {p: stats(ledger[ledger.plan == p], days)["net"] for p in PLANS}
            report["attempts_by_plan"] = {p: int((ledger.plan == p).sum()) for p in PLANS}
            report["annual"] = {
                y: float(round(ledger.loc[ledger.date.str[:4] == str(y), "net"].sum(), 2))
                for y in years
            }
            summary["scenarios"][scenario] = report
            ledgers.append(ledger)
            print(
                stage,
                policy,
                scenario,
                report["n"],
                report["net"],
                report["unresolved"],
                flush=True,
            )
        result["policies"][policy] = summary
    data = pd.concat(ledgers, ignore_index=True).to_csv(index=False)
    (OUT / f"joint-{stage}.csv.gz").write_bytes(gzip.compress(data.encode(), mtime=0))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("fit", "replay"))
    step = parser.parse_args().step
    check()
    if step == "fit":
        fit()
    else:
        dump(OUT / "joint.json", {k: evaluate(k, v) for k, v in STAGES.items()})
