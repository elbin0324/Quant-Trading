"""Fit and replay the exploratory continuation study from the V14 exports."""

import json
from collections import Counter

import numpy as np
import pandas as pd

from quant import m14_account as account
from quant.m2_sim import COST, USD
from quant.m5_panel import dump
from quant.m14_reaction import FEATURES, features
from tools.m14_study import OUT, csv, read

ID = account.ID
TERMS = ["const", *FEATURES]
INPUT = [*ID, "pts", "f_rule", "f_night", "f_cash", "f_breadth", "f_acceptance"]
LABEL = ["n_long_net", "n_short_net"]
PENALTY = 1600.0


def _design(rows, start, stop):
    if not rows.columns.is_unique or rows.duplicated(ID).any():
        raise ValueError("Duplicate column or event")
    days = pd.to_datetime(rows.date, format="%Y-%m-%d").to_numpy("datetime64[D]")
    if np.isnat(days).any() or (days < start).any() or (days >= stop).any():
        raise ValueError("Event outside the designated calendar window")
    if (
        rows[ID].isna().any().any()
        or not rows.d.isin([-1, 1]).all()
        or not rows.stage.isin([1, 2]).all()
        or not rows.f_rule.isin([-1, 1]).all()
        or not rows.pts.between(8, 20).all()
        or (rows.pts % 0.25).any()
        or (rows.s < 0).any()
        or (rows.s % 1).any()
        or (rows.s > rows.trigger).any()
        or not rows.trigger.between(0, 82799).all()
        or (rows.trigger % 1).any()
    ):
        raise ValueError("Expected a V14 level event with valid risk")
    x = features(rows[INPUT]).assign(const=1.0)[TERMS]
    if not x.index.equals(rows.index) or not np.isfinite(x.to_numpy(float)).all():
        raise ValueError("Invalid reaction inputs")
    return days, x.to_numpy(float)


def decision(reaction_r, rule, pts):
    """A negative continuation forecast always declines the opportunity."""
    rule, gross = np.asarray(rule), np.asarray(reaction_r, float)
    if (
        rule.shape != gross.shape
        or not np.isin(rule, [-1, 1]).all()
        or not np.isfinite(gross).all()
    ):
        raise ValueError("Invalid reaction direction or forecast")
    signed = np.maximum(0, gross) * rule
    _, side, _ = account.decision(signed, pts)
    return signed, side


def fit_predict(train, test, *, year):
    """Target only the reaction side. A missing opposite payoff is immaterial."""
    year = int(year)
    cutoff = np.datetime64(f"{year}-01-01")
    days, x = _design(train, np.datetime64("2020-01-01"), cutoff)
    _, live = _design(test, cutoff, np.datetime64(f"{year + 1}-01-01"))
    long, short = train[LABEL].to_numpy(float, na_value=np.nan).T
    net = np.where(train.f_rule == 1, long, short)
    known = np.isfinite(net)
    if np.isinf(net).any() or not known.any():
        raise ValueError("Expected known protected reaction outcomes")
    # One tick of gross P&L is $1.25, so a $3.72 round trip cannot settle at
    # exactly zero. The seed has net labels only. Both sides cancel together.
    cancel = (long == 0) & (short == 0)
    gross = np.where(cancel, 0.0, net + COST)
    target = gross[known] / (USD * train.pts.to_numpy(float)[known])
    slots = days[known].astype(int) * 48 + train.trigger.to_numpy(int)[known] // 1800
    groups, inverse, counts = np.unique(slots, return_inverse=True, return_counts=True)
    weight = 0.25 / counts[inverse]
    x = x[known]
    gram = x.T @ (weight[:, None] * x)
    rhs = x.T @ (weight * target)
    coef = np.linalg.solve(gram + PENALTY * np.eye(len(TERMS)), rhs)
    prediction = np.sum(live * coef, axis=1)
    if not np.isfinite(prediction).all():
        raise ArithmeticError("Invalid continuation forecast")
    _, side = decision(prediction, test.f_rule, test.pts)
    result = test[ID].assign(reaction_r=prediction, side=side)
    audit = dict(
        year=year,
        cutoff=str(cutoff),
        first=str(days[known].min()),
        latest=str(days[known].max()),
        input_n=len(train),
        n=len(target),
        unresolved=int((~known).sum()),
        canceled=int(cancel.sum()),
        days=len(np.unique(days[known])),
        slots=len(groups),
        weight=float(weight.sum()),
        features=TERMS,
        penalty=PENALTY,
        coef=coef.tolist(),
        xtwx=gram.tolist(),
        xtwy=rhs.tolist(),
        scored=len(test),
        approved=int(np.count_nonzero(side)),
    )
    return result, audit


def forecasts(seed, offers):
    """Omit all grid observations, including those that share a reaction time."""
    fields = INPUT + LABEL
    early = seed.loc[seed.s.notna(), fields]
    if (
        not early.date.str.startswith("2020").all()
        or not offers.f_rule.eq(offers.rule).all()
        or not offers.index.is_unique
        or offers.date.isna().any()
        or (offers.date < "2021").any()
    ):
        raise ValueError("Expected V14 seed and evaluation events")
    history = pd.concat([early, offers[fields]], ignore_index=True)
    results, fits = [], {}
    for year, now in offers.groupby(offers.date.str[:4]):
        train = history[history.date < year]
        row, fits[year] = fit_predict(train, now[INPUT], year=year)
        results.append(row)
    return pd.concat(results).loc[offers.index], fits


def replay(offers, forecast, days):
    if not forecast[ID].equals(offers[ID]):
        raise ValueError("Misaligned reaction scores")
    signed, side = decision(forecast.reaction_r, offers.f_rule, offers.pts)
    if not np.array_equal(side, forecast.side):
        raise ValueError("Mismatched reaction approval")
    panel = offers.assign(signed_r=signed, v14_side=side)
    ledgers, accounts, routing = [], {}, {}
    for scenario in account.SCENARIOS:
        log = []
        book = account.route(panel, "model", scenario, log=log).assign(policy="reaction")
        accounts[scenario] = account.summarize(book, days)
        routing[scenario] = dict(Counter(row["status"] for row in log))
        ledgers.append(book)
    summary = dict(
        scored=len(offers),
        approved=int(np.count_nonzero(side)),
        accounts=accounts,
        routing=routing,
        verdict=account.verdict(accounts),
    )
    return pd.concat(ledgers, ignore_index=True), summary


def run():
    from tools.m14_reaction_check import check

    offers, seed = read("offers"), read("seed")
    days = json.loads((OUT / "summary.json").read_text())["days"]
    scores, fits = forecasts(seed, offers)
    ledger, result = replay(offers, scores, days)
    result.update(fits=fits, check=check(offers, scores, days))
    csv(scores, "reaction")
    csv(ledger, "reaction-ledger")
    dump(OUT / "reaction.json", result)
    for name, stats in result["accounts"].items():
        print(name, result["approved"], stats["n"], stats["net"])


if __name__ == "__main__":
    run()
