"""Check Model 4 decisions and ledgers without fitting or reading cached action labels.

Run `python -m tools.m4_parity [--dev-only]` from the checkout with the private data.
"""

import argparse
import json
from collections import Counter
from itertools import pairwise

import numpy as np
import pandas as pd

from quant import m4_challenge, m4_learner
from quant.m2_sim import read
from quant.m4_account import NAMES, Budget
from quant.m4_exits import Attempt, plans
from quant.m4_freeze import verify
from quant.m4_replay import DATA, DEST, days_from, read_day
from quant.m4_revision import add
from quant.m4_study import forecasts
from quant.m4_train import bands

POLICIES = (*NAMES, "revision")
LEDGER_FIELDS = (
    "date s family level price side mark lo hi plan target stop horizon risk x_atr x_strength "
    "entry_s entry exit_s exit reason gross score cost net balance policy"
).split()
SIGNAL = (
    "i",
    "s",
    "family",
    "level",
    "price",
    "side",
    "mark",
    "lo",
    "hi",
    "atr",
    "swing",
    "next_level",
)


def proposals(days):
    """Rebuild every alternative from the confirmed reaction, ignoring event['actions']."""
    records, features, groups = [], [], {}
    for day in days:
        groups[day] = []
        previous = -1
        for event in read_day(day)["events"]:
            signal = {k: event[k] for k in SIGNAL}
            if signal["s"] <= previous:
                raise ValueError(f"Nonmonotone signals on {day}")
            previous = signal["s"]
            x = event["x"]
            first = len(records)
            for plan in plans(signal).values():
                if plan is not None:
                    records.append(dict(signal, **plan, date=day))
                    features.append(x)
            groups[day].append(range(first, len(records)))
    return records, features, groups


def score(asof, records, features):
    frame = pd.DataFrame.from_records(records).join(
        pd.DataFrame.from_records(features).add_prefix("x_")
    )

    def predict(name, module):
        fit = json.loads((DEST / "fits" / f"{asof}-{name}.json").read_text())
        if fit["asof"] != asof or not fit["trained_through"] < asof:
            raise ValueError(f"Invalid training cutoff for {asof} {name}")
        return module.score_many(fit, frame)

    learned = predict("learned", m4_learner)
    scored = frame.assign(
        learned=learned.score,
        raw=learned.raw,
        analogs=predict("analogs", m4_challenge).score,
        chart=predict("chart", m4_learner).score,
    )
    scores = forecasts(add(scored))
    if set(scores) != set(POLICIES) or not np.isfinite(list(scores.values())).all():
        raise ValueError(f"Invalid forecasts for {asof}")
    return scores


def execute(row, seconds, prices):
    i = row["i"]
    if seconds[i] != row["s"] or prices[i] != row["mark"]:
        raise ValueError(f"Misaligned signal {row['date']} {row['s']}")
    order = Attempt(row)
    for j in range(i + 1, len(seconds)):
        result = order.advance(seconds[j], prices[j])
        if result is not None:
            return result
    return order.finish()


def replay(day, groups, records, features, scores, budgets):
    tape = None
    for group in groups:
        for name, values in scores.items():
            account = budgets[name]
            if not group or not account.allows(day, records[group.start]["s"]):
                continue
            limit = account.risk_limit()
            candidates = [i for i in group if values[i] > 0 and 0 < records[i]["risk"] <= limit]
            if not candidates:
                continue
            winner = min(candidates, key=lambda i: (-values[i], records[i]["plan"]))
            row = records[winner]
            if tape is None:
                a = read(DATA / "m2" / f"{day}.npy")
                tape = a[:, 0].astype(int).tolist(), a[:, 1].tolist()
            result = execute(row, *tape)
            account.record(result["reason"], result["exit_s"], result.get("net", 0))
            yield dict(
                row | result,
                x_atr=features[winner]["atr"],
                x_strength=features[winner]["strength"],
                cost=result.get("cost", 0),
                policy=name,
                score=values[winner],
                balance=account.balance,
            )


def match(stage, row, saved):
    label = f"{stage} {row['policy']} {row['date']} {row['s']}"
    if saved is None:
        raise ValueError(f"{label} unexpected attempt")
    for field, value in saved.items():
        got = row.get(field)
        if got != value and not (pd.isna(got) and pd.isna(value)):
            raise ValueError(f"{label} {field}: replay {got!r} != ledger {value!r}")


def check(stage, start, end):
    ledger = pd.read_csv(DEST / f"{stage}.csv", float_precision="round_trip")
    if set(ledger.columns) != set(LEDGER_FIELDS):
        raise ValueError(f"Unexpected columns in {stage}")
    if not set(ledger.policy).issubset(POLICIES):
        raise ValueError(f"Unknown policy in {stage}")
    expected = {k: iter(ledger[ledger.policy == k].to_dict("records")) for k in POLICIES}
    budgets = {k: Budget() for k in POLICIES}
    counts = Counter(dict.fromkeys(POLICIES, 0))
    outcomes, totals = Counter(), Counter()
    calendar = days_from(DATA)
    for asof, until in pairwise(bands(end) + [f"{end + 1}-01-01"]):
        if int(asof[:4]) < start:
            continue
        days = [day for day in calendar if asof <= day < until]
        records, features, groups = proposals(days)
        if not records:
            raise ValueError(f"No proposals for {asof}")
        scores = score(asof, records, features)
        totals.update(days=len(days), signals=sum(map(len, groups.values())), plans=len(records))
        for day in days:
            for row in replay(day, groups[day], records, features, scores, budgets):
                policy = row["policy"]
                match(stage, row, next(expected[policy], None))
                counts[policy] += 1
                outcomes[row["reason"]] += 1
    if sum(counts.values()) != len(ledger):
        raise ValueError(f"{stage} has unmatched ledger attempts")
    return dict(**totals, attempts=len(ledger), by_policy=counts, outcomes=outcomes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dev-only", action="store_true")
    args = cli.parse_args()
    verify(DEST)
    summary = {"development": check("development", 2021, 2024)}
    if not args.dev_only:
        summary["final"] = check("final", 2025, 2026)
    print(json.dumps(summary, indent=2))
