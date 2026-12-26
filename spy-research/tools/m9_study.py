"""Evaluate Model 9 on ordered sessions, including same-entry and rerouted exit tests."""

import argparse
import gzip
import hashlib
from pathlib import Path

import duckdb
import pandas as pd

from quant.m4_account import fills
from quant.m4_freeze import digest
from quant.m5_panel import dump
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m6c_verify import CALENDAR
from quant.m9_account import POLICIES, PRIMARY, decomposition, paired, route
from quant.m9_exit import EXITS
from tools.m8_risk import risk_stats
from tools.m9_events import ORDER, ROOT
from tools.m9_paths import filename, load_paths
from tools.m9_train import OUT

LOCK = Path("docs/m9-freeze.json")
TABLES = ("offers", "calibration", "ledger")
PAIR = ("normal", "both")
CORE = [
    "docs/m9-plan.md",
    *[
        "quant/" + m + ".py"
        for m in "m9_events m9_exit m9_learn m9_account m7_state m7_exit m6c_engine m6_reaction m5_exits m5_panel m4_touch m4_account m7_account m6_account".split()
    ],
    *[
        "tools/" + m + ".py"
        for m in "m9_events m9_paths m9_train m9_study m8_risk m8_panel m6_offers m7_context m7_panel".split()
    ],
]


def raw(stage, table):
    return gzip.decompress((ROOT / f"{stage}-{table}.csv.gz").read_bytes())


def freeze():
    names = [Path(f) for f in CORE] + [ROOT / "development.json"]
    for y in range(2020, 2024):
        names.extend([ROOT / f"{y}.parquet", filename(y, 6), filename(y, 12)])
        if y > 2020:
            names.extend(
                [OUT / "fits" / f"{y}.json", ROOT / f"{y}-cal.parquet", ROOT / f"{y}-pred.parquet"]
            )
    return dict(
        primary=PRIMARY,
        hashes={str(p): digest(p) for p in names},
        development={k: hashlib.sha256(raw("development", k)).hexdigest() for k in TABLES},
    )


def check():
    if freeze() != get(LOCK):
        raise ValueError("Implementation or training evidence changed")


def table(years, kind):
    with duckdb.connect(config={"threads": 1}) as db:
        src = [str(ROOT / f"{y}-{kind}.parquet") for y in years]
        return db.read_parquet(src).order(",".join(ORDER)).df()


def calibration(q, paths):
    ok = pd.concat([~p.reason.isin(["cancel", "unresolved"]) for p in paths.values()], axis=1).all(
        axis=1
    )
    matched = q[ok]

    def scores(name, rows, method=None):
        method = method or name
        actual = paths[method].gross.loc[rows.index]
        pred = rows["ev_" + name]
        prob = rows["p_" + name]
        return dict(
            n=len(rows),
            gross=actual.mean(),
            expected=pred.mean(),
            frequency=(actual > 0).mean(),
            prob=prob.mean(),
            brier=((prob - (actual > 0)) ** 2).mean(),
            mse=((pred - actual) ** 2).mean(),
        )

    scores_all = {name: scores(name, matched) for name in EXITS}
    scores_all["simple"] = scores("simple", matched, "base")
    return dict(
        overall=scores_all,
        families={
            f: {name: scores(name, b) for name in EXITS} for f, b in matched.groupby("family")
        },
        choice=q.choice.value_counts().to_dict(),
        annual={
            y: {k: v.choice.value_counts().to_dict() for k, v in a.groupby("family")}
            for y, a in q.groupby(q.date.str[:4])
        },
    )


def summarize(rows, days, q):
    m = risk_stats(rows, days, 120)
    v = fills(rows)

    def brief(a):
        raw = pd.Series(index=a.index, dtype=float)
        prob = raw.copy()
        for name, r in a.groupby("method"):
            model = "simple" if r.policy.iat[0] == "simple" else name
            raw.loc[r.index] = q.loc[r.index, "ev_" + model]
            prob.loc[r.index] = q.loc[r.index, "p_" + model]
        return dict(
            n=len(a),
            net=round(float(a.net.sum()), 2),
            predicted=round(float((raw - a.cost).sum()), 2),
            gross_hit=float((a.gross > 0).mean()) if len(a) else None,
            p=float(prob.mean()) if len(a) else None,
            stops=int(a.reason.eq("stop").sum()),
            targets=int(a.reason.eq("target").sum()),
            hit=float((a.net > 0).mean()) if len(a) else None,
        )

    m.update(
        groups={k: brief(a) for k, a in v.groupby("family")},
        all=brief(v),
        methods=v.method.value_counts().to_dict(),
        reasons=v.reason.value_counts().to_dict(),
        by_window={str(k): brief(a) for k, a in v.groupby("window")},
    )
    return m


def run(stage):
    if stage != "development":
        check()
    if stage == "final" and not (ROOT / "validation.json").exists():
        raise ValueError("Validation not run")
    years = STAGES[stage]
    days = [d for d in CALENDAR if int(d[:4]) in years]
    q = table(years, "pred")
    cal = table(years, "cal")
    for y in years:
        fit = get(OUT / "fits" / f"{y}.json")
        prev = cal[cal.year == y]
        if not (
            fit["latest"]
            < fit["cutoff"]
            == f"{y - 1}-10-01"
            <= prev.date.min()
            <= prev.date.max()
            < str(y)
        ):
            raise ValueError("Invalid calibration period")
    if not q.date.isin(days).all() or q.duplicated(ORDER).any():
        raise ValueError("Unexpected live offers")
    runs = {}
    stats = {k: {} for k in POLICIES}
    pairs = {k: {} for k in POLICIES}
    fixed = {}
    for delay, scenarios in [(6, ("normal", "fees")), (12, ("both", "delay"))]:
        paths = load_paths(years, delay, q)
        if delay == 6:
            errors = calibration(q, paths)
        for scenario in scenarios:
            for name in POLICIES if scenario in PAIR else (PRIMARY,):
                rows = route(q, paths, name, scenario)
                runs[name, scenario] = rows
                stats[name][scenario] = summarize(rows, days, q)
            if scenario in PAIR:
                base = runs[PRIMARY, scenario]
                fixed[scenario] = {}
                for name in POLICIES:
                    rows = runs[name, scenario]
                    pairs[name][scenario] = paired(base, rows, days)
                    if name.startswith("fix_"):
                        fixed[scenario][name] = decomposition(
                            q, paths, base, rows, name, scenario, days
                        )
                fixed[scenario]["switch"] = decomposition(
                    q,
                    paths,
                    runs["base", scenario],
                    runs["switch", scenario],
                    "switch",
                    scenario,
                    days,
                )
        del paths
    for name, out in stats.items():
        x = out["normal"]
        print(
            stage,
            name,
            x["n"],
            round(x["coverage"], 3),
            x["net"],
            out["both"]["net"],
            x["unresolved"],
            flush=True,
        )
    report = dict(days=days, stats=stats, paired=pairs, fixed=fixed, calibration=errors)
    dump(ROOT / f"{stage}.json", report)
    for name, data in [
        ("offers", q),
        ("calibration", cal),
        ("ledger", pd.concat(runs.values(), ignore_index=True)),
    ]:
        payload = data.to_csv(index=False).encode()
        (ROOT / f"{stage}-{name}.csv.gz").write_bytes(
            gzip.compress(payload, compresslevel=3, mtime=0)
        )
    if stage == "development":
        lock = freeze()
        if LOCK.exists() and lock != get(LOCK):
            raise ValueError("Development freeze changed")
        dump(LOCK, lock)
        dump(OUT / "freeze.json", lock)


def gates(periods, pairs):
    q = {k: periods[k][PRIMARY] for k in STAGES}
    final = q["final"]
    x = final["normal"]
    return dict(
        cadence=all(
            1 <= b["frequency"] <= 3 and b["coverage"] >= 0.8
            for r in q.values()
            for b in r["normal"]["annual"].values()
        ),
        resolved=all(not a["unresolved"] for r in q.values() for a in r.values()),
        development=all(q["development"][k]["net"] > 0 for k in PAIR),
        validation=all(q["validation"][k]["net"] > 0 for k in PAIR),
        years=all(y["net"] > 0 for y in x["annual"].values()),
        stress=all(a["net"] > 0 for a in final.values()),
        drawdown=x["drawdown"] < 3000,
        concentration=x["net_without_best_two"] > 0,
        net_bound=x["ci"][0] > 0,
        base_bound=pairs["final"]["base"]["normal"]["ci"][0] > 0,
        first_bound=pairs["final"]["first"]["normal"]["ci"][0] > 0,
    )


def collect():
    check()
    reports = {k: get(ROOT / f"{k}.json") for k in STAGES}
    periods = {k: v["stats"] for k, v in reports.items()}
    pair = {k: v["paired"] for k, v in reports.items()}
    dates = [d for v in reports.values() for d in v["days"]]
    if dates != CALENDAR:
        raise ValueError("Scheduled dates")
    for name in TABLES:
        parts = [raw(stage, name).split(b"\n", 1) for stage in STAGES]
        if len({a for a, b in parts}) != 1:
            raise ValueError("Inconsistent export")
        out = parts[0][0] + b"\n" + b"".join(b for a, b in parts)
        (OUT / f"{name}.csv.gz").write_bytes(gzip.compress(out, compresslevel=4, mtime=0))
    summary = dict(
        primary=PRIMARY,
        days=dates,
        periods=periods,
        paired=pair,
        gates=gates(periods, pair),
        fixed={k: r["fixed"] for k, r in reports.items()},
        calibration={k: r["calibration"] for k, r in reports.items()},
    )
    dump(OUT / "summary.json", summary)
    print(summary["gates"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=(*STAGES, "collect"))
    stage = cli.parse_args().stage
    if stage == "collect":
        collect()
    else:
        run(stage)
