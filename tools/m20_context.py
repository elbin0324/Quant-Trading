"""Audit V16/V17 historical outcome clocks and the V17 training population. No refits."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m15_feed import ANNUAL, opens
from quant.m17_verify_inputs import CASH, MODELS

KEY = ["version", "date", "s", "d", "side"]
EVIDENCE = [*KEY, "barrier", "minute", "deep"]


def _read(home, version, name):
    return pd.read_csv(home / f"model{version}/{name}.csv.gz", float_precision="round_trip")


def chronology(home, paths):
    """Check 48 saved equations directly on earlier dated ordinary outcomes."""
    clock = _read(home, 17, "clock")
    keys = ["date", "s"]
    a = clock.merge(paths, on=keys, validate="1:1")
    for name in ("breadth", "learn"):
        a = a.merge(_read(home, 17, name), how="left", on=keys, validate="1:1")
    cash = a.s.isin(CASH)
    etf = cash & a.c_ok.eq(1)
    fallback = cash & ~etf & a.date.ge("2021")
    if (
        len(a) != len(clock)
        or len(a) != len(paths)
        or not (a.s - a.mark_s).between(0, 6).all()
        or not a.cash.eq(cash).all()
        or not a.c_ok[cash].isin([0, 1]).all()
        or not (a.s - a.c_start)[etf].between(960, 966).all()
        or not (a.s - a.c_end)[etf].between(60, 66).all()
        or not a.age_start[etf].between(0, 59).all()
        or not a.age_end[etf].between(0, 59).all()
        or not a.loc[cash & ~etf, ["c_sector", "c_sign", "c_cyclic", "c_bond"]].eq(0).all().all()
    ):
        raise ValueError("Incorrect lag, freshness, fallback or historical coverage")
    for metric in ("side", "common", "direction"):
        if not a.loc[fallback, "es_" + metric].eq(a.loc[fallback, "breadth_" + metric]).all():
            raise ValueError("ETF fallback differs from the original ES score")
    fits = json.loads((home / "model17/fits.json").read_text())
    if set(fits) != set(a.loc[a.date.ge("2021"), "date"].str[:4]):
        raise ValueError("Expected an annual fit for each evaluation year")
    usable = a.n_long_reason.isin(["stop", "time", "gap"]) & a.n_short_reason.isin(
        ["stop", "time", "gap"]
    )
    equations = 0
    for year, models in fits.items():
        if models.keys() != MODELS.keys():
            raise ValueError("Incomplete annual model set")
        for name, fit in models.items():
            rows = a[usable & a.date.lt(year) & (cash | (name == "all"))]
            if (
                fit["terms"] != MODELS[name]
                or fit["penalty"] != 1600
                or fit["year"] != int(year)
                or fit["n"] != len(rows)
                or fit["latest"] != rows.date.max()
                or fit["first"] != rows.date.min()
            ):
                raise ValueError("Earlier-year training support differs")
            x = rows[fit["terms"]].to_numpy()
            center = np.abs(x).mean(axis=0)
            if not np.allclose(center, fit["common_center"], rtol=0, atol=1e-12):
                raise ArithmeticError("Earlier-year centering differs")
            folded = np.column_stack((np.ones(len(x)), np.abs(x) - center))
            for target, design, sign in (("common", folded, 1), ("direction", x, -1)):
                y = ((rows.n_long_gross + sign * rows.n_short_gross) / (10 * rows.pts)).to_numpy()
                beta = np.array(fit[target + "_coef"])
                residual = design.T @ (design @ beta - y) + 1600 * beta
                if not np.all(np.abs(residual) < 1e-7):
                    raise ArithmeticError("Published coefficients fail the normal equations")
                equations += 1
    return dict(
        prior_year_equations=equations,
        residual_limit=1e-7,
        cash_including_seed=int(cash.sum()),
        etf_including_seed=int(etf.sum()),
        shortest_etf_lag_s=int((a.s - a.c_end)[etf].min()),
        oldest_endpoint_s=int(a.loc[etf, ["age_start", "age_end"]].to_numpy().max()),
        exact_fallback_evaluation=int(fallback.sum()),
    )


def panel(home, paths17):
    """Express both original nominal-delay paths on the same audit clock."""
    v = _read(home, 15, "timing")
    visits = v.loc[v.stage.eq(1), ["date", "s", "d", "level", "excursion", "n_entry_s"]]
    paths16 = _read(home, 16, "paths")
    joined = paths16.merge(visits, on=["date", "s", "d"], validate="1:1")
    if len(joined) != len(paths16):
        raise ValueError("V16 visits do not match V15 entry clocks")
    rows = []
    for version, a, prefixes in (
        (16, joined, ("wide_n_follow_", "wide_n_fade_")),
        (17, paths17, ("n_long_", "n_short_")),
    ):
        pair = a[prefixes[0] + "reason"].isin(["stop", "target", "time", "gap"])
        pair &= a[prefixes[1] + "reason"].isin(["stop", "target", "time", "gap"])
        for sign, prefix in zip((1, -1), prefixes, strict=True):
            side = sign * a.d if version == 16 else sign
            if version == 16:
                stop = a.level - side * np.ceil(a.excursion * 2) / 4
                target = a.level + side * a.excursion
            else:
                stop, target = a[prefix + "stop"], side * np.inf
            due = a.s + (1800 if version == 16 else 1790)
            cut = np.minimum(a[prefix + "trigger"].fillna(due), due)
            rows.append(
                pd.DataFrame(
                    dict(
                        version=version,
                        date=a.date,
                        s=a.s,
                        d=a.d if version == 16 else 0,
                        side=side,
                        paired=pair,
                        entry_s=a.n_entry_s,
                        cut=cut,
                        first=(a.n_entry_s.fillna(82800) // 60 + 1).astype(int),
                        end=((cut - 1) // 60).astype(int),
                        stop=stop,
                        target=target,
                        reason=a[prefix + "reason"],
                    )
                )
            )
    frame = pd.concat(rows, ignore_index=True)
    if frame.duplicated(KEY).any():
        raise ValueError("Duplicate historical decision side")
    return frame


def interior(frame):
    """Whole bars starting strictly after entry and ending strictly before a trigger or deadline."""
    return frame.loc[
        frame.date.le(ANNUAL[1])
        & frame.reason.isin(["target", "stop", "time"])
        & frame["first"].lt(frame.end)
    ].copy()


def trace(high, low, side, stop, target):
    """First conflicting bar and any penetration by at least one tick over the window."""
    if not len(high) or high.shape != low.shape or side not in (-1, 1):
        raise ValueError("Expected a side and a nonempty interior window")
    if not np.isfinite(high).all() or not np.isfinite(low).all():
        return "missing", -1, 0
    adverse, favorable = (stop - low, high - target) if side > 0 else (high - stop, target - low)
    distance = np.maximum(adverse, favorable)
    hits = np.flatnonzero(distance >= 0)
    if not len(hits):
        return "none", -1, 0
    i = int(hits[0])
    hit = "both" if min(adverse[i], favorable[i]) >= 0 else "stop" if adverse[i] >= 0 else "target"
    return hit, i, int(distance.max() >= 0.25)


def collect(testable, data):
    """Private ES minute extrema enter this function only. Export classifications, not prices."""
    rows = []
    for day, events in testable.groupby("date"):
        raw = np.load(data / "m3bars" / f"{day}.npy", allow_pickle=False)
        opening, high, low, close = [opens(raw[:, [0, i]]) for i in range(1, 5)]
        if (high < np.maximum(opening, close)).any() or (low > np.minimum(opening, close)).any():
            raise ValueError("Inconsistent OHLC")
        for r in events.itertuples():
            window = slice(r.first, r.end)
            kind, i, deep = trace(high[window], low[window], r.side, r.stop, r.target)
            rows.append(
                (r.version, day, r.s, r.d, r.side, kind, r.first + i if i >= 0 else -1, deep)
            )
    return pd.DataFrame(rows, columns=EVIDENCE)


def reconcile(testable, evidence):
    if list(evidence) != EVIDENCE or evidence.isna().any().any():
        raise ValueError("Expected a complete interior-minute evidence table")
    a = testable.merge(evidence, on=KEY, validate="1:1")
    hit = a.barrier.isin(["stop", "target", "both"])
    if (
        len(a) != len(evidence)
        or len(a) != len(testable)
        or not (hit | a.barrier.isin(["missing", "none"])).all()
        or not a.deep.isin([0, 1]).all()
        or (a.version.eq(17) & a.barrier.isin(["target", "both"])).any()
        or not a.minute[~hit].eq(-1).all()
        or not a.deep[~hit].eq(0).all()
        or not np.isfinite(a.minute).all()
        or (a.minute % 1).any()
        or (hit & (a.minute.lt(a["first"]) | a.minute.ge(a.end))).any()
    ):
        raise ValueError("Incorrect interior-minute evidence")
    return a.assign(earlier=hit, lead=(a.cut - 60 * (a.minute + 1)).where(hit))


def training(frame, checked, version, cash=False):
    def subset(a):
        chosen = a.version.eq(version) & a.date.lt("2026") & a.paired
        return a[chosen & a.s.isin(CASH)] if cash else a[chosen]

    keys = KEY[:-1]
    all_pairs = subset(frame).drop_duplicates(keys)
    possible = subset(checked)
    usable = possible[possible.barrier.ne("missing")]
    grouped = usable.groupby(keys)[["earlier", "deep"]].max()
    return dict(
        pairs=len(all_pairs),
        with_interior=len(possible.drop_duplicates(keys)),
        checked=len(grouped),
        earlier=int(grouped.earlier.sum()),
        deep=int(grouped.deep.sum()),
        sides_checked=len(usable),
        sides_earlier=int(usable.earlier.sum()),
    )


def funded(portfolio, policy, version, checked):
    orders = portfolio[
        portfolio.policy.eq(policy) & portfolio.scenario.eq("normal") & portfolio.status.eq("sent")
    ].assign(version=version)
    if version == 17:
        orders = orders.assign(d=0)
    a = orders.merge(checked, on=KEY, validate="1:1", suffixes=("", "_path"))
    if not a.entry_s.eq(a.entry_s_path).all() or not a.reason.eq(a.reason_path).all():
        raise ValueError("Published portfolio differs from the tested side")
    a = a[a.barrier.ne("missing")]
    stops = a.barrier.eq("stop") & a.reason.ne("stop")
    return dict(
        orders=len(orders),
        checked=len(a),
        earlier=int(a.earlier.sum()),
        deep=int(a.deep.sum()),
        median_lead_s=float(a.lead.median()) if a.earlier.any() else None,
        first_stop_other_outcome=int(stops.sum()),
        first_stop_other_outcome_observed_net=round(float(a.loc[stops, "net"].sum()), 2),
    )


def run(home=Path("artifacts"), data=Path("data"), *, check=False):
    root = home / "model20"
    rows, output = root / "context.csv.gz", root / "context.json"
    paths = _read(home, 17, "paths")
    frame = panel(home, paths)
    candidates = interior(frame)
    evidence = pd.read_csv(rows) if check else collect(candidates, data)
    checked = reconcile(candidates, evidence)
    result = dict(
        scope="Earlier ES minute touches on frozen V16 wide and V17 normal paths. No repricing.",
        chronology=chronology(home, paths),
        training_for_2026=dict(
            wide=training(frame, checked, 16),
            cash=training(frame, checked, 17, True),
            all_hours=training(frame, checked, 17),
        ),
        funded={
            policy: funded(_read(home, version, "portfolio"), policy, version, checked)
            for policy, version in (("v15_wide", 16), ("wide_full", 16), ("breadth", 17))
        },
    )
    if check:
        if result != json.loads(output.read_text()):
            raise ArithmeticError("Published timing summary differs from the derived records")
    else:
        root.mkdir(parents=True, exist_ok=True)
        evidence.to_csv(rows, index=False, compression={"method": "gzip", "mtime": 0})
        output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="Check only the released derivatives.")
    print(json.dumps(run(check=cli.parse_args().check), indent=2, allow_nan=False))
