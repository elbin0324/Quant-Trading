"""Re-score every pair and independently check portfolio choices, including abstentions."""

from collections import defaultdict
from itertools import groupby
from math import isclose

import numpy as np
import pandas as pd

from quant.m5_account import NAMES, STRESS, predictions
from quant.m5_panel import KEYS, OUT, read_table
from quant.m5_report import get
from quant.m5_study import verify
from quant.m5_train import LEARNERS, combine, periods, predictors, raw


def rescore():
    a = predictions(2026)
    source = read_table("events", 2026)
    source = source.loc[source.date >= "2021"].reset_index(drop=True)
    keys = [k for k in source if not k.startswith(("x_", "g_"))]
    pd.testing.assert_frame_equal(a[keys], source[keys], check_exact=True, check_dtype=False)
    dates = periods(2026)[1:] + ["2027-01-01"]
    count = 0
    for q, r in zip(dates, dates[1:]):
        x = predictors(source.loc[source.date.between(q, r, inclusive="left")])
        for folder, prefix in (("fits", ""), ("revised", "rev_")):
            model = get(OUT / folder / (q + ".json"))
            if model["asof"] != q or any(model[name]["trained_through"] >= q for name in LEARNERS):
                raise ValueError("Incorrect fit cutoff")
            val = combine(model, raw(model, x))
            # Score again in disjoint batches and with altered input order.
            pieces = [x.iloc[j::3].iloc[::-1] for j in range(3)]
            alternate = pd.concat(
                [combine(model, raw(model, part)) for part in pieces]
            ).sort_index()
            np.testing.assert_allclose(val, alternate, rtol=1e-11, atol=1e-11)
            if prefix:
                val = val[[*LEARNERS, "stack", "common"]]
            np.testing.assert_allclose(
                a.loc[x.index, prefix + val.columns], val, rtol=1e-11, atol=1e-11
            )
        count += len(x)
    if count != len(a) or a.duplicated(KEYS).any():
        raise ValueError("Missing or duplicate scoring rows")
    return a


def offers(r):
    if r.minutes == 10:
        yield "follow", 1, r.side
        yield "fade", 1, -r.side
    for name, d, c, fee in (
        ("stack", r.stack, r.common, 3.72),
        ("structure", r.scaled_structure, r.common, 3.72),
        ("market", r.scaled_market, 0, 3.72),
        ("trees", r.scaled_trees, 0, 3.72),
        ("uncalibrated", r.average, r.common, 6.22),
        ("active", r.average, 0, r.cutoff),
        ("revision", r.rev_stack, r.rev_common, 3.72),
    ):
        score = abs(d) + c - fee
        if score > 0:
            yield name, score, (1 if d > 0 else -1)


def rebuild(source, stage, table):
    # Dollar balances are integers in cents. Start a new budget per policy and stress.
    expected = pd.read_csv(OUT / f"{stage}.csv", float_precision="round_trip")
    capital = defaultdict(lambda: 3000000)
    attempts = defaultdict(list)
    n = 0
    for day, rows in groupby(source.itertuples(index=False), lambda r: r.date):
        booked = defaultdict(int)
        trades = defaultdict(int)
        submitted = defaultdict(int)
        ready = defaultdict(int)
        for s, candidates in groupby(rows, lambda r: r.s):
            n += 1
            proposals = defaultdict(list)
            for r in candidates:
                for policy, score, side in offers(r):
                    proposals[policy].append((score, -r.minutes, side, r))
            for policy, choices in proposals.items():
                for scenario, (slow, cost) in STRESS.items():
                    key = policy, scenario
                    if (
                        s < ready[key]
                        or submitted[key] >= 5
                        or trades[key] >= 3
                        or capital[key] < 2000000
                    ):
                        continue
                    choices.sort(reverse=True)
                    for _, _, side, r in choices:
                        if round(500 * r.pts + 100 * cost) > min(12000, 30000 + booked[key]):
                            continue
                        k = ("slow_" if slow else "") + ("long_" if side > 0 else "short_")
                        reason = getattr(r, k + "reason")
                        exit_s = getattr(r, k + "exit_s")
                        ready[key] = exit_s + 300
                        submitted[key] += 1
                        if reason == "cancel":
                            ready[key] = exit_s + 1
                        elif reason != "unresolved":
                            net = round(100 * getattr(r, k + "gross")) - round(100 * cost)
                            booked[key] += net
                            capital[key] += net
                            trades[key] += 1
                        if reason in ("gap", "unresolved"):
                            ready[key] = 82800
                        attempts[key].append(
                            (day, s, r.minutes, side, reason, exit_s, capital[key])
                        )
                        break
    for policy in NAMES:
        rows = expected[expected.policy == policy]
        actual = [
            (r.date, r.s, r.minutes, r.side, r.reason, r.exit_s, round(100 * r.balance))
            for r in rows.itertuples()
        ]
        if actual != attempts[policy, "normal"]:
            raise ValueError(f"Ledger mismatch on {stage} {policy}")
        for scenario in STRESS:
            key = policy, scenario
            entries = attempts[key]
            stats = table[policy][scenario]
            if not (
                len(entries) == stats["attempts"]
                and isclose(capital[key] / 100, stats["ending"])
                and sum(r[4] in ("time", "stop", "gap") for r in entries) == stats["n"]
                and sum(r[4] == "unresolved" for r in entries) == stats["unresolved"]
            ):
                raise ValueError(f"Stress mismatch on {stage} {key}")
    print(
        stage,
        n,
        "confirmation times,",
        len(expected),
        "normal decisions,",
        sum(map(len, attempts.values())),
        "total attempts",
    )


if __name__ == "__main__":
    verify()
    a = rescore()
    print(len(a), "horizon pairs re-scored for both sets of weights", flush=True)
    rebuild(a.loc[a.date < "2025"], "development", get(OUT / "validation.json")["all"])
    rebuild(a.loc[a.date >= "2025"], "final", get(OUT / "final.json")["table"])
