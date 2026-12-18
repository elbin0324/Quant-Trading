"""Exploratory Model 8 target-distance comparison with unchanged stops and scores."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from tools import m8_risk as risk

MULTIPLES = {"base": 1, "one_half": 1.5, "two": 2, "uncapped": None}
POLICY = "reaction"
PROFILE = risk.PROFILES["base"]


def instructions(candidates, name):
    """Change the target distance only. Infinite distance denotes no profit target."""
    factor = MULTIPLES[name]
    a = candidates.copy()
    a["target_pts"] = np.inf if factor is None else np.ceil(a.pts * factor / risk.TICK) * risk.TICK
    return a


def target_changes(base, all_paths):
    """Describe all original profit-target orders, ignoring subsequent account conflicts."""
    ref = risk.fills(base)
    same = all_paths.loc[ref.index]
    if not ref.stop.equals(same.stop):
        raise ValueError("Stop prices changed")
    take = ref.reason == "target"
    fields = ["reason", "exit_s", "exit", "net"]
    if not ref.loc[~take, fields].equals(same.loc[~take, fields]):
        raise ValueError("A non-target exit changed on identical entries")
    q = same[take]
    change = q.net - ref.loc[take, "net"]
    return dict(
        prior_targets=len(q),
        target_to_loss=int((q.net < 0).sum()),
        target_to_stop=int(q.reason.eq("stop").sum()),
        target_unresolved=int(q.reason.eq("unresolved").sum()),
        target_improved=int((change > 0).sum()),
        target_worse=int((change < 0).sum()),
        target_unchanged=int((change == 0).sum()),
        target_gain=round(float(change.clip(lower=0).sum()), 2),
        target_giveback=round(float(change.clip(upper=0).sum()), 2),
    )


def study(folder, tape):
    offers, ledger, expected, digests = risk.sources(folder, current=True)
    pool = risk.signals(offers, POLICY)
    protocol = (Path(__file__).resolve().parents[1] / "docs/m8-targets.md").read_text()
    protocol = protocol.partition("\n## Replay results")[0].rstrip()
    periods = {stage: {POLICY: {key: {} for key in MULTIPLES}} for stage in risk.STAGES}
    controls = {}
    for name, factor in MULTIPLES.items():
        candidates = instructions(pool, name)
        priced = risk.price(candidates, tape)
        for scenario, (_, fee) in risk.SCENARIOS.items():
            # Only the standard stop is used, irrespective of the target.
            outcomes = risk.outcomes(candidates, priced[scenario, 1], PROFILE, fee)
            if factor is None and outcomes.reason.eq("target").any():
                raise ValueError("Uncapped path reached a target")
            for stage, years in risk.STAGES.items():
                dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
                a = outcomes[outcomes.date.isin(dates)]
                rows, blocks = risk.account(a, PROFILE["position_cap"])
                stats = risk.risk_stats(rows, dates, PROFILE["position_cap"])
                if name == "base":
                    ref = ledger[
                        ledger.policy.eq(POLICY)
                        & ledger.date.isin(dates)
                        & ledger.scenario.eq(scenario)
                    ]
                    risk.verify_control(rows, stats, ref, expected[stage][POLICY][scenario])
                    controls[stage, scenario] = rows
                base = controls[stage, scenario]
                stats.update(blocks, **risk.paired(rows, base, a, dates))
                stats.update(target_changes(base, a))
                stats["lost_active_days"] = len(
                    set(risk.fills(base).date) - set(risk.fills(rows).date)
                )
                stats["exits"] = rows.reason.value_counts().to_dict()
                if (
                    stats["fixed_change"] is not None
                    and round(stats["target_gain"] + stats["target_giveback"], 2)
                    != stats["fixed_change"]
                ):
                    raise ValueError("Changed targets did not reconcile")
                periods[stage][POLICY][name][scenario] = stats
    return dict(
        exploratory=True,
        protocol_sha256=hashlib.sha256(protocol.encode()).hexdigest(),
        profiles={k: dict(PROFILE, target_multiple=v) for k, v in MULTIPLES.items()},
        sources=digests,
        offers=len(offers),
        scored_in={POLICY: len(pool)},
        start=risk.START / 100,
        session_limit=risk.SESSION / 100,
        floor=risk.FLOOR / 100,
        periods=periods,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model8", type=Path, default=Path("artifacts/model8"))
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--output", type=Path, default=Path("artifacts/model8/targets.json"))
    args = cli.parse_args()
    report = study(args.model8, args.tape)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
