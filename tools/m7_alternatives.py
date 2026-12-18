"""Exploratory paired exit diagnostics and exit-specific annual refits. Never selects a policy."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from math import ceil

import numpy as np
import pandas as pd

from quant.m2_sim import MAX_GAP, sessions
from quant.m4_account import daily_pnl, interval
from quant.m4_replay import DATA
from quant.m5_exits import _continuous, _last_move, end
from quant.m5_panel import dump, write_table
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m6c_engine import boundaries, thresholds
from quant.m7_account import IDENTITY, PATH, STATE, account, summary
from quant.m7_learn import COST, fields, linear_fit, linear_predict
from tools.m7_panel import OUT, ROOT, load
from tools.m7_study import check

MODES = ("original", "fast", "runner", "adaptive")
YEARS = range(2020, 2027)


def width(pts):
    return ceil(2 * pts) / 4


def paths(day, t, p, i, pts, delay):
    """Return long-orientation price changes for shared, fast and uncapped side paths."""
    limit = end(day, t[i])
    latest = min(limit - 30, t[i] + delay + MAX_GAP - 1 + 5400)
    stop = min(t.searchsorted(latest) + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, stop, _last_move(day, t, p, i), limit)
    e = t.searchsorted(t[i] + delay)
    if e >= cut:
        return [
            dict(
                zip(
                    PATH,
                    (None, None, t[gap] if gap is not None else limit, None, "cancel", None, 0.0),
                    strict=True,
                )
            )
        ] * 4

    def trace(horizon, low, high):
        due = min(t[e] + horizon, limit - 30)
        k = t.searchsorted(due)
        move = p[e + 1 : min(k, cut)] - p[e]
        hit = (move <= -low) | (move >= high)
        reason, barrier = "time", None
        if hit.any():
            j = hit.argmax()
            barrier = t[e + 1 + j]
            if barrier + delay // 2 <= due:
                reason = "lower" if move[j] < 0 else "upper"
                k = t.searchsorted(barrier + delay // 2)
        if k >= cut:
            k = gap
            reason = "gap" if k is not None else "unresolved"
        price = None if k is None else p[k]
        result = (
            t[e],
            p[e],
            limit if k is None else t[k],
            price,
            reason,
            barrier,
            None if price is None else (price - p[e]) * 5,
        )
        return dict(zip(PATH, result, strict=True))

    half = width(pts)
    return [
        trace(5400, pts, pts),
        trace(600, half, half),
        trace(5400, pts, np.inf),
        trace(5400, np.inf, pts),
    ]


def build(year):
    a = load([year])
    rows = []
    for day, q in a.groupby("date", sort=False):
        raw = np.load(DATA / "m2" / f"{day}.npy", allow_pickle=False)
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for trigger, pts in zip(q.trigger, q.z_pts, strict=True):
            i = t.searchsorted(trigger)
            if t[i] != trigger:
                raise ValueError("Missing reaction")
            row = {}
            for base, delay in (("", 6), ("slow_", 12)):
                out = paths(day, t, p, i, pts, delay)
                for key, result in zip(("", "fast_", "up_", "down_"), out, strict=True):
                    row.update({key + base + k: v for k, v in result.items()})
            rows.append(row)
    df = pd.DataFrame(rows)
    keys = [s + k for s in ("", "slow_") for k in PATH]
    pd.testing.assert_frame_equal(df[keys], a[keys], check_dtype=False, check_exact=True)
    write_table(
        ROOT / f"{year}-extra.parquet", pd.concat([a[IDENTITY], df.drop(columns=keys)], axis=1)
    )
    return (year, len(a))


def load_all():
    import duckdb

    a = load(YEARS)
    with duckdb.connect(config={"threads": 1}) as db:
        refs = [str(ROOT / f"{y}-extra.parquet") for y in YEARS]
        b = db.read_parquet(refs).order("date,trigger,s,plan").df()
    if not a[IDENTITY].equals(b[IDENTITY]):
        raise ValueError("Exit table mismatch")
    features = fields(a)
    keep = IDENTITY + STATE + ["z_pts", "z_recent"] + [s + k for s in ("", "slow_") for k in PATH]
    return pd.concat([a[keep], b.drop(columns=IDENTITY)], axis=1), features


def masks(a, mode):
    if mode not in MODES:
        raise ValueError("Unknown exit")
    continuation = a.plan.isin(["break", "retest"]).to_numpy()
    quick = np.full(len(a), mode == "fast") | ((mode == "adaptive") & ~continuation)
    run = np.full(len(a), mode == "runner") | ((mode == "adaptive") & continuation)
    return quick, run


def path_field(a, key, quick, run, long):
    uncapped = np.where(long, a["up_" + key], a["down_" + key])
    return np.where(quick, a["fast_" + key], np.where(run, uncapped, a[key]))


def predict(a, x, mode):
    """Refit independently per direction. The short uncapped path has a different stop."""
    quick, run = masks(a, mode)
    risk = np.where(quick, np.ceil(2 * a.z_pts) / 4, a.z_pts) * 5
    result = []
    for year in range(2021, 2027):
        cutoff = f"{year - 1}-10-01"
        i, start, j = a.date.searchsorted([cutoff, str(year), str(year + 1)])
        age = (np.datetime64(cutoff) - a.date.iloc[:i].to_numpy(dtype="datetime64[D]")).astype(int)
        if min(age) < 1:
            raise ValueError("Future target")
        w = np.exp2(-age / 730) / np.sqrt(a.z_recent.to_numpy()[:i])
        sides = []
        for sign in (1, -1):
            gross = sign * path_field(a, "gross", quick, run, sign > 0)
            finite = np.isfinite(gross[:i])
            model = linear_fit(x.iloc[:i][finite], (gross[:i] / risk[:i])[finite], w[finite])
            sides.append(linear_predict(model, x.iloc[i:j]) * risk[i:j])
        maximum = np.maximum(*sides)
        limit = thresholds(a.iloc[i:j], maximum - COST)
        # Account uses abs(signed forecast). Negative values on both sides mean no entry.
        side = np.where(sides[0] >= sides[1], 1, -1)
        result.append(
            pd.DataFrame(dict(linear=side * maximum.clip(min=0), linear_limit=limit)).iloc[
                start - i :
            ]
        )
    return pd.concat(result, ignore_index=True)


def route(a, mode, scores):
    quick, run = masks(a, mode)
    b = a[IDENTITY + STATE].copy()
    b["window"] = boundaries(b.trigger.to_numpy())
    b["pts"] = np.where(quick, np.ceil(2 * a.z_pts) / 4, a.z_pts)
    b[["linear", "linear_limit"]] = scores[["linear", "linear_limit"]]
    b["blend"] = b["trees"] = 0.0
    long = b.linear.to_numpy() >= 0
    for pre in ("", "slow_"):
        for k in PATH:
            b[pre + k] = path_field(a, pre + k, quick, run, long)
    return b


def compare():
    report = get(OUT / "summary.json")
    a, x = load_all()
    pred = {mode: predict(a, x, mode) for mode in MODES}
    a = a[a.date >= "2021"].reset_index(drop=True)
    offered = pd.read_csv(OUT / "offers.csv.gz", float_precision="round_trip")
    pd.testing.assert_frame_equal(offered[IDENTITY], a[IDENTITY], check_dtype=False)
    np.testing.assert_allclose(
        pred["original"], offered[["linear", "linear_limit"]], rtol=0, atol=1e-10
    )
    auxiliary = a[IDENTITY].copy()
    for mode in MODES[1:]:
        auxiliary[mode] = pred[mode].linear
        auxiliary[mode + "_limit"] = pred[mode].linear_limit
    auxiliary.to_csv(
        OUT / "exit-offers.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0, "compresslevel": 4},
    )
    dataset = {}
    ledgers = []
    calendar = sessions()
    for stage, years in STAGES.items():
        dates = [d for d in calendar if int(d[:4]) in years]
        mask = a.date.str[:4].isin(map(str, years))
        pool = a[mask].reset_index(drop=True)
        base = {}
        results = {}
        for mode in MODES:
            for fit in ("refit",) if mode == "original" else ("reuse", "refit"):
                key = mode + "_" + fit
                results[key] = {}
                selected = pred[mode if fit == "refit" else "original"][mask].reset_index(drop=True)
                b = route(pool, mode, selected)
                for scenario in ("normal", "both"):
                    rows = account(b, "linear", scenario)
                    stats = summary(rows, dates)
                    # Export actual instructions. A runner has no profit target.
                    quick, run = masks(rows, mode)
                    if rows.loc[run, "reason"].eq("target").any():
                        raise ValueError("An uncapped path cannot hit a target")
                    rows.loc[run, "target"] = np.nan
                    rows["max_minutes"] = np.where(quick, 10, 90)
                    rows["policy"] = key
                    ledgers.append(rows.drop(columns=["linear", "trees", "blend"]))
                    daily = daily_pnl(rows, dates)
                    if mode == "original":
                        if stats != report["periods"][stage]["linear"][scenario]:
                            raise ValueError("Reference replay failed")
                        base[scenario] = daily
                    diff = daily - base[scenario]
                    stats["change"] = round(float(diff.sum()), 2)
                    stats["paired_ci"] = interval(diff, dates)
                    results[key][scenario] = stats
                normal = results[key]["normal"]
                print(
                    stage,
                    key,
                    normal["n"],
                    round(normal["coverage"], 3),
                    normal["net"],
                    results[key]["both"]["net"],
                    normal["unresolved"],
                    flush=True,
                )
        dataset[stage] = results
    pd.concat(ledgers, ignore_index=True).to_csv(
        OUT / "exit-ledger.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0, "compresslevel": 4},
    )
    dump(OUT / "alternatives.json", dataset)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=("build", "compare"))
    args = cli.parse_args()
    check()
    if args.step == "build":
        with ProcessPoolExecutor(3) as pool:
            for r in pool.map(build, YEARS):
                print(r, flush=True)
    else:
        compare()
