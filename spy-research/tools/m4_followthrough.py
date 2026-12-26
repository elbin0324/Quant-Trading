"""Score the next ES barrier after confirmation. No orders, exit choices or account state."""

import json
from collections import Counter
from math import ceil

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from quant.m2_sim import COST, USD, segment
from quant.m3_replay import days_from
from quant.m4_exits import TICK, _window
from quant.m4_replay import DATA, SPLIT, read_day

FAMILIES = ("reject", "break", "retest")
GROUPS = [f"{f}_{s}" for f in FAMILIES for s in ("outside", "cash")]
FIELDS = (
    "side",
    "atr",
    "strength",
    "band",
    "mem_count",
    "sweep",
    "failed_break",
    "approach_speed",
    "approach_eff",
    "touch_age",
    "hold_age",
    "dwell",
    "penetration",
    "extension",
    "retest_depth",
    "reaction_eff",
    "pressure_30",
    "reaction_vol_known",
    "reaction_vol",
    "has_room",
    "room_atr",
    "body",
    "wick",
    "compression",
    "vol_known",
    "vol_relative",
    "vol_pressure",
    "move_5",
    "move_15",
)


def barrier(event, t, p):
    """Use the first delayed mark as origin. Require an uninterrupted five-minute window."""
    i, s = event["i"], event["s"]
    if t[i] != s or p[i] != event["mark"]:
        raise ValueError("Signal and tape disagree")
    start = t.searchsorted(s + 6)
    limit = segment(s)
    if start == len(t) or t[start] + 300 >= limit:
        return None
    due = t[start] + 300
    end = t.searchsorted(due)
    if end == len(t) or t[end] >= limit or _window(t, p, i, end + 1, limit)[0] <= end:
        return None
    width = TICK * ceil(event["atr"] / TICK)
    move = event["side"] * (p[start + 1 : t.searchsorted(due, side="right")] - p[start])
    hits = np.flatnonzero(abs(move) >= width)
    return (int(np.sign(move[hits[0]])) if hits.size else 0), width


def collect(days):
    counts, rows = Counter(), []
    for day in days:
        data = read_day(day)
        counts.update(
            days=1, confirmed=data["stats"].get("confirmed", 0), cached=len(data["events"])
        )
        tape = np.load(DATA / "m2" / f"{day}.npy", allow_pickle=False)
        t, p = tape[:, 0].astype(int), tape[:, 1].copy()
        for e in data["events"]:
            z = barrier(e, t, p)
            if z is None:
                continue
            x = e["x"]
            group = 2 * FAMILIES.index(e["family"]) + x["cash"]
            rows.append([int(day[:7].replace("-", "")), group, *z, *(x[f] for f in FIELDS)])
    a = np.asarray(rows, dtype=float)
    counts["complete"] = len(a)
    counts["incomplete"] = counts["cached"] - len(a)
    month, group, label = a[:, :3].T.astype(int)
    features = np.column_stack((np.eye(len(GROUPS))[group], a[:, 4:]))
    return counts, month, group, label, a[:, 3], features


def loss(y, prob):
    """Return three-class and conditional hit-direction negative log likelihoods."""
    full = -np.log(prob[np.arange(len(y)), y + 1])
    directional = np.where(y != 0, full + np.log(prob[:, 0] + prob[:, 2]), np.nan)
    return full, directional


def intervals(month, values):
    """Resample calendar months jointly, retaining the original event weighting."""
    _, index = np.unique(month, return_inverse=True)
    n = index.max() + 1
    draw = np.random.default_rng(411).integers(n, size=(5000, n))
    result = {}
    for name, v in values.items():
        sums = np.bincount(index, weights=np.nan_to_num(v))
        nums = np.bincount(index, weights=np.isfinite(v).astype(float))
        means = sums[draw].sum(axis=1) / nums[draw].sum(axis=1)
        result[name] = np.quantile(means, [0.025, 0.975]).tolist()
    return result


def direction(prob):
    return prob[:, 2] / (prob[:, 0] + prob[:, 2])


@threadpool_limits.wrap(limits=1)
def study():
    days = sorted(days_from(DATA))
    train, _, groups, labels, _, features = collect(d for d in days if d < SPLIT)
    table = np.ones((len(GROUPS), 3))
    np.add.at(table, (groups, labels + 1), 1)
    table /= table.sum(axis=1, keepdims=True)
    scale = StandardScaler()
    fit_x = scale.fit_transform(features)
    model = LogisticRegression(C=0.01, max_iter=1000, tol=1e-8).fit(fit_x, labels)
    if model.classes_.tolist() != [-1, 0, 1]:
        raise ValueError("Expected reversal, neither and continuation in training")
    cut = np.quantile(direction(model.predict_proba(fit_x)), [0.2, 0.4, 0.6, 0.8])
    names = GROUPS + list(FIELDS)
    weights = model.coef_[2] - model.coef_[0]
    output = dict(
        training=train,
        quintile_edges=cut.tolist(),
        log_odds_per_sd=dict(zip(names, weights.tolist())),
    )

    test, month, group, y, width, x = collect(d for d in days if d >= SPLIT)
    prior = table[group]
    prob = model.predict_proba(scale.transform(x))
    base, base_d = loss(y, prior)
    full, direct = loss(y, prob)
    gross = USD * width * y
    forecast = USD * width * (prob[:, 2] - prob[:, 0])
    score = direction(prob)
    rank = np.searchsorted(cut, score, side="right") + 1
    hit = y != 0

    def summary(idx):
        both = idx & hit
        return dict(
            events=int(idx.sum()),
            continuation=int((idx & (y > 0)).sum()),
            reversal=int((idx & (y < 0)).sum()),
            neither=int((idx & ~hit).sum()),
            prior=base[idx].mean(),
            model=full[idx].mean(),
            prior_hit=base_d[both].mean(),
            model_hit=direct[both].mean(),
            predicted=score[both].mean(),
            observed=(y[both] > 0).mean(),
            weighted_rate=width[idx & (y > 0)].sum() / width[both].sum(),
            required_rate=0.5 + COST * idx.sum() / (2 * USD * width[both].sum()),
            forecast_gross=forecast[idx].mean(),
            gross=gross[idx].mean(),
            net=gross[idx].mean() - COST,
        )

    output.update(
        test=test,
        pooled=summary(month > 0),
        years={str(k): summary(month // 100 == k) for k in np.unique(month // 100)},
        families={f: summary(group // 2 == k) for k, f in enumerate(FAMILIES)},
        quintiles={str(k): summary(rank == k) for k in range(1, 6)},
        month_intervals=intervals(
            month,
            dict(
                loss_change=full - base,
                conditional_change=direct - base_d,
                gross=gross,
                top_fifth_gross=np.where(rank == 5, gross, np.nan),
            ),
        ),
    )
    return output


if __name__ == "__main__":
    print(json.dumps(study(), indent=2, allow_nan=False))
