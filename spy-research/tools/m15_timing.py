"""Audit the cost of waiting for V13 price confirmation on a common ten-minute clock."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m5_quality
from quant.m2_sim import USD, read, sessions
from quant.m5_panel import dump
from quant.m12_execution import DELAYS, FEES, HOLD
from quant.m13_signal import KEY
from quant.m15_timing import VISIT, visits
from tools.m13_challenge import DRAWS, SEED, Months

ROOT = Path("artifacts/model15")
PRIOR = Path("artifacts/model14")


def _daily(day):
    path = Path("data/m2") / f"{day}.npy"
    if not m5_quality.roll_window(day) and path.is_file():
        return visits(day, read(path))


def rebuild(root, workers):
    with ProcessPoolExecutor(workers) as pool:
        frames = pool.map(_daily, sessions(), chunksize=4)
        out = pd.concat([x for x in frames if x is not None and len(x)], ignore_index=True)
    root.mkdir(parents=True, exist_ok=True)
    out.to_csv(
        root / "timing.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 6, "mtime": 0},
    )


def _check(frame):
    """Reject ambiguous visits and broken accounting before resampling."""
    pending = frame.status.eq("pending")
    instant = abs(frame.visit - frame.level) >= frame.excursion / 2
    if (
        frame.duplicated(list(KEY)).any()
        or not np.isfinite(frame[[k for k in VISIT if k not in ("date", "quality")]]).all().all()
        or not frame.d.isin([-1, 1]).all()
        or not frame.stage.isin([1, 2]).all()
        or not frame.quality.isin(["unverified", "aligned"]).all()
        or not frame.status.isin(["pending", "late", "quality", "confirmed"]).all()
        or not frame.confirmed.eq(frame.status.eq("confirmed")).all()
        or not frame.stage.eq(1).eq(frame.s.eq(frame.visit_s)).all()
        or (frame.visit_s < frame.s).any()
        or (frame.trigger < frame.visit_s).any()
        or any(not frame[k].isna().equals(pending) for k in ("trigger", "mark", "rule"))
        or not (pending | frame.rule.eq(np.sign(frame.mark - frame.level))).all()
        or (abs(frame.mark - frame.level) < frame.excursion / 2).any()
        or not frame.trigger.eq(frame.visit_s).eq(instant).all()
    ):
        raise ValueError("Invalid or ambiguous visits")
    for prefix, delay in DELAYS.items():
        _check_prices(frame, _prices(frame, prefix), delay)


def _prices(frame, prefix):
    path = frame.filter(regex=f"^{prefix}_")
    return path.rename(columns=lambda name: name[2:])


def _check_prices(frame, p, delay):
    reasons = ["time", "gap", "cancel", "unresolved"]
    cancel = p.reason.eq("cancel")
    final = frame.visit_s + HOLD
    due = np.fmin(frame.trigger + delay, final)
    wait = frame.confirmed.eq(1) & p.split_reason.eq("time") & p.split_s.lt(final)
    if (
        not p.reason.isin(reasons).all()
        or not p.split_reason.isin(reasons).all()
        or not p.split_reason.eq("cancel").equals(cancel)
        or not p.entry_s.isna().equals(cancel)
        or not p.entry.isna().equals(cancel)
        or not p.exit.isna().equals(cancel | p.reason.eq("unresolved"))
        or not p.split.isna().equals(cancel | p.split_reason.eq("unresolved"))
        or not p.wait.eq(wait).all()
        or p[["split_s", "exit_s"]].isna().any().any()
        or (p.entry_s < frame.visit_s + delay).any()
        or (p.split_s < p.entry_s).any()
        or (p.split_s > p.exit_s).any()
        or ((p.split_s < due) & p.split_reason.eq("time")).any()
        or ((p.exit_s < final) & p.reason.eq("time")).any()
        or not (p.split.isna() | p.entry.between(p.split_low, p.split_high)).all()
        or not (p.split.isna() | p.split.between(p.split_low, p.split_high)).all()
        or ((p.split_s == p.exit_s) & p.split.notna() & p.split.ne(p.exit)).any()
    ):
        raise ValueError("Inconsistent execution path")


def _reference(frame, prior):
    """Reconcile the scored confirmations with V14 without selecting the visit panel."""
    shared = [
        *(k for k in VISIT if k not in ("visit", "quality", "current_atr")),
        "trigger",
        "mark",
        "rule",
    ]
    paths = [
        f"{pre}_{field}"
        for pre in DELAYS
        for field in ("entry", "fixed_exit", "fixed_reason", "fixed_gross")
    ]
    reference = pd.read_csv(
        prior / "offers.csv.gz", usecols=shared + paths, float_precision="round_trip"
    )
    observed = frame.loc[frame.confirmed.eq(1), shared]
    keys = list(KEY)
    pd.testing.assert_frame_equal(
        observed.sort_values(keys, ignore_index=True),
        reference[shared].sort_values(keys, ignore_index=True),
        check_dtype=False,
        check_exact=True,
    )
    return reference.merge(frame[keys + ["visit"]], on=keys, validate="one_to_one")


def _supplement(reference, days):
    """Separate descriptive V14 two-hour proxy, restarting the clock at confirmation."""
    out = {}
    for name, calendar in (("all", days), ("recent", [d for d in days if d >= "2025"])):
        if not calendar:
            continue
        x = reference.loc[reference.date.isin(calendar)]
        months = Months(calendar, x.date)
        signed = USD * x.rule
        out[name] = {}
        for prefix, scenario in (("n", "normal"), ("z", "stress")):
            p = _prices(x, prefix)
            settled = p.fixed_reason.isin(["time", "gap"])
            gross = signed * (p.fixed_exit - p.entry)
            if not gross[settled].eq((x.rule * p.fixed_gross)[settled]).all():
                raise ValueError("Mismatched V14 unprotected path")
            out[name][scenario] = dict(
                confirmed=len(x),
                cancel=int(p.fixed_reason.eq("cancel").sum()),
                unresolved=int(p.fixed_reason.eq("unresolved").sum()),
                gap=int(p.fixed_reason.eq("gap").sum()),
                priced=months.means(
                    settled,
                    visit_to_trigger=signed * (x.mark - x.visit),
                    trigger_to_fill=signed * (p.entry - x.mark),
                    fill_to_exit=gross,
                    actual_net=gross - FEES[DELAYS[prefix]],
                ),
            )
    return out


def _study(x, p, m, mask, fee):
    """Opportunity-weighted paired policies, then an explicitly retrospective attribution."""
    unresolved = p.reason.eq("unresolved")
    cancel = p.reason.eq("cancel")
    known = mask & ~unresolved
    wait = p.wait.eq(1)
    paid = known & wait
    incoming = np.where(x.stage.eq(1), x.d, -x.d)
    whole = ((p.exit - p.entry) * USD).mask(cancel, 0.0)
    early = ((p.split - p.entry) * USD).mask(cancel, 0.0)
    remainder = ((p.exit - p.split) * USD).where(wait, 0.0)
    now_fees, later_fees = fee * ~cancel, fee * wait
    follow = incoming * whole - now_fees
    fade = -incoming * whole - now_fees
    hold_side = incoming * remainder - later_fees
    fade_side = -incoming * remainder - later_fees
    reaction = x.rule.fillna(0) * remainder
    switch = reaction - later_fees
    # The same incoming side either enters at the visit or waits. Following
    # the new reaction changes direction on some of the latter entries.
    paired = m.means(
        known,
        fees=now_fees,
        follow_gross=incoming * whole,
        follow_net=follow,
        fade_net=fade,
        early_follow_gross=incoming * early,
        early_follow_net=incoming * early - now_fees,
        early_fade_net=-incoming * early - now_fees,
        wait_fees=later_fees,
        wait_follow_gross=incoming * remainder,
        wait_follow_net=hold_side,
        wait_fade_net=fade_side,
        wait_rule_gross=reaction,
        wait_rule_net=switch,
        wait_reverse_net=-reaction - later_fees,
        wait_fee_saving=now_fees - later_fees,
        wait_rule_gross_vs_follow=reaction - incoming * whole,
        wait_follow_vs_follow=hold_side - follow,
        wait_fade_vs_fade=fade_side - fade,
        wait_rule_vs_follow=switch - follow,
        wait_rule_vs_fade=switch - fade,
        wait_rule_vs_wait_follow=switch - hold_side,
        wait_rule_vs_wait_fade=switch - fade_side,
    )
    signed = USD * x.rule
    hindsight = m.means(
        paid,
        visit_to_trigger=signed * (x.mark - x.visit),
        trigger_to_fill=signed * (p.split - x.mark),
        fill_to_exit=signed * (p.exit - p.split),
        entry_to_fill=signed * (p.split - p.entry),
        actual_net=switch,
        seconds_to_trigger=x.trigger - x.visit_s,
        seconds_remaining=x.visit_s + HOLD - p.split_s,
    )
    return dict(
        visits=int(mask.sum()),
        confirmed=int((mask & x.confirmed.eq(1)).sum()),
        pending=int((mask & x.status.eq("pending")).sum()),
        late=int((mask & x.status.eq("late")).sum()),
        quality=int((mask & x.status.eq("quality")).sum()),
        at_visit=int((mask & x.trigger.eq(x.visit_s)).sum()),
        by_entry=int((mask & x.trigger.le(p.entry_s)).sum()),
        same_fill=int((mask & p.entry_s.eq(p.split_s)).sum()),
        cancel=int((mask & cancel).sum()),
        unresolved=int((mask & unresolved).sum()),
        gap=int((mask & p.reason.eq("gap")).sum()),
        early_gap=int((mask & p.split_reason.eq("gap")).sum()),
        wait=int(paid.sum()),
        paired=paired,
        hindsight=hindsight,
    )


def study(frame, days):
    """Score 2021 onward and the nested recent period. Hold all watches fixed."""
    days = list(days)
    if not days or len(set(days)) != len(days) or not set(frame.date).issubset(days):
        raise ValueError("Expected a calendar covering every scored visit")
    _check(frame)
    result = dict(draws=DRAWS, seed=SEED, seconds=HOLD)
    for prefix, scenario in (("n", "normal"), ("z", "stress")):
        delay = DELAYS[prefix]
        fee = FEES[delay]
        out = result[scenario] = dict(delay=delay, fee=fee)
        for name, calendar in (("all", days), ("recent", [d for d in days if d >= "2025"])):
            if not calendar:
                continue
            x = frame.loc[frame.date.isin(calendar)].reset_index(drop=True)
            months = Months(calendar, x.date)
            p = _prices(x, prefix)
            stages = {"both": x.stage.gt(0), "first": x.stage.eq(1), "retest": x.stage.eq(2)}
            out[name] = {k: _study(x, p, months, mask, fee) for k, mask in stages.items()}
    return result


def published(root=ROOT, prior=PRIOR):
    days = json.loads((prior / "summary.json").read_text())["days"]
    panel = pd.read_csv(root / "timing.csv.gz", float_precision="round_trip")
    frame = panel.loc[panel.date.ge("2021")]
    reference = _reference(frame, prior)
    result = study(frame, days)
    result["v14_unprotected"] = _supplement(reference, days)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--workers", type=int, default=2)
    cli.add_argument(
        "--rebuild", action="store_true", help="Read private sampled ES and minute bars"
    )
    args = cli.parse_args()
    if args.rebuild:
        rebuild(ROOT, args.workers)
    dump(ROOT / "timing.json", published())
