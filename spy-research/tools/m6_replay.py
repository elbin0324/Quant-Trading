"""Private, read-only Model 6 replay. Run only with trusted locally fitted pickles.

Check the historical fit windows, rescore shuffled feature-only shards and
reconstruct decisions from all contacts. Uses the fitted raw scorer and saved
execution paths. Independent of the production calibrator and portfolio loop.
"""

import numpy as np
import pandas as pd

from quant import m6_learn, m6_study, m6_train
from quant import m6_verify as audit
from quant.m6_panel import META, OUT, PATH, read
from quant.m6_verify import CONTROLS, EV, HALVES, PLANS, check

KEY = ["date", "s"]
YEARS = range(2020, 2027)
RAW = [f"{k}_{plan}" for k in ("mean", "ridge", "trees") for plan in PLANS]
ZERO = ("skip", "cancel")


def labels(a):
    """Reprice six alternatives independently from entry and exit marks."""
    values = {}
    for plan in PLANS:
        side = a.d if plan in ("break", "retest") else -a.d
        reason = a[plan + "_reason"]
        gross = (a[plan + "_exit"] - a[plan + "_entry"]) * side * 5
        gross[reason.isin(ZERO)] = 0
        np.testing.assert_array_equal(a[plan + "_side"], side)
        np.testing.assert_array_equal(a[plan + "_gross"], gross)
        check(gross.isna().equals(reason == "unresolved"), f"missing {plan} outcomes")
        values[plan] = (100 * gross - 372 * ~reason.isin(ZERO)) / 100
    return pd.DataFrame(values)


def coefficients(x, y, w):
    """Minimize the calibration quadratic over the simplex and its three edges."""
    g = x.T @ (w[:, None] * x) + 3600 * np.eye(2)
    c = x.T @ (w * y)
    points = [np.clip(c / g.diagonal(), 0, 1) * axis for axis in np.eye(2)]
    d = np.array([1.0, -1.0])
    share = np.clip(d @ (c - g[:, 1]) / (d @ g @ d), 0, 1)
    points.append(np.array([share, 1 - share]))
    free = np.linalg.solve(g, c)
    if min(free) >= 0 and sum(free) <= 1:
        points.append(free)
    return min(points, key=lambda v: v @ g @ v - 2 * c @ v)


def history(model, q, days, truth, past=None):
    """Training input counts, dates and calendar-weighted earlier outcomes per plan."""
    check(model["asof"] == q and model["n_train"] == len(days), f"sample {q}")
    check(model["trained_through"] == days.iloc[-1] < q, f"cutoff {q}")
    weights = np.exp2((days.to_numpy("datetime64[D]") - np.datetime64(q)).astype(int) / 730)
    means = []
    for name in PLANS:
        plan = model["plans"][name]
        y = truth[name].to_numpy()
        valid = np.isfinite(y)
        check(
            plan["n_train"] == valid.sum() and plan["trained_through"] == days[valid].iloc[-1],
            f"{q} {name}",
        )
        means.append(np.average(y[valid], weights=weights[valid]))
        if past is not None:
            m, r, t = (past[k + "_" + name].to_numpy()[valid] for k in ("mean", "ridge", "trees"))
            beta = coefficients(np.column_stack((r - m, t - m)), y[valid] - m, weights[valid])
            np.testing.assert_allclose(plan["beta"], beta, atol=1e-10, rtol=0)
    return means


def rescore(a):
    forecast = read("pred", YEARS)
    origin = a.date.searchsorted(HALVES[0])
    pd.testing.assert_frame_equal(forecast[KEY], a[KEY].iloc[origin:].reset_index(drop=True))
    y = labels(a)
    np.testing.assert_array_equal(forecast[["y_" + k for k in PLANS]], y.iloc[origin:])
    features = sorted(k for k in a if k.startswith("x_") and k != "x_hold_age")
    # A live in-band touch has no subsequent confirmation, dwell or reaction yet.
    post = "touch_age break_age retest_age dwell reaction_vol is_break is_reject is_retest sweep failed_break"
    check((a[["x_" + k for k in post.split()]] == 0).all().all(), "post-contact features")
    check(len(features) == 200 and np.isfinite(a[features]).all().all(), "touch predictors")
    for q, end in zip(HALVES, HALVES[1:] + ["2027-01-01"], strict=True):
        model, cal = m6_train.load(q)
        check(model["features"] == features, f"predictor columns {q}")
        i, j = a.date.searchsorted([q, end])
        saved = forecast.iloc[i - origin : j - origin]
        check(len(saved) and saved["asof"].eq(q).all(), f"forecast dates {q}")
        means = history(model, q, a.date.iloc[:i], y.iloc[:i])
        x = a.iloc[i:j][KEY + features]
        parts = [m6_learn.raw(model, x.iloc[k::5].iloc[::-1]) for k in range(5)]
        raw = pd.concat(parts).sort_index()[RAW].to_numpy()
        np.testing.assert_allclose(raw, saved[RAW], rtol=0, atol=1e-11)
        m, r, t = np.split(raw, 3, axis=1)
        np.testing.assert_allclose(m, np.broadcast_to(means, m.shape), rtol=0, atol=1e-10)
        if q == HALVES[0]:
            check(cal is None and saved[list(EV)].isna().all().all(), "initial raw-only fold")
            continue
        history(cal, q, a.date.iloc[origin:i], y.iloc[origin:i], forecast.iloc[: i - origin])
        u, v = np.array([cal["plans"][k]["beta"] for k in PLANS]).T
        ev = m + (r - m) * u + (t - m) * v
        np.testing.assert_allclose(ev, saved[list(EV)], rtol=0, atol=1e-11)
    print(
        f"{len(forecast):,} raw forecasts per plan in {len(HALVES)} fits, "
        f"{forecast.date.ge('2021').sum():,} calibrated per plan, {len(y):,} contact labels per plan."
    )
    return forecast


def actions(name, n, forecast):
    if name in PLANS or name in CONTROLS:
        return [name if name in PLANS else "touch"] * n, None
    keys = [name + "_" + k for k in PLANS] if name in ("ridge", "trees") else list(EV)
    scores = forecast[keys]
    choice = []
    for row in scores.itertuples(index=False, name=None):
        best = max(row[:2] if name == "fast" else row)
        active = name in ("rank", "fast") or best > 0
        choice.append(PLANS[row.index(best)] if active else None)
    return choice, scores.to_numpy()


def reconstruct(a, plans, prefix, fee):
    """Walk every opportunity, including abstentions and blocked watches."""
    facts = {
        k: tuple(a[prefix + k + "_" + f].to_numpy() for f in ("reason", "exit_s", "gross"))
        for k in set(plans)
        if k
    }
    day, capital = None, 3_000_000
    indices, balances = [], []
    for i, (d, s, atr, plan) in enumerate(zip(a.date, a.s, a.atr, plans, strict=True)):
        if d != day:
            day, opening, available, remaining = d, capital, 0, 3
        if plan is None or s < available or not remaining or capital < 2_000_000:
            continue
        budget = min(12_000, 30_000 + capital - opening)
        if max(12, np.ceil(8 * atr)) * 125 + fee > budget:
            continue
        reason, finish, gross = (field[i] for field in facts[plan])
        available = finish + 1
        if reason not in (*ZERO, "unresolved"):
            capital += round(100 * gross) - fee
            remaining -= 1
            available = finish + 300
        if reason in ("gap", "cancel", "unresolved"):
            available = 82800
        indices.append(i)
        balances.append(capital / 100)
    return indices, balances


def match(actual, a, plans, scores, scenario):
    prefix = "slow_" if scenario in ("delay", "both") else ""
    fee = 622 if scenario in ("fees", "both") else 372
    ix, balances = reconstruct(a, plans, prefix, fee)
    check(len(ix) == len(actual), "missing or extra attempts")
    if not ix:
        return
    picked = np.array([plans[i] for i in ix])
    np.testing.assert_array_equal(actual.plan, picked)
    np.testing.assert_array_equal(actual.balance, balances)
    pd.testing.assert_frame_equal(
        actual[META], a[META].iloc[ix].reset_index(drop=True), check_exact=True, check_dtype=False
    )
    if scores is not None:
        np.testing.assert_array_equal(actual[list(EV)], scores[ix])
        np.testing.assert_array_equal(actual.score, scores[ix, [PLANS.index(k) for k in picked]])
    for k in set(picked):
        mask = picked == k
        paths = a[[prefix + k + "_" + field for field in PATH]].iloc[np.array(ix)[mask]]
        paths.columns = PATH
        pd.testing.assert_frame_equal(
            actual.loc[mask, PATH].reset_index(drop=True),
            paths.reset_index(drop=True),
            check_dtype=False,
            check_exact=True,
        )


def portfolios(a, forecast):
    controls = read("controls", range(2021, 2027))
    for period, (begin, end) in audit.PERIODS.items():

        def subset(frame):
            i, j = frame.date.searchsorted([begin, str(int(end) + 1)])
            return frame.iloc[i:j]

        contacts, pred, books = map(subset, (a, forecast, controls))
        ledger = pd.read_csv(OUT / f"{period}.csv.gz", float_precision="round_trip")
        rows = ledger.groupby(["policy", "scenario"]).indices
        matched = 0
        for name in audit.POLICIES:
            source = books.loc[books.book == name] if name in CONTROLS else contacts
            plans, scores = actions(name, len(source), pred)
            for key in audit.SCENARIOS:
                saved = ledger.iloc[rows.get((name, key), [])].reset_index(drop=True)
                try:
                    match(saved, source, plans, scores, key)
                except (ValueError, AssertionError) as exc:
                    raise AssertionError(f"{period} {name} {key}: {exc}") from exc
                matched += len(saved)
        check(matched == len(ledger), "unexpected ledger groups")
        print(
            f"{period}  {len(contacts):,} contacts, {len(books):,} controls, {matched:,} matched attempts."
        )


if __name__ == "__main__":
    m6_study.check()
    main = read("events", YEARS)
    predictions = rescore(main)
    portfolios(main, predictions)
