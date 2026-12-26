"""One decision per contact. Pending plans, open positions and cooldowns reserve the account."""

import gzip
import json
from collections import Counter

import numpy as np
import pandas as pd

from .m2_sim import sessions
from .m4_account import daily_pnl, interval, stats
from .m6_exit import PLANS
from .m6_panel import BOOKS, META, OUT, PATH, STORE, read
from .m6_train import EV, KEY, NONFILLS, outcomes

POLICIES = ("engine", "rank", "fast", "ridge", "trees", *PLANS, *BOOKS)
SCENARIOS = {
    "normal": ("", 372),
    "fees": ("", 622),
    "delay": ("slow_", 372),
    "both": ("slow_", 622),
}
PAIRS = ("cash-shadow", "put-strike", "engine-touch", "engine-rank", "delay-touch", "reject-touch")
STAGES = {"development": (2021, 2022, 2023), "validation": (2024,), "final": (2025, 2026)}
COLUMNS = [
    "policy",
    "scenario",
    *META,
    "plan",
    *PATH,
    "risk",
    "cost",
    "net",
    "balance",
    "score",
    *EV,
]


def frames(years):
    a = read("events", years)
    forecast = read("pred", years)
    if not forecast[KEY].equals(a[KEY]):
        raise ValueError("Contact/forecast mismatch")
    np.testing.assert_allclose(outcomes(a), forecast[["y_" + k for k in PLANS]], rtol=0, atol=1e-10)
    b = read("controls", years)
    return pd.concat([a, forecast.drop(columns=KEY)], axis=1), b


def choose(a, name):
    if name in PLANS or name in BOOKS:
        return np.full(len(a), PLANS.index(name) if name in PLANS else 0, dtype=int), None
    if name not in POLICIES:
        raise ValueError("Unknown policy")
    fields = [name + "_" + k for k in PLANS] if name in ("trees", "ridge") else EV
    scores = a[fields].to_numpy(dtype=float)
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite estimate")
    take = scores[:, :2] if name == "fast" else scores
    idx = take.argmax(axis=1)
    if name not in ("fast", "rank"):
        idx[take.max(axis=1) <= 0] = -1
    return idx, scores


def account(a, name, scenario, choice):
    # Tick prices give exact cents. Reserve the maximum loss at contact,
    # before the fill and before the eventual stop width can be observed.
    plan, scores = choice
    pre, fee = SCENARIOS[scenario]
    times = a.s.to_numpy(dtype=int)
    dates = a.date.to_numpy()
    risk = np.rint(500 * a.pts.to_numpy(dtype=float)).astype(int) + fee
    facts = {
        j: {k: a[pre + PLANS[j] + "_" + k].to_numpy() for k in ("exit_s", "reason", "gross")}
        for j in np.unique(plan)
        if j >= 0
    }
    prev = None
    balance = 3000000
    chosen = []
    for i in np.flatnonzero(plan >= 0):
        if dates[i] != prev:
            if prev and dates[i] < prev:
                raise ValueError("Unordered dates")
            prev = dates[i]
            pnl = fills = ready = 0
        if times[i] < ready or fills >= 3 or balance < 2000000 or risk[i] > min(12000, 30000 + pnl):
            continue
        fact = facts[plan[i]]
        reason = fact["reason"][i]
        end = int(fact["exit_s"][i])
        if not times[i] < end <= 82800:
            raise ValueError("Execution clock")
        if reason == "skip":
            ready = end + 1
        elif reason in ("unresolved", "cancel"):
            ready = 82800
        else:
            if reason not in ("stop", "trail", "target", "time", "gap"):
                raise ValueError("Exit state")
            net = round(100 * fact["gross"][i]) - fee
            fills += 1
            pnl += net
            balance += net
            ready = 82800 if reason == "gap" else end + 300
        chosen.append(i)
    ix = np.asarray(chosen, dtype=int)
    selected = plan[ix]
    rows = a.iloc[ix][META].reset_index(drop=True)
    rows["policy"] = name
    rows["scenario"] = scenario
    rows["plan"] = np.asarray(PLANS)[selected]
    for k in PATH:
        values = np.empty(len(ix), dtype=object if k == "reason" else float)
        for j in facts:
            mask = selected == j
            values[mask] = a[pre + PLANS[j] + "_" + k].to_numpy()[ix[mask]]
        rows[k] = values
    rows["risk"] = risk[ix] / 100
    rows["cost"] = np.where(rows.reason.isin(NONFILLS), 0.0, fee / 100)
    rows["net"] = (rows.gross - rows.cost).round(2)
    rows["balance"] = (30000 + rows.net.fillna(0).cumsum()).round(2)
    rows["score"] = np.nan if scores is None else scores[ix, selected]
    rows[EV] = np.nan if scores is None else scores[ix]
    if abs(30000 + rows.net.sum() - balance / 100) > 0.001:
        raise ArithmeticError("Cash mismatch")
    return rows[COLUMNS]


def summary(rows, days):
    # Model 4 had unfilled cancellations but no explicit expired watch.
    r = rows.loc[rows.reason != "skip"]
    return dict(
        stats(r, days),
        attempts=len(rows),
        skips=int((rows.reason == "skip").sum()),
        cancelled=int((rows.reason == "cancel").sum()),
    )


def evidence(a, engine):
    scores = a[EV].to_numpy(float)
    i, j = np.unravel_index(scores.argmax(), scores.shape)
    best = {k: a[k].iat[i] for k in ("date", "s", "level", "mark")}
    closed = engine.loc[~engine.reason.isin(NONFILLS)]
    routing = dict(
        positive=int((scores.max(axis=1) > 0).sum()),
        peak=float(scores[i, j]),
        best=dict(**best, plan=PLANS[j], scores=scores[i].tolist()),
        selected=[int((engine.plan == k).sum()) for k in PLANS],
        fills=[int((closed.plan == k).sum()) for k in PLANS],
    )
    opportunities = {}
    labels = outcomes(a)
    for name in PLANS:
        reason = a[name + "_reason"]
        result = labels[name]
        opportunities[name] = dict(
            contacts=len(a),
            filled=int((~reason.isin(NONFILLS)).sum()),
            unresolved=int(result.isna().sum()),
            net=round(float(result.sum()), 2),
            per_touch=float(result.mean()),
        )
    return dict(opportunities=opportunities, routing=routing)


def simulate(period):
    years = STAGES[period]
    a, b = frames(years)
    days = [d for d in sessions() if int(d[:4]) in years]
    coverage = Counter()
    for y in years:
        coverage.update(json.loads((STORE / f"{y}.json").read_bytes()))
    table, pnl, annual, normal = {}, {}, {}, {}
    with gzip.GzipFile(str(OUT / f"{period}.csv.gz"), "wb", mtime=0, compresslevel=3) as handle:
        for name in POLICIES:
            panel = b.loc[b.book == name].reset_index(drop=True) if name in BOOKS else a
            choice = choose(panel, name)
            table[name] = {}
            for scenario in SCENARIOS:
                r = account(panel, name, scenario, choice)
                table[name][scenario] = summary(r, days)
                r.to_csv(handle, header=name == "engine" and scenario == "normal", index=False)
                if scenario == "normal":
                    normal[name] = r
                    pnl[name] = daily_pnl(r, days)
                    annual[name] = {
                        str(y): summary(
                            r.loc[r.date.str.startswith(str(y))],
                            [d for d in days if d.startswith(str(y))],
                        )
                        for y in years
                    }
    paired = {}
    for pair in PAIRS:
        left, right = pair.split("-")
        v = pnl[left] - pnl[right]
        paired[pair] = dict(
            net=round(float(v.sum()), 2), per_day=float(v.mean()), ci=interval(v, days)
        )
    return dict(
        days=days,
        table=table,
        paired=paired,
        coverage=dict(coverage),
        annual=annual,
        **evidence(a, normal["engine"]),
    )
