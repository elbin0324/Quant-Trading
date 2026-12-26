"""Model 9B. Direct payoff for the fixed quick versus runner mapping."""

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from quant.m4_account import fills
from quant.m5_panel import dump, write_table
from quant.m6_account import STAGES
from quant.m6_study import get
from quant.m6c_engine import boundaries, thresholds
from quant.m6c_verify import CALENDAR
from quant.m7_ml import _scores, _tree
from quant.m9_account import COST, INFO, paired, route
from quant.m9_learn import _check, _design, _sample
from tools.m8_risk import risk_stats
from tools.m9_events import load
from tools.m9_paths import load_paths
from tools.m9_study import OUT, ROOT, check, table
from tools.m9_train import predictors

METHODS = ("nonlinear", "ridge", "rule")
SEED = 9009
COUNT = 96


def payoff(a, paths):
    return paths["quick"].gross.where(
        a.family.isin(["rejection", "fail_break"]), paths["runner"].gross
    )


def estimate(a, paths, year):
    cutoff = f"{year - 1}-10-01"
    _check(a)
    if a.date.max() >= cutoff:
        raise ValueError("History includes calibration")
    keep, _, _ = _sample(a, paths)
    b = a[keep]
    y = (payoff(b, {k: v[keep] for k, v in paths.items()}) / (5 * b.z_pts)).to_numpy()
    dates = b.date.to_numpy("datetime64[D]")
    w = np.exp2(-(np.datetime64(cutoff) - dates).astype(int) / 730) / np.sqrt(b.z_recent.to_numpy())
    spec, x = _design(b, True, weights=w)
    w = w / w.sum()
    penalty = np.eye(x.shape[1]) * 0.20
    penalty[0, 0] = 0
    beta = np.linalg.solve(x.T @ (w[:, None] * x) + penalty, x.T @ (w * y))
    months, ids = np.unique(dates.astype("datetime64[M]"), return_inverse=True)
    rng = np.random.default_rng(SEED)
    z = np.ascontiguousarray(x, dtype=np.float32)
    forest = [_tree(z, y, w, months, ids, rng) for _ in range(COUNT)]
    return dict(
        year=year,
        n=len(b),
        cutoff=cutoff,
        latest=str(dates[-1]),
        spec=spec,
        linear=beta.tolist(),
        forest=forest,
    )


def predict(model, a):
    _check(a)
    if a.date.min() < model["cutoff"] or a.date.max() >= str(model["year"] + 1):
        raise ValueError("Forecast interval")
    _, x = _design(a, True, spec=model["spec"])
    z = np.ascontiguousarray(x, dtype=np.float32)
    rows = np.arange(len(x))
    predictions = np.mean([_scores(t, z, rows) for t in model["forest"]], axis=0)
    out = a[INFO].copy()
    out["window"] = boundaries(a.trigger.to_numpy())
    out["nonlinear"] = predictions * 5 * a.z_pts
    out["ridge"] = (x @ model["linear"]) * 5 * a.z_pts
    return out


def annual(year):
    with threadpool_limits(1):
        yrs = range(2020, year + 1)
        panel = load(yrs)
        paths = load_paths(yrs, 6, panel)
        a = predictors(panel, paths)
        i = a.date.searchsorted(f"{year - 1}-10-01")
        fit = estimate(a.iloc[:i], {k: v.iloc[:i] for k, v in paths.items()}, year)
        path = OUT / "b-fits" / f"{year}.json"
        dump(path, fit)
        model = get(path)
        q = predict(model, a.iloc[i:])
        cut = int(len(q) * 0.55)
        pd.testing.assert_frame_equal(
            q.iloc[:cut], predict(model, a.iloc[i : i + cut]), rtol=0, atol=1e-10
        )
        active = q.date >= str(year)
        live = q.loc[active].copy()
        for key in METHODS[:2]:
            live[key + "_limit"] = thresholds(q, q[key] - COST)[active]
            if not np.isfinite(live[key + "_limit"]).all():
                raise ValueError("Missing calibration")
        write_table(ROOT / f"{year}-direct.parquet", live)
        write_table(ROOT / f"{year}-previous.parquet", q[~active].assign(year=year))
        return year, model["n"], len(live)


def paired_errors(q, paths):
    ok, _, _ = _sample(q, paths)
    gross = payoff(q, paths)
    actual = gross[ok]
    ans = {}
    for name in METHODS:
        y = q.loc[ok, name]
        mask = y > COST
        err = (y - actual) ** 2
        err_delta = err - (q.loc[ok, "rule"] - actual) ** 2
        ms = q.loc[ok, "date"].str[:7]
        groups = err_delta.groupby(ms).agg(["sum", "size"])
        draws = np.random.default_rng(9009).integers(len(groups), size=(5000, len(groups)))
        delta = groups["sum"].to_numpy()[draws].sum(axis=1) / groups["size"].to_numpy()[draws].sum(
            axis=1
        )
        ans[name] = dict(
            n=len(y),
            mse=err.mean(),
            increment=err_delta.mean(),
            interval=np.quantile(delta, [0.025, 0.975]).tolist(),
            passed=int(mask.sum()),
            days=q.loc[y.index[mask], "date"].nunique(),
            expected=(y[mask] - COST).mean() if mask.any() else None,
            realized=(actual[mask] - COST).mean() if mask.any() else None,
        )
    return ans


def study():
    baseline = get(OUT / "summary.json")
    periods, errors, comparisons = {}, {}, {}
    ledgers, offers = [], []
    for stage, years in STAGES.items():
        days = [d for d in CALENDAR if int(d[:4]) in years]
        q = table(years, "direct")
        old = table(years, "pred")
        if not old[q.columns[:-4]].equals(q.iloc[:, :-4]):
            raise ValueError("Entry context changed")
        q[["rule", "rule_limit"]] = old[["rule", "rule_limit"]]
        offers.append(q)
        periods[stage] = {k: {} for k in METHODS}
        comparisons[stage] = {}
        for delay, settings in [(6, ["normal", "fees"]), (12, ["both", "delay"])]:
            paths = load_paths(years, delay, q)
            if delay == 6:
                errors[stage] = paired_errors(q, paths)
            for scenario in settings:
                runs = {}
                for key in METHODS:
                    r = route(
                        q.assign(rule=q[key], rule_limit=q[key + "_limit"]), paths, "rule", scenario
                    )
                    r["policy"] = key
                    ledgers.append(r)
                    runs[key] = r
                    v = fills(r)
                    m = risk_stats(r, days, 120)
                    m["predicted"] = round(float((q.loc[v.index, key] - v.cost).sum()), 2)
                    m["families"] = {
                        k: dict(n=len(g), net=round(float(g.net.sum()), 2))
                        for k, g in v.groupby("family")
                    }
                    m["methods"] = v.method.value_counts().to_dict()
                    if key == "rule" and scenario in ("normal", "both"):
                        reference = baseline["periods"][stage]["rule"][scenario]
                        if any(
                            m[f] != reference[f]
                            for f in ["net", "drawdown", "counts", "annual", "n"]
                        ):
                            raise ValueError("Original rule mismatch")
                    periods[stage][key][scenario] = m
                first = route(q, paths, "first", scenario)
                comparisons[stage][scenario] = {
                    k: paired(runs["nonlinear"], b, days)
                    for k, b in dict(rule=runs["rule"], ridge=runs["ridge"], first=first).items()
                }
        print(
            stage,
            [
                (k, v["normal"]["n"], v["normal"]["net"], v["both"]["net"])
                for k, v in periods[stage].items()
            ],
            flush=True,
        )
    for key, v in [
        ("offers", pd.concat(offers)),
        ("calibration", table(range(2021, 2027), "previous")),
        ("ledger", pd.concat(ledgers)),
    ]:
        v.to_csv(
            OUT / f"b-{key}.csv.gz",
            index=False,
            compression=dict(method="gzip", compresslevel=4, mtime=0),
        )
    dump(OUT / "b-summary.json", dict(periods=periods, errors=errors, comparisons=comparisons))


if __name__ == "__main__":
    check()
    with ProcessPoolExecutor(2) as pool:
        for r in pool.map(annual, range(2021, 2027)):
            print(*r, flush=True)
    study()
