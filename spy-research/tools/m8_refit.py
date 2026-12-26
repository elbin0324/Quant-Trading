"""Independent BFGS refit of Model 8 using stored causal panels and option maps."""

import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

DATA = Path("artifacts/m8_private")
OPT = DATA / "option_maps"
MODELS = Path("artifacts/model8/fits")
ROOT = MODELS.parent
BASE = ["clock", "trend", "reaction"]
LAYERS = ["unsigned", "signed", "changes"]
ALL = BASE + LAYERS
PLANS = ["sweep", "reject", "break", "retest"]
KEYS = ["date", "trigger", "s", "plan"]


def options(a):
    """Independent mapping by scheduled release and strike, using precomputed arrays."""
    calendar = set(json.loads((OPT / "manifest.json").read_text())["days"])
    buckets = ["zero", "week", "term"]
    by_size = ["o_zero"] + [f"o_{k}_{v}" for k in buckets for v in ("pull", "test", "size")]
    by_mix = [f"o_{k}_{v}" for k in buckets for v in ("mix", "local", "response")]
    by_time = [f"o_{k}_{v}" for k in buckets for v in ("revalue", "revision", "turn")]
    fields = by_size + by_mix + by_time
    out = np.zeros((len(a), 2 + len(fields)))
    for day, q in a.groupby("date", sort=False):
        if day not in calendar:
            continue
        with np.load(OPT / f"{day}.npz", allow_pickle=False) as z:
            strike = z["strikes"]
            book = {slot: (basis, v) for slot, basis, v in zip(z["slots"], z["basis"], z["values"])}
            assert str(z["older"]) < str(z["recent"]) < day
            assert (z["stamps"] + 2 < 55800 + 300 * z["slots"] + 2).all()
        q = q[(q.trigger >= 56102) & (q.trigger < 79200)]
        for stamp, subset in q.groupby((q.trigger - 55802) // 300):
            if stamp not in book:
                continue
            basis, v = book[stamp]
            before = book.get(stamp - 1, book[stamp])[1]
            curr_total = v.sum()
            prev_total = before.sum()
            weights = (v[:, :, 0] + v[:, :, 1]) / curr_total
            balance = (v[:, :, 0] - v[:, :, 1]) / curr_total
            old_weights = before.sum(axis=2)
            old_balance = before[:, :, 0] - before[:, :, 1]
            side = np.where(subset.plan.isin(["break", "retest"]), subset.d, -subset.d)
            width = np.maximum(2.5, 2 * subset.atr.to_numpy())[:, None]
            price = strike * 10 + basis
            at = np.exp(-(((price - subset.price.to_numpy()[:, None]) / width) ** 2) / 2)
            loc = (price - subset.trigger_mark.to_numpy()[:, None]) / (2 * width)
            pull = loc * np.exp(-(loc**2) / 2)
            z = dict(o_zero=int(v[0].sum() > 0))
            for j, b in enumerate(buckets):
                mix = balance[j].sum()
                name = f"o_{b}_"
                z[name + "pull"] = pull @ weights[j]
                z[name + "test"] = (at @ weights[j]) * side
                z[name + "size"] = side * np.log1p(v[j].sum() / 1000)
                z[name + "mix"] = mix
                z[name + "local"] = at @ balance[j]
                z[name + "response"] = mix * side
                z[name + "revalue"] = (
                    side
                    * (at @ (v[j].sum(axis=1) - old_weights[j]))
                    * 2
                    / (curr_total + prev_total)
                )
                z[name + "revision"] = (
                    (at @ (curr_total * balance[j] - old_balance[j]))
                    * 2
                    / (curr_total + prev_total)
                )
                z[name + "turn"] = mix - old_balance[j].sum() / prev_total
            ids = subset.index
            out[ids, 0] = 1
            out[ids, 1] = int(stamp - 1 in book)
            for pos, key in enumerate(fields):
                out[ids, pos + 2] = z[key]
    return pd.DataFrame(out, columns=["o_known", "o_prev", *fields])


def design(a):
    t = a.trigger
    d = a.d
    width = np.ceil(np.clip(a.atr * 6, 6, 20) * 4) / 4
    np.testing.assert_array_equal(width, a.z_pts)
    closing = np.where((a.date < "2021-06-28") & (t < 81000), 80100, 82800)
    clock = {
        "pre": t < 55800,
        "morning": (t >= 55800) & (t < 66600),
        "late": (t >= 75600) & (t < 79200),
        "opening": (t >= 55800) & (t < 59400),
        "distance": np.log(width),
        "width": np.log(a.atr),
        "remaining": np.minimum(90, (closing - t - 36) / 60),
    }
    for k in (1, 2, 3):
        clock[f"sin{k}"] = np.sin(np.pi * t * k / 43200)
        clock[f"cos{k}"] = np.cos(np.pi * t * k / 43200)
    trend = {**clock}
    for delay in (60, 300, 1800, 5400):
        for k in ("es", "eff", "flow", "gap", "agree", "vwap"):
            trend[f"{k}{delay}"] = a[f"m_{k}{delay}"]
    trend.update(
        prior=a.m_from_prior,
        opening_move=a.m_from_open,
        first_hour_move=clock["opening"] * a.m_es1800,
        late_drift=clock["late"] * a.m_from_prior,
        tech=a.m_nq300,
        small=a.m_rty300,
        surge=a.m_es300 * np.log1p(a.x_market_clock_vol),
    )
    reaction = {**trend}
    follow = a.plan.isin(["break", "retest"])
    side = np.where(follow, d, -d)
    for k in PLANS:
        reaction[k + "_side"] = side * (a.plan == k)
        reaction[k + "_trend"] = a.m_es1800 * (a.plan == k)
    for k, v in {
        "impulse": "move",
        "final_move": "move_15",
        "efficiency": "efficiency",
        "recoil": "recoil",
        "penetration": "through",
        "duration": "hold_seconds",
        "wick": "candle_wick",
        "body": "candle_body",
        "close": "candle_close",
        "pressure": "pressure",
        "fast_pressure": "pressure_15",
        "absorption": "absorption",
    }.items():
        reaction[k] = d * a["r_" + v]
    for k, v in {
        "compression": "compression",
        "ma": "has_ma",
        "confluence": "strength",
        "competition": "rival_strength",
        "previous_volume": "mem_vol_change",
        "previous_recovery": "mem_recovery_rate",
        "previous_wick": "mem_mean_wick",
        "previous_displacement": "mem_decay",
    }.items():
        reaction[k] = side * a["x_" + v]
    room = np.maximum(0, a.x_room - (a.trigger_mark - a.mark) * d)
    reaction.update(
        dwell=side * a.r_band_time,
        retests=side * np.log1p(a.r_returns),
        volume=side * np.log1p(a.x_market_clock_vol),
        churn=side * a.r_reversals,
        drive=d * a.x_approach_eff,
        forward_space=np.where(follow & (a.x_has_room == 1), d * np.log1p(room / width), 0),
        no_obstacle_seen=np.where(follow & (a.x_has_room == 0), d, 0),
        count=side * np.log1p(a.x_mem_count),
        same=side * np.log1p(a.x_mem_same),
        opposing_trend=np.where(a.m_es1800 * side < 0, -a.m_es1800, 0),
        aligned_trend=np.where(a.m_es1800 * side > 0, a.m_es1800, 0),
        breadth=side * np.sign(a.m_nq1800) * np.sign(a.m_rty1800),
        fear=a.m_fear300,
        vix_trend=a.m_vix_z * a.m_es1800,
        skew_pressure=a.m_skew_z * a.m_flow300,
        vvix_trend=a.m_vvix_z * a.m_es1800,
        gap_risk=a.m_vxn_ratio_z * a.m_gap1800,
        breadth_risk=a.m_rvx_ratio_z * a.m_agree1800,
    )
    return {k: pd.DataFrame(v, dtype=float) for k, v in zip(BASE, [clock, trend, reaction])}


def maxerr(x, y):
    return float(np.max(abs(np.asarray(x) - np.asarray(y))))


def solve(spec, x, ids, y, w, *, size=False, offset=None):
    z = x[spec["fields"]].to_numpy()
    assert len(ids) == spec["n"]
    mean = np.average(z[ids], axis=0, weights=w)
    var = np.average(np.square(z[ids] - mean), axis=0, weights=w)
    std = np.sqrt(var)
    std[std <= 1e-8] = 1
    a = np.minimum(4, np.maximum(-4, (z - mean) / std))
    center = np.average(a[ids], axis=0, weights=w)
    a = a - center
    known = np.array(spec["coef"])
    if offset is None:
        a = np.c_[np.ones(len(a)), a]
        penalty = np.full(a.shape[1], 0.05)
        penalty[0] = 0
        known = np.r_[spec["intercept"], known]
        offset = np.zeros(len(y))
    else:
        penalty = np.full(a.shape[1], 0.1)
    Z = a[ids]
    p = w / w.sum()

    def objective(beta):
        logits = offset + Z @ beta
        cumulant = np.exp(logits) if size else np.logaddexp(0, logits)
        derivative = cumulant if size else expit(logits)
        return np.dot(p, cumulant - y * logits) + 0.5 * np.dot(penalty, beta * beta), (
            (derivative - y) * p
        ) @ Z + penalty * beta

    opt = minimize(
        objective,
        np.zeros(a.shape[1]),
        method="BFGS",
        jac=True,
        options=dict(gtol=1e-11, maxiter=500),
    )
    m = dict(
        n=len(y),
        mean=maxerr(mean, spec["mean"]),
        scale=maxerr(std, spec["scale"]),
        center=maxerr(center, spec["center"]),
        coef=maxerr(opt.x, known),
        score=float(np.max(abs(opt.jac))),
        stored_score=float(np.max(abs(objective(known)[1]))),
        objective=abs(float(opt.fun - objective(known)[0])),
    )
    assert m["score"] < 1e-7 and m["stored_score"] < 1e-7, (opt.message, m)
    return a @ opt.x, m


def fit(year, a, X, o, pred):
    begin = pd.Timestamp(year - 1, 10, 1)
    age = (begin - pd.to_datetime(a.date)).dt.days.to_numpy()
    known = (age > 0) & a.gross.notna()
    model = json.loads((MODELS / f"{year}.json").read_text())
    assert a.date[known].max() == model["latest"] and model["cutoff"] == str(begin.date())
    r = 5 * a.z_pts.to_numpy()
    y = a.gross.to_numpy() / r
    n = np.empty(len(a), dtype=int)
    for _, q in a.groupby("date", sort=False):
        seen = []
        for stamp, g in q.groupby("trigger"):
            seen = [t for t in seen if stamp - t < 1800] + [stamp] * len(g)
            n[g.index] = len(seen)
    np.testing.assert_array_equal(n, a.z_recent.to_numpy())
    w = np.exp((-np.log(2) / 730) * age) / np.sqrt(n)
    up = (y > 0).astype(int)
    ids = np.flatnonzero(known)
    result = {}
    mag, result["magnitude"] = solve(
        model["magnitude"], X["clock"], ids, abs(y[ids]), w[ids], size=True
    )
    mu = np.exp(mag.clip(-4, 1))
    eva = (a.date >= str(year)) & (a.date < str(year + 1))
    cal = (age <= 0) & (a.date < str(year + 1))
    check = a.loc[eva, KEYS].reset_index(drop=True)
    assert check.equals(pred[KEYS])
    result["magnitude"]["OOS"] = maxerr(pred.magnitude, mu[eva])
    frame = a.loc[
        eva,
        [
            *KEYS,
            "z_pts",
            "d",
            "m_es1800",
            "gross",
            "slow_gross",
            "reason",
            "slow_reason",
            "exit_s",
            "slow_exit_s",
        ],
    ].reset_index(drop=True)
    frame["o_known"] = o.loc[eva, "o_known"].to_numpy()
    frame["o_prev"] = o.loc[eva, "o_prev"].to_numpy()
    frame["window"] = np.digitize(frame.trigger, [55800, 66600])
    frame["rank"] = frame.plan.apply(PLANS.index)
    for k in ALL:
        if k in BASE:
            eta, result[k] = solve(model[k], X[k], ids, up[ids], w[ids] * abs(y[ids]))
        else:
            mask = o.o_prev == 1 if k == "changes" else o.o_known == 1
            m = np.flatnonzero(known & mask)
            diff, result[k] = solve(model[k], o, m, up[m], w[m] * abs(y[m]), offset=eta[m])
            eta = eta + np.where(mask, diff, 0)
        prob = expit(eta)
        dollar = r * mu * (2 * prob - 1)
        keys = check.assign(window=pred.window)
        result[k]["q"] = maxerr(pred["q_" + k], prob[eva])
        result[k]["dollar"] = maxerr(pred[k], dollar[eva])
        q = a.loc[cal, ["date", "trigger"]].assign(score=abs(dollar[cal]) - 3.72)
        q["window"] = np.digitize(q.trigger, [55800, 66600])
        limits = {}
        for t, group in q.groupby("window"):
            past = []
            for day, g in group.groupby("date"):
                if day >= str(year):
                    assert len(past) >= 20
                    limits[(day, t)] = max(0, np.percentile(past[-63:], 25))
                past.append(g.score.max())
        live = np.array([limits[key] for key in zip(keys.date, keys.window)])
        result[k]["limit"] = maxerr(live, pred[k + "_limit"])
        result[k]["changed_pass"] = int(
            np.count_nonzero(
                (abs(dollar[eva]) - 3.72 > live) != (abs(pred[k]) - 3.72 > pred[k + "_limit"])
            )
        )
        frame[k] = dollar[eva]
        frame["q_" + k] = prob[eva]
        frame["limit_" + k] = live
    return result, frame


def replay(frame, stage):
    report = json.loads((DATA / f"{stage}.json").read_text())
    book = pd.read_csv(DATA / f"{stage}-ledger.csv.gz", float_precision="round_trip")
    counts = {}
    for name in ALL + ["long", "cue", "drift"]:
        control = name not in ALL
        policy = "reaction" if control else name
        q = frame.copy()
        q["score"] = q[policy].abs() - 3.72
        q["side"] = np.sign(q[policy])
        if name == "long":
            q["side"] = 1
        if name == "cue":
            q["side"] = np.where(q.plan.isin(["break", "retest"]), q.d, -q.d)
        if name == "drift":
            q["side"] = np.sign(q.m_es1800)
        q = q[(q.side != 0) & (q.score > q["limit_" + policy])].sort_values(
            ["date", "trigger", "score", "s", "rank"], ascending=[True, True, False, True, True]
        )
        for scenario in ["normal"] if control else ["normal", "fees", "delay", "both"]:
            high = scenario in ("fees", "both")
            slow = scenario in ("delay", "both")
            fee = 622 if high else 372
            cash = 3000000
            ledger = []
            for day, g in q.groupby("date", sort=False):
                open_window = 0
                spent = 0
                used = []
                for a in g.itertuples():
                    if a.s < open_window or a.window in used or cash < 2000000:
                        continue
                    if 500 * a.z_pts + fee > min(12000, 30000 + spent):
                        continue
                    reason = a.slow_reason if slow else a.reason
                    amount = a.slow_gross if slow else a.gross
                    exit_s = a.slow_exit_s if slow else a.exit_s
                    if reason in ("cancel", "unresolved"):
                        open_window = 90000
                        net = 0
                    else:
                        net = round(100 * a.side * amount) - fee
                        cash += net
                        spent += net
                        used.append(a.window)
                        open_window = 90000 if reason == "gap" else exit_s + 300
                    ledger.append((day, a.trigger, a.s, a.plan, a.side, cash / 100, exit_s))
            saved = book[(book.policy == name) & (book.scenario == scenario)]
            expected = list(
                saved[[*KEYS, "side", "balance", "exit_s"]].itertuples(index=False, name=None)
            )
            assert ledger == expected, (name, scenario, len(ledger), len(expected))
            assert round((cash - 3000000) / 100, 2) == report["stats"][name][scenario]["net"]
            counts[name + "_" + scenario] = len(ledger)
    effects = {}
    for key, parent in zip(ALL, ["null"] + ALL[:-1]):
        a = frame[frame.gross.notna()]
        if key in LAYERS:
            a = a[a["o_prev" if key == "changes" else "o_known"] == 1]
        normalized = a.gross / (a.z_pts * 5)
        actual = normalized > 0
        prev_p = 0.5 if parent == "null" else a["q_" + parent]
        prev_g = 0 if parent == "null" else a[parent] / (a.z_pts * 5)
        p = a["q_" + key]
        pred = a[key] / (a.z_pts * 5)
        direction = float(
            np.average((p - actual) ** 2 - (prev_p - actual) ** 2, weights=abs(normalized))
        )
        payoff = float(np.mean((pred - normalized) ** 2 - (prev_g - normalized) ** 2))
        ref = report["evidence"]["comparisons"][key]["matched"]
        assert ref["n"] == len(a) and ref["days"] == a.date.nunique()
        effects[key] = {
            "direction": abs(ref["direction"] - direction),
            "payoff": abs(ref["payoff"] - payoff),
        }
    return dict(attempts=counts, mismatches=0, effects=effects)


def audit():
    if not __debug__:
        raise RuntimeError("Run validation with assertions enabled")
    with duckdb.connect(config={"threads": 1}) as db:
        a = (
            db.read_parquet([str(DATA / f"{k}.parquet") for k in range(2020, 2027)])
            .order(",".join(KEYS))
            .df()
        )
        X = design(a)
        o = options(a)
        print("Reconstructed", len(a), "candidate rows", int(o.o_known.sum()), "mapped", flush=True)
        results = {}
        accounts = {}
        for stage, years in {
            "development": [2021, 2022, 2023],
            "validation": [2024],
            "final": [2025, 2026],
        }.items():
            frames = []
            for yr in years:
                pred = db.read_parquet(str(DATA / f"{yr}-pred.parquet")).order(",".join(KEYS)).df()
                results[str(yr)], frame = fit(yr, a, X, o, pred)
                frames.append(frame)
                delta = max(v.get("dollar", 0) for v in results[str(yr)].values())
                conflicts = sum(v.get("changed_pass", 0) for v in results[str(yr)].values())
                print(
                    yr,
                    "max forecast difference",
                    delta,
                    "screen differences",
                    conflicts,
                    flush=True,
                )
                assert conflicts == 0 and delta < 0.001
            obs = replay(pd.concat(frames, ignore_index=True), stage)
            for effect in obs["effects"].values():
                assert max(effect.values()) < 1e-7
            print(stage, "verified orders", sum(obs["attempts"].values()), flush=True)
            accounts[stage] = obs
        return dict(fits=results, replays=accounts)


if __name__ == "__main__":
    from threadpoolctl import threadpool_limits

    with threadpool_limits(1):
        result = audit()
    (ROOT / "refit.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
