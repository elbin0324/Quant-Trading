"""Explain the frozen Model 9 participation rate. No alternative orders or files."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD
from quant.m9_account import COST
from quant.m9_exit import EXITS

OUT = Path("artifacts/model9")
KEYS = ["date", "trigger", "s", "plan"]
BASE = ["p_base", "win_base", "loss_base", "ev_base"]


def show(label, rows):
    print("\n" + label)
    frame = pd.DataFrame.from_dict(rows, orient="index")
    print(frame.to_string(float_format=lambda x: f"{x:.6f}"))


def read_signals(name):
    columns = set(KEYS + BASE + [f"ev_{k}" for k in EXITS])
    columns.update("side family z_pts window choice joint joint_limit rule ev_simple year".split())
    return pd.read_csv(
        OUT / f"{name}.csv.gz", usecols=columns.__contains__, float_precision="round_trip"
    )


def distribution(values, dates):
    above = values > COST
    return dict(
        signals=len(values),
        mean=values.mean(),
        sd=values.std(ddof=0),
        p99=values.quantile(0.99),
        maximum=values.max(),
        positive=(values > 0).sum(),
        above_cost=above.sum(),
        dates=dates[above].nunique(),
    )


def parts(a):
    p, w, loss = a.p_base, a.win_base, a.loss_base
    probability = (p - 0.5) * (w + loss)
    payoff = 0.5 * (w - loss)
    np.testing.assert_allclose(probability + payoff, a.ev_base, rtol=0, atol=1e-10)
    required = (loss + COST) / (w + loss)
    direction = np.log(p / (1 - p))
    size = np.log(w / loss)
    hurdle = np.log1p(COST / loss) - np.log1p(-COST / w)
    np.testing.assert_array_equal(direction + size > hurdle, a.ev_base > COST)
    return dict(
        p=p.mean(),
        sd_p=p.std(ddof=0),
        needed=required.mean(),
        hit_part=probability.mean(),
        size_part=payoff.mean(),
        correlation=probability.corr(payoff),
        logit_sd=direction.std(ddof=0),
        ratio_sd=size.std(ddof=0),
        sum_sd=(direction + size).std(ddof=0),
        mean_hurdle=hurdle.mean(),
        min_gap=(hurdle - direction - size).min(),
    )


def public():
    a = read_signals("offers")
    summary = json.loads((OUT / "summary.json").read_text())
    annual = {
        y: r
        for stage in summary["periods"].values()
        for y, r in stage["joint"]["normal"]["annual"].items()
    }
    if not a.choice.eq("base").all() or not a.joint.equals(a.ev_base):
        raise ValueError("This explanation assumes the frozen all-base choices")
    rows, decomposition = {}, {}
    for year, q in a.groupby(a.date.str[:4]):
        fit = json.loads((OUT / "fits" / f"{year}.json").read_text())
        gains = [v["gain"] for by_setup in fit["paired"].values() for v in by_setup.values()]
        if len(gains) != 35 or max(gains) > 0:
            raise ValueError("Unexpected paired gate")
        rows[year] = dict(
            **distribution(q.joint, q.date),
            positive_limit=(q.joint_limit > 0).sum(),
            screened=(q.joint - COST > q.joint_limit).sum(),
            filled=annual[year]["trades"],
        )
        decomposition[year] = parts(q)
    show("Annual gross forecasts and counts", rows)
    show("Probability and magnitude contributions", decomposition)
    recent = a[a.date >= "2025"]
    cash = recent.trigger.between(55800, 79200, inclusive="left")
    groups = {"all": recent, "cash": recent[cash], "outside_cash": recent[~cash]}
    groups.update({f"window_{k}": q for k, q in recent.groupby("window")})
    groups.update({k: q for k, q in recent.groupby("family")})
    show("2025–26 gross forecasts", {k: distribution(q.joint, q.date) for k, q in groups.items()})
    raw = recent[["ev_" + k for k in EXITS]]
    comparisons = {
        **dict(raw.items()),
        "simple": recent.ev_simple,
        "rule": recent.rule,
        "largest": raw.max(axis=1),
    }
    show(
        "2025–26 before exit selection",
        {k: distribution(v, recent.date) for k, v in comparisons.items()},
    )
    ledger = pd.read_csv(OUT / "ledger.csv.gz", float_precision="round_trip")
    orders = ledger[
        (ledger.policy == "joint") & (ledger.scenario == "normal") & (ledger.date >= "2025")
    ]
    qualified = recent.loc[recent.joint > COST, KEYS + ["side", "z_pts", *BASE, "joint_limit"]]
    pd.testing.assert_frame_equal(
        orders[KEYS].reset_index(drop=True), qualified[KEYS].reset_index(drop=True)
    )
    trade = qualified.merge(orders[KEYS + ["entry", "exit", "net"]], on=KEYS, validate="one_to_one")
    trade["needed"] = (trade.loss_base + COST) / (trade.win_base + trade.loss_base)
    print("\nRecent signals clearing costs and matched fills")
    print(trade.to_string(index=False))
    matched = summary["calibration"]["final"]["overall"]["base"]
    print("\nMatched base outcomes", matched, "RMSE", np.sqrt(matched["mse"]))
    return a


def solve(x, y, weights, ridge, binary=False):
    """Independent minimum-norm Newton solve. Setup indicators are redundant without ridge."""
    w = weights / weights.sum()
    m = w @ y
    coef = np.zeros(x.shape[1])
    coef[0] = np.log(m / (1 - m) if binary else m)
    penalty = np.full(len(coef), ridge * m * (1 - m if binary else 1))
    penalty[0] = 0
    for _ in range(40):
        eta = x @ coef
        fitted = 1 / (1 + np.exp(-eta)) if binary else np.exp(eta)
        gradient = x.T @ (w * (fitted - y)) + penalty * coef
        if np.max(abs(gradient)) < 1e-10:
            return coef
        weight = w * fitted * (1 - fitted if binary else 1)
        hessian = x.T @ (weight[:, None] * x) + np.diag(penalty)
        step = np.linalg.lstsq(hessian, gradient, rcond=1e-12)[0]
        coef -= step / max(1, np.max(abs(x @ step)) / 2)
    raise ArithmeticError("Sensitivity fit did not converge")


def coefficients(x, y, w, ridge):
    win = y > 0
    return np.column_stack(
        [
            solve(x, win.astype(float), w, ridge, True),
            solve(x[win], y[win], w[win], ridge),
            solve(x[~win], -y[~win], w[~win], ridge),
        ]
    )


def history():
    """Read trigger geometry for all dates and training labels through September 2025."""
    import duckdb

    from tools.m9_events import load
    from tools.m9_paths import filename

    years = range(2020, 2027)
    a = load(years)
    with duckdb.connect(config={"threads": 1}) as db:
        paths = db.read_parquet([str(filename(y, 6)) for y in years])
        order = ",".join(KEYS)
        stops = paths.project(order + ",stop_stop_pts,stop_clipped").order(order).df()
        fields = ["base_gross", *(k + "_reason" for k in EXITS)]
        labels = (
            paths.filter("date < '2025-10-01'").project(",".join(KEYS + fields)).order(order).df()
        )
    if not a[KEYS].equals(stops[KEYS]) or not a.iloc[: len(labels)][KEYS].equals(labels[KEYS]):
        raise ValueError("History alignment")
    a["struct_pts"] = stops.stop_stop_pts
    a["struct_capped"] = stops.stop_clipped
    return a, labels


def sensitivities(live):
    from quant.m9_learn import HALF_LIFE, RIDGE, _design

    a, labels = history()
    cal = read_signals("calibration")
    results = {}
    for year in (2025, 2026):
        fit = json.loads((OUT / "fits" / f"{year}.json").read_text())
        cutoff = f"{year - 1}-10-01"
        lo, hi = a.date.searchsorted([cutoff, str(year + 1)])
        keep = ~labels.iloc[:lo].filter(like="_reason").isin(["cancel", "unresolved"]).any(axis=1)
        train = a.iloc[:lo].loc[keep]
        y = labels.iloc[:lo].base_gross[keep].to_numpy() / (USD * train.z_pts.to_numpy())
        age = (np.datetime64(cutoff) - train.date.to_numpy("datetime64[D]")).astype(int)
        crowding = 1 / np.sqrt(train.z_recent.to_numpy())
        test = a.iloc[lo:hi]
        archived = pd.concat(
            [cal[cal.year == year], live[live.date.str[:4] == str(year)]], ignore_index=True
        )
        if len(train) != fit["n"] or not test[KEYS].reset_index(drop=True).equals(archived[KEYS]):
            raise ValueError("Training, Q4 or test misalignment")
        for name, ridge, decay in (
            ("registered", RIDGE, True),
            ("no_ridge", 0, True),
            ("no_decay", RIDGE, False),
        ):
            weights = crowding * (np.exp2(-age / HALF_LIFE) if decay else 1)
            spec, x = _design(train, True, weights=weights)
            coef = coefficients(x, y, weights, ridge)
            _, z = _design(test, True, spec=spec)
            eta, log_win, log_loss = (z @ coef).T
            unit = USD * test.z_pts.to_numpy()
            p = 1 / (1 + np.exp(-eta))
            win, loss = unit * np.exp(log_win), unit * np.exp(log_loss)
            ev = p * win - (1 - p) * loss
            if name == "registered":
                reference = np.column_stack(
                    [fit["models"]["base"][k]["coef"] for k in ("p", "win", "loss")]
                )
                np.testing.assert_allclose(coef, reference, atol=1e-10, rtol=0)
                np.testing.assert_allclose(
                    np.column_stack([p, win, loss, ev]), archived[BASE], atol=1e-9, rtol=0
                )
                print(
                    f"\n{year} matched all base coefficients and {len(test):,} Q4 and evaluation forecasts."
                )
                for i in np.flatnonzero((test.date.to_numpy() >= str(year)) & (ev > COST)):
                    terms = pd.DataFrame(
                        z[i, :, None] * coef, index=spec["terms"], columns=["p", "win", "loss"]
                    )
                    terms["sum"] = terms.p + terms.win - terms.loss
                    print("Terms for the qualifying signal, log scale")
                    print(terms.to_string(float_format=lambda n: f"{n:.6f}"))
            current = test.date[test.date >= str(year)]
            values = pd.Series(ev, index=test.index).loc[current.index]
            results[f"{year}_{name}"] = distribution(values, current)
    show("Baseline sensitivity, no trading simulations", results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--sensitivities", action="store_true", help="Also use private training panels"
    )
    args = cli.parse_args()
    offers = public()
    if args.sensitivities:
        sensitivities(offers)
