"""Predeclared annual protected-return experiment. See docs/m14-plan.md."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m14_account as a
from quant import m14_learn as model
from quant.m5_panel import dump
from quant.m6c_verify import CALENDAR
from tools import m13_build, m13_seconds, m14_features
from tools.m12_seconds import _source
from tools.m13_study import OUT as OLD
from tools.m13_study import account_data

OUT = Path("artifacts/model14")


def csv(rows, name):
    rows.to_csv(
        OUT / (name + ".csv.gz"),
        index=False,
        compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
    )


def read(name, folder=OUT, **kwargs):
    return pd.read_csv(folder / f"{name}.csv.gz", float_precision="round_trip", **kwargs)


def manifest():
    dump(
        OUT / "sha256.json",
        {
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in sorted(OUT.iterdir())
            if p.is_file() and p.name != "sha256.json" and not p.name.startswith(".")
        },
    )


def annual(train, rows, extra, year):
    """Do not pass any prices or outcomes from the evaluation period into fitting."""
    year = str(year)
    frozen = train.loc[train.date < year, model.TRAIN]
    regular = rows[rows.date.str.startswith(year)]
    other = extra[extra.date.str.startswith(year)]
    tests = pd.concat([regular, other], ignore_index=True)
    columns = ["date", *model.TERMS[1:]]
    forecast, audit = model.fit_predict(frozen, tests[columns], year=int(year))
    if not forecast.index.equals(tests.index):
        raise ValueError("Scoring misaligned with decisions")
    audit.update(main_scored=len(regular), extra_scored=len(other))
    frame = a.gate(pd.concat([tests, forecast], axis=1, verify_integrity=True))
    return frame.iloc[: len(regular)], frame.iloc[len(regular) :], audit


def reference(main):
    """Join baseline forecasts only after fitting, checking all protected outcomes."""
    old = read("offers", OLD)
    if len(main) != len(old):
        raise ValueError("Missing V13 opportunities")
    audit = [k for k in old if k.startswith(("n_", "z_"))] + [
        "pts",
        "kind",
        "mark",
        "level",
        "rule",
    ]

    def aligned(df):
        return df.set_index(a.ID)[audit].sort_index()

    pd.testing.assert_frame_equal(aligned(main), aligned(old), check_dtype=False, check_exact=True)
    base = old[a.ID].assign(
        v13_side=old.v13_side,
        v13_best=old.best_side,
        v13_signed_r=(old.p_long - old.p_short) / (2 * 5 * old.pts),
    )
    return main.merge(base, how="left", on=a.ID, validate="1:1")


def fit():
    panel, grid, extra = [m14_features.load(k) for k in ("main", "grid", "seconds")]
    if (grid.date >= "2026").any() or (panel.date < "2020").any():
        raise ValueError("Unexpected archive range")
    pool = pd.concat(
        [panel[model.TRAIN], grid.reindex(columns=model.TRAIN)], ignore_index=True
    ).sort_values(["date", "trigger", "s", "d", "stage"], ignore_index=True)
    seed = pool[(pool.date < "2021") | pool.s.isna()]
    primary, auxiliary, fits = [], [], {}
    for year in m13_build.YEARS[1:]:
        r, s, fits[year] = annual(pool, panel, extra, year)
        primary.append(r)
        if len(s):
            auxiliary.append(s)
    main = reference(a.ordered(pd.concat(primary, ignore_index=True)))
    second = a.ordered(pd.concat(auxiliary, ignore_index=True))
    if len(second) != len(extra) or len(seed) + len(main) != len(pool):
        raise ValueError("Incomplete evaluation")
    dump(OUT / "fits.json", fits)
    csv(seed, "seed")
    for name, frame in [("offers", main), ("seconds", second)]:
        csv(frame[[k for k in frame if not k.startswith("placebo_")]], name)
    return main, second


def study(main):
    history = json.loads((OLD / "summary.json").read_bytes())
    if history["days"] != CALENDAR:
        raise ValueError("Mismatched sessions")
    prior = read("ledger", OLD)
    v13 = prior[prior.policy == "model"].reset_index(drop=True)
    for s in a.SCENARIOS:
        rows = a.core.route(main.assign(edge_r=main.v13_signed_r.abs()), "model", s)
        prior_rows = v13[v13.scenario == s].reset_index(drop=True)
        pd.testing.assert_frame_equal(rows, prior_rows, check_dtype=False, check_exact=True)
    csv(v13, "v13-ledger")
    ledger, daily, accounts, routing = account_data(main, CALENDAR, engine=a)
    previous = read("daily", OLD)
    coverage = previous[["date", "eligible", "coverage"]].drop_duplicates()
    if set(coverage.date) != set(CALENDAR) or not np.array_equal(
        main.groupby("date").size().reindex(coverage.date, fill_value=0), coverage.eligible
    ):
        raise ValueError("Different opportunities per day")
    daily = daily.merge(coverage, on="date", how="left", validate="m:1")
    csv(daily, "daily")
    csv(ledger, "ledger")
    dump(
        OUT / "summary.json",
        dict(
            days=CALENDAR,
            coverage=history["coverage"],
            accounts=accounts,
            routing=routing,
            verdict=a.verdict(accounts["model"]),
            v13=history["accounts"]["model"],
        ),
    )
    return ledger


def seconds(main, second):
    def remap(q):
        return q.assign(v13_side=q.v14_side)

    marks, common, coverage = _source(m13_build.dates(True))
    if not second.date.isin(common).all():
        raise ValueError("Unexpected secondary tape date")
    ordinary = main.loc[main.date.isin(common)]
    data = m13_seconds.replay(remap(second), remap(ordinary), marks, common, coverage)
    dump(OUT / "seconds.json", data)


def run():
    OUT.mkdir(parents=True, exist_ok=True)
    main, second = fit()
    study(main)
    seconds(main, second)
    manifest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rehash", action="store_true", help="Refresh the release manifest only")
    args = parser.parse_args()
    if args.rehash:
        manifest()
    else:
        run()
