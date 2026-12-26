"""Explore one alternative direction forecast on the original Model 13 approvals."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m13_account as account
from quant.m4_account import daily_pnl, fills
from quant.m5_panel import dump
from tools.m13_challenge import DRAWS, ID, SCENARIOS, SEED, Months, _panel

PRIOR = [*ID, "prior_long", "blend_long", "prior_side"]


def join(offers, prior):
    """Require one probability per historical decision. Check market orientation and ties."""
    a = offers.merge(prior[PRIOR], on=ID, how="left", validate="one_to_one")
    if (
        len(a) != len(prior)
        or not a.d.isin([-1, 1]).all()
        or not a.p_follow.between(0, 1).all()
        or not a.prior_long.between(0, 1).all()
    ):
        raise ValueError("Expected one valid market forecast for every opportunity")
    original = np.where(a.d == 1, a.p_follow, 1 - a.p_follow)
    p = (a.prior_long.to_numpy() + original) / 2
    side = np.where(p == 0.5, a.best_side, np.sign(p - 0.5))
    if not np.array_equal(a.blend_long, p) or not np.array_equal(a.prior_side, side):
        raise ValueError("Inconsistent probability blend or side")
    return a


def _fixed(a, m, mask):
    """Keep V13 entry times, allowing long and short stops to give different exits."""
    long, short = a.long_net.to_numpy(), a.short_net.to_numpy()
    paired = mask & np.isfinite(long) & np.isfinite(short)
    switched = paired & a.best_side.ne(a.prior_side).to_numpy()
    primary = a.net.to_numpy()
    rule = np.where(a.rule == 1, long, short)
    blend = np.where(a.prior_side == 1, long, short)
    delta = blend - primary
    values = dict(primary=primary, blend=blend, vs_primary=delta)
    # Changes in gross and net coincide at fixed entries with common costs.
    return {
        **m.means(
            paired, **values, long=long, rule=rule, vs_long=blend - long, vs_rule=blend - rule
        ),
        "unpaired": int((mask & ~paired).sum()),
        "changed": int(switched.sum()),
        "improved": int((switched & (delta > 0)).sum()),
        "worsened": int((switched & (delta < 0)).sum()),
        "switched": m.means(switched, **values),
    }


def _rerouted(old, new, days):
    """Reconcile the cash change across shared, displaced and replacement entries."""
    x, y = (fills(book).set_index(ID).net for book in (old, new))
    shared = x.index.intersection(y.index)
    dropped = x.index.difference(shared)
    added = y.index.difference(shared)
    common = round(float((y.loc[shared] - x.loc[shared]).sum()), 2)
    omitted = round(float(-x.loc[dropped].sum()), 2)
    extra = round(float(y.loc[added].sum()), 2)
    base, blend = (daily_pnl(book, days) for book in (old, new))
    delta = blend - base
    if round(100 * delta.sum()) != round(100 * (common + omitted + extra)):
        raise ArithmeticError("Inconsistent account difference")
    return dict(
        shared=len(shared),
        shared_change=common,
        omitted=len(dropped),
        omitted_change=omitted,
        added=len(added),
        added_change=extra,
        total_change=round(float(delta.sum()), 2),
        daily=Months(days, pd.Series(days)).means(
            np.ones(len(days), bool), primary=base, blend=blend, vs_primary=delta
        ),
    )


def study(offers, ledger, prior, days):
    """Replay both clocks on the same proposals with no change to gate or priority."""
    days = list(days)
    if (
        days != sorted(set(days))
        or not set(offers.date).issubset(days)
        or not any(d >= "2025" for d in days)
    ):
        raise ValueError("Invalid Model 13 calendar")
    a = join(offers, prior)
    challenger = a.assign(v13_side=np.where(a.v13_side.ne(0), a.prior_side, 0))
    periods = {"all": days, "recent": [d for d in days if d >= "2025"]}
    for year in sorted({d[:4] for d in days}):
        periods[year] = [d for d in days if d.startswith(year)]
    accounts, fixed, rerouted, books = {}, {}, {}, []
    for scenario, (prefix, fee) in SCENARIOS.items():
        old = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
        matched = _panel(a, old, prefix, fee)
        matched["prior_side"] = a.prior_side
        new = account.route(challenger, "model", scenario)
        books.append(new)
        accounts[scenario] = account.summarize(new, days)
        fixed[scenario], rerouted[scenario] = {}, {}
        for name, calendar in periods.items():
            frame = matched.loc[matched.date.isin(calendar)]
            m = Months(calendar, frame.date)
            fixed[scenario][name] = {
                k: _fixed(frame, m, frame[k].to_numpy()) for k in ("active", "fills")
            }
            rerouted[scenario][name] = _rerouted(
                old.loc[old.date.isin(calendar)], new.loc[new.date.isin(calendar)], calendar
            )
    result = dict(
        draws=DRAWS,
        seed=SEED,
        accounts=accounts,
        verdict=account.verdict(accounts),
        fixed=fixed,
        rerouted=rerouted,
    )
    return result, pd.concat(books, ignore_index=True)


def published(root=Path("artifacts/model13")):
    def read(name):
        return pd.read_csv(root / (name + ".csv.gz"), float_precision="round_trip")

    days = json.loads((root / "summary.json").read_text())["days"]
    return study(read("offers"), read("ledger"), read("prior"), days)


def write(root):
    result, rows = published(root)
    dump(root / "prior-study.json", result)
    rows.to_csv(
        root / "prior-ledger.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model13"))
    output = write(cli.parse_args().root)
    print(json.dumps(output["verdict"]))
