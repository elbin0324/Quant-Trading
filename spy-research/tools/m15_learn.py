"""Replay the V15 first-visit forecasts and compare targets on common observations."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD, sessions
from quant.m12_execution import DELAYS, FEES
from quant.m15_learn import ID, forecasts
from tools.m13_challenge import DRAWS, SEED, Months


def _bounded(a, months):
    known = a.q.notna().to_numpy()
    hit = a.q_result.isin(["break", "reject"]).to_numpy()
    fair = (a.q - a.p0) ** 2
    learned = (a.q - a.p_hit) ** 2
    correct = (1 + np.sign(a.p_hit - 0.5) * (2 * a.q - 1)) / 2
    ref = (1 + np.sign(a.p0 - 0.5) * (2 * a.q - 1)) / 2
    errors = dict(geometry=fair, adjusted=learned, vs_geometry=learned - fair)
    return dict(
        bounded=months.means(known, q=a.q, p0=a.p0, p_hit=a.p_hit, **errors),
        crossings=months.means(
            hit,
            rejection=1 - a.q,
            accuracy=correct,
            geometry_accuracy=ref,
            accuracy_gain=correct - ref,
            **errors,
        ),
    )


def _majority_breakdown(a, known, side, raw, charge):
    """Describe the same orders by eventual hit status. No filtering at dispatch."""
    hit = a.q_result.isin(["break", "reject"])
    right = side * (2 * a.q - 1)
    gross = side * raw
    groups = {
        "crossings": hit,
        "correct": hit & right.gt(0),
        "wrong": hit & right.lt(0),
        "ties": hit & right.eq(0),
        "expiry": a.q_result.eq("expiry"),
        "unknown": a.q_result.eq("unknown"),
    }
    out = {}
    for name, mask in groups.items():
        use = known & mask
        out[name] = dict(
            n=int(use.sum()),
            gross=float(gross[use].mean()) if use.any() else None,
            net=float((gross - charge)[use].mean()) if use.any() else None,
        )
    return out


def _execution(a, months, prefix):
    """Aggregate signed proposal dollars. A tie is a paid fair coin, not a pass."""
    fee = FEES[DELAYS[prefix]]
    reason = a[prefix + "_split_reason"]
    entry = a[prefix + "_entry"]
    entry_s = a[prefix + "_entry_s"]
    split = a[prefix + "_split"]
    raw = a[prefix + "_gross"]
    known = reason.ne("unresolved").to_numpy()
    filled = reason.isin(["time", "gap"]).to_numpy()
    paired = filled & a.q.notna().to_numpy()
    charge = fee * filled
    hit = np.sign(a.hit_gross)
    direct = np.sign(a.direct_gross)
    majority = np.sign(a.p_hit - 0.5)
    geometry = np.sign(a.p0 - 0.5)
    # Clipping at the boundary and delays are three distinct sources of error.
    endpoint = a.mark.where(a.q_result.isin(["break", "reject"]), a.n_split)
    clip = USD * a.d * (endpoint - a.visit) - a.bound_gross
    entry_slip = USD * a.d * (a.visit - entry)
    exit_slip = USD * a.d * (split - endpoint)
    np.testing.assert_allclose(
        raw[paired],
        (a.bound_gross + clip + entry_slip + exit_slip)[paired],
        atol=1e-9,
        rtol=0,
    )

    def components(mask, sign):
        return months.means(
            paired & mask,
            bounded=sign * a.bound_gross,
            overshoot=sign * clip,
            entry_change=sign * entry_slip,
            exit_change=sign * exit_slip,
            gross=sign * raw,
            net=sign * raw - charge,
        )

    def approved(name):
        selected = a[name + "_side"].ne(0).to_numpy()
        gross = a[name + "_gross"]
        sign = np.sign(gross)
        return dict(
            n=int(selected.sum()),
            days=int(a.date[selected].nunique()),
            median_b=float(a.b[selected].median()) if selected.any() else None,
            follow_count=int((selected & sign.gt(0)).sum()),
            same_direct_sign=int((selected & sign.eq(direct)).sum()),
            opposite_majority=int((selected & sign.eq(-majority)).sum()),
            canceled=int((selected & reason.eq("cancel")).sum()),
            unresolved=int((selected & ~known).sum()),
            priced=months.means(
                selected & known,
                forecast=abs(gross),
                gross=sign * raw,
                net=sign * raw - charge,
                long=a.d * raw - charge,
                follow=raw - charge,
                fade=-raw - charge,
                majority=majority * raw - charge,
                direct=direct * raw - charge,
                hit=hit * raw - charge,
            ),
            components=components(selected, sign),
        )

    error_direct = (a.direct_gross - raw) ** 2
    error_hit = (a.hit_gross - raw) ** 2
    pb = (a.paired_bound - raw) ** 2
    pdollar = (a.paired_direct - raw) ** 2
    return dict(
        fee=fee,
        reasons={k: int(reason.eq(k).sum()) for k in ("time", "gap", "cancel", "unresolved")},
        at_or_before_entry=int(a.trigger.le(entry_s).sum()),
        same_fill_clock=int(entry_s.eq(a[prefix + "_split_s"]).sum()),
        dollar_mse=months.means(
            filled,
            zero=raw**2,
            direct=error_direct,
            hit=error_hit,
            direct_vs_zero=error_direct - raw**2,
            hit_vs_zero=error_hit - raw**2,
            direct_vs_hit=error_direct - error_hit,
        ),
        paired_mse=months.means(
            paired,
            bounded=pb,
            direct=pdollar,
            direct_vs_bounded=pdollar - pb,
        ),
        common=months.means(
            known,
            fee=charge,
            follow_gross=raw,
            follow=raw - charge,
            fade=-raw - charge,
            long=a.d * raw - charge,
            geometry=geometry * raw - charge,
            majority_gross=majority * raw,
            majority=majority * raw - charge,
            hit_gross=hit * raw,
            hit=hit * raw - charge,
            direct_gross=direct * raw,
            direct=direct * raw - charge,
            direct_vs_hit=(direct - hit) * raw,
        ),
        majority_components=components(known, majority),
        majority_groups=_majority_breakdown(a, known, majority, raw, charge),
        direct_approved=approved("direct"),
        hit_approved=approved("hit"),
    )


def _period(panel, timing, days):
    a = panel.loc[panel.date.isin(days)]
    visits = int((timing.date.isin(days) & timing.stage.eq(1)).sum())
    months = Months(days, a.date)
    return dict(
        visits=visits,
        instant=visits - len(a),
        n=len(a),
        median_b=float(a.b.median()),
        classes={k: int(a.q_result.eq(k).sum()) for k in ("break", "reject", "expiry", "unknown")},
        nearest_at_or_below_cost=int((2 * USD * a.b * np.minimum(a.p0, 1 - a.p0) <= COST).sum()),
        majority_opposes_hit=int(((a.p_hit - 0.5) * a.hit_gross < 0).sum()),
        direct_max_abs=float(a.direct_gross.abs().max()),
        hit_max_abs=float(a.hit_gross.abs().max()),
        **_bounded(a, months),
        normal=_execution(a, months, "n"),
        stress=_execution(a, months, "z"),
    )


def study(timing, days):
    scores, fits = forecasts(timing)
    if not set(scores.date).issubset(days) or len(set(days)) != len(days):
        raise ValueError("Expected a unique evaluation calendar covering the forecasts")
    panel = scores.merge(timing, on=ID, how="left", validate="one_to_one")
    result = dict(draws=DRAWS, seed=SEED, fits=fits, all=_period(panel, timing, days))
    if scores.date.ge("2025").any():
        result["recent"] = _period(panel, timing, [d for d in days if d >= "2025"])
    return scores, result


def run(root):
    timing = pd.read_csv(root / "timing.csv.gz", float_precision="round_trip")
    scores, result = study(timing, [d for d in sessions() if d >= "2021"])
    scores.to_csv(
        root / "learn.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 6, "mtime": 0},
    )
    (root / "learn.json").write_text(json.dumps(result, allow_nan=False, indent=2) + "\n")
    for k in ("all", "recent"):
        if k not in result:
            continue
        a = result[k]
        n = a["normal"]
        print(k, a["n"], n["direct_approved"]["n"], n["hit_approved"]["n"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model15"))
    run(parser.parse_args().root)
