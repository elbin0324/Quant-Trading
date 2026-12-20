"""Reconstruct the 30-minute V16 outcomes and compare holding rules on fixed entries."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import USD, read
from quant.m5_panel import dump
from quant.m12_execution import DELAYS, FEES
from quant.m15_learn import initial_visits
from quant.m16_paths import ARMS, COLUMNS, HOLD, INPUT, KEY, SIDES, paths
from tools.m13_challenge import DRAWS, SEED, Months

ROOT = Path("artifacts/model16")
PRIOR = Path("artifacts/model15")


def _daily(item):
    day, visits = item
    return paths(day, read(Path("data/m2") / f"{day}.npy"), visits)


def source(prior=PRIOR):
    timing = pd.read_csv(prior / "timing.csv.gz", float_precision="round_trip")
    return initial_visits(timing)


def load(root=ROOT):
    return pd.read_csv(root / "paths.csv.gz", float_precision="round_trip")


def rebuild(frame, root=ROOT, workers=1):
    with ProcessPoolExecutor(workers) as pool:
        jobs = frame[INPUT].groupby("date", sort=True)
        out = pd.concat(pool.map(_daily, jobs, chunksize=4)).sort_index()
    pd.testing.assert_frame_equal(frame[KEY], out[KEY], check_exact=True)
    for prefix in DELAYS:
        for k in ("entry", "entry_s"):
            name = f"{prefix}_{k}"
            if not frame[name].equals(out[name].astype(float)):
                raise ValueError(f"Reconstructed {name} differs from V15")
    validate(frame, out[COLUMNS])
    root.mkdir(parents=True, exist_ok=True)
    out[COLUMNS].to_csv(
        root / "paths.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )


def validate(x, out):
    """Check the paired panel against V15 and each side's own movement and clocks."""
    if out.duplicated(KEY).any() or not x[KEY].equals(out[KEY]):
        raise ValueError("Lost visit alignment")
    b = np.ceil(2 * x.excursion) / 4
    allowed = ("time", "stop", "target", "gap", "unresolved", "cancel")
    final = x.s + HOLD
    for prefix, delay in DELAYS.items():
        entry, entry_s = x[f"{prefix}_entry"], x[f"{prefix}_entry_s"]
        first = x.trigger.where(x.trigger <= final)
        original = x[f"{prefix}_split_reason"]
        unchanged = (first + delay <= x.s + 600) | original.ne("time")
        for arm in ARMS:
            target = x.excursion if arm == "wide" else b
            for name, sign in SIDES.items():
                base = f"{arm}_{prefix}_{name}_"
                a = out.filter(regex="^" + base).rename(columns=lambda k: k[len(base) :])
                side = x.d * sign
                cancel = a.reason.eq("cancel")
                priced = ~a.reason.isin(["cancel", "unresolved"])
                gross = (USD * side * (a.exit - entry)).mask(cancel, 0.0)
                hit = a.trigger.notna()
                move = side * (a.mark - x.level)
                timely = hit & ((a.trigger + delay) < final)
                due = np.fmin(a.trigger + delay, final)
                if (
                    not a.reason.isin(allowed).all()
                    or a.exit_s.isna().any()
                    or not cancel.equals(entry.isna())
                    or not priced.equals(a.exit.notna())
                    or not priced.equals(a.low.notna())
                    or not priced.equals(a.high.notna())
                    or not hit.equals(a.mark.notna())
                    or not np.array_equal(a.gross, gross, equal_nan=True)
                    or (priced & ~entry.between(a.low, a.high)).any()
                    or (priced & ~a.exit.between(a.low, a.high)).any()
                    or (a.exit_s < entry_s).any()
                    or (a.trigger <= x.s).any()
                    or (a.trigger > final).any()
                    or (a.trigger > a.exit_s).any()
                    or (hit & ~((move <= -b) | (move >= target))).any()
                    or (a.reason.eq("stop") & ~(timely & (move <= -b))).any()
                    or (a.reason.eq("target") & ~(timely & (move >= target))).any()
                    or (a.reason.eq("time") & timely).any()
                    or ((a.exit_s < due) & a.reason.isin(["time", "stop", "target"])).any()
                ):
                    raise ValueError("Inconsistent execution for " + base)
                if arm == "bridge":
                    if not np.array_equal(a.trigger, first, equal_nan=True):
                        raise ValueError("Bridge disagrees with the original first crossing")
                    for k, old in (
                        ("exit_s", "split_s"),
                        ("exit", "split"),
                        ("low", "split_low"),
                        ("high", "split_high"),
                    ):
                        prior = x[f"{prefix}_{old}"]
                        if not np.array_equal(a[k][unchanged], prior[unchanged], equal_nan=True):
                            raise ValueError("Bridge changed a locked early fill")
                else:
                    if (hit & (first.isna() | (first > a.trigger))).any():
                        raise ValueError("Wide crossing precedes bridge")
                    adverse = first.notna() & (side * (x.mark - x.level) <= -b)
                    if not a.trigger[adverse].eq(first[adverse]).all():
                        raise ValueError("Wide stop failed to honor the original adverse hit")


def _panel(x, p, prior):
    """Verify the baseline selection and actual fills against their published V15 marks."""
    validate(x, p)
    a = pd.concat([x, p.drop(columns=KEY)], axis=1)
    a = a.loc[a.date.ge("2021")].reset_index(drop=True)
    scores = pd.read_csv(prior / "learn.csv.gz", float_precision="round_trip")
    ledger = pd.read_csv(prior / "portfolio.csv.gz", float_precision="round_trip")
    pd.testing.assert_frame_equal(a[KEY], scores[KEY])
    a["approved"] = scores.hit_side.ne(0)
    a["q_result"] = scores.q_result
    if not scores.hit_side.eq(a.approved * a.d).all():
        raise ValueError("Expected V15 approvals to follow arrival")
    for prefix, scenario in (("n", "normal"), ("z", "stress")):
        orders = ledger.loc[ledger.policy.eq("hit") & ledger.scenario.eq(scenario)]
        pd.testing.assert_frame_equal(
            a.loc[a.approved, KEY].reset_index(drop=True),
            orders[KEY].sort_values(KEY, ignore_index=True),
        )
        settled = orders.loc[orders.reason.isin(["time", "gap"])]
        pos = pd.MultiIndex.from_frame(a[KEY]).get_indexer(pd.MultiIndex.from_frame(settled[KEY]))
        selected = a.iloc[pos]
        for old, new in (
            ("side", "d"),
            ("entry_s", f"{prefix}_entry_s"),
            ("entry", f"{prefix}_entry"),
            ("exit_s", f"{prefix}_split_s"),
            ("exit", f"{prefix}_split"),
            ("reason", f"{prefix}_split_reason"),
        ):
            if not np.array_equal(settled[old], selected[new]):
                raise ValueError("V15 fill or side mismatch")
        a[prefix + "_filled"] = False
        a.loc[pos, prefix + "_filled"] = True
    return a


def _arms(x, prefix, name):
    """Hold the market side, entry price and adverse level fixed across all three arms."""
    delay = DELAYS[prefix]
    side = x.d * SIDES[name]
    early = pd.DataFrame(index=x.index)
    for k in ("exit_s", "exit", "reason", "low", "high"):
        early[k] = (
            x[prefix + "_" + k.replace("exit", "split")]
            if k.startswith("exit")
            else x[f"{prefix}_split_{k}"]
        )
    early["trigger"] = x.trigger.where(x.trigger <= x.s + 600)
    early["mark"] = x.mark.where(early.trigger.notna())
    fired = early.reason.eq("time") & (early.trigger + delay < x.s + 600)
    early.loc[fired, "reason"] = np.where(
        side[fired] * (early.mark[fired] - x.level[fired]) < 0, "stop", "target"
    )
    entry = x[f"{prefix}_entry"]
    early["gross"] = (USD * side * (early.exit - entry)).mask(early.reason.eq("cancel"), 0.0)
    arms = {"early": early}
    for arm in ("bridge", "wide"):
        base = f"{arm}_{prefix}_{name}_"
        arms[arm] = x.filter(regex="^" + base).rename(columns=lambda k: k[len(base) :])
    b = np.ceil(x.excursion * 2) / 4
    adverse = x.level - side * b
    planned = USD * side * (x.visit - adverse) + FEES[delay]
    for rows in arms.values():
        rows["cost"] = FEES[delay] * rows.reason.isin(["stop", "target", "time", "gap"])
        rows["net"] = (rows.gross - rows.cost).round(2)
        rows["over"] = (-rows.net - planned).round(2)
        rows["entry_move"] = USD * side * (entry - x.visit)
        rows["through"] = USD * side * (adverse - rows.mark)
        rows["exit_move"] = USD * side * (rows.mark - rows.exit)
        rows["adverse"] = USD * np.where(side > 0, entry - rows.low, rows.high - entry)
        rows["duration"] = rows.exit_s - x[f"{prefix}_entry_s"]
        rows["in_transit"] = rows.trigger.le(x[f"{prefix}_entry_s"])
        stopped = rows.loc[rows.reason.eq("stop")]
        terms = stopped[["entry_move", "through", "exit_move"]]
        if not terms.sum(axis=1, min_count=3).equals(stopped.over):
            raise ValueError("Stop overrun components disagree")
    return arms


def _amount(values):
    return round(float(values.sum()), 2)


def _totals(rows):
    paid = rows.loc[~rows.reason.eq("cancel")]
    stopped = paid.loc[paid.reason.eq("stop")]
    worse = stopped.loc[stopped.over.gt(0)]

    def excess(part):
        return dict(
            n=len(part),
            **{k: _amount(part[k]) for k in ("entry_move", "through", "exit_move", "over")},
        )

    return dict(
        priced=len(paid),
        reasons=rows.reason.value_counts().to_dict(),
        in_transit=int(paid.in_transit.sum()),
        gross=_amount(rows.gross),
        cost=_amount(rows.cost),
        net=_amount(rows.net),
        losses=int(rows.net.lt(0).sum()),
        losses_net=_amount(rows.net[rows.net.lt(0)]),
        over=int(rows.over.gt(0).sum()),
        over_dollars=_amount(rows.over.clip(lower=0)),
        gap_net=_amount(rows.net[rows.reason.eq("gap")]),
        median_seconds=float(paid.duration.median()) if len(paid) else None,
        mean_adverse=float(paid.adverse.mean()) if len(paid) else None,
        worst_adverse=float(paid.adverse.max()) if len(paid) else None,
        stops=excess(stopped),
        excess_stops=excess(worse),
    )


def _matched(x, arms, months, mask):
    known = mask.copy()
    missing = {}
    for arm, rows in arms.items():
        unknown = rows.net.isna()
        missing[arm] = int((mask & unknown).sum())
        known &= ~unknown
    early, bridge, wide = (arms[k] for k in ("early", "bridge", "wide"))
    clock = bridge.net - early.net
    target = wide.net - bridge.net
    paired = months.means(
        known,
        early_net=early.net,
        bridge_net=bridge.net,
        wide_net=wide.net,
        time_delta=clock,
        target_delta=target,
        total_delta=wide.net - early.net,
    )
    totals = {arm: _totals(rows.loc[known]) for arm, rows in arms.items()}
    groups = {}
    for result in ("break", "reject", "expiry", "unknown"):
        subset = known & x.q_result.eq(result)
        groups[result] = dict(
            n=int(subset.sum()),
            **{k: _amount(v.net[subset]) for k, v in arms.items()},
        )
    return dict(
        visits=int(mask.sum()),
        missing=missing,
        paired=paired,
        totals=totals,
        changed_time=int((known & bridge.exit_s.ne(early.exit_s)).sum()),
        changed_target=int((known & wide.exit_s.ne(bridge.exit_s)).sum()),
        by_early_outcome=groups,
    )


def study(panel, days):
    """Use identical rows for each same-side counterfactual. Keep inactive months."""
    if len(set(days)) != len(days) or not set(panel.date).issubset(days):
        raise ValueError("Missing or repeated session")
    result = dict(draws=DRAWS, seed=SEED)
    for prefix, scenario in (("n", "normal"), ("z", "stress")):
        out = result[scenario] = {}
        for name, start in (("all", "2021"), ("recent", "2025"), ("post_volume", "2026-08-01")):
            calendar = [day for day in days if day >= start]
            if not calendar:
                continue
            x = panel.loc[panel.date.isin(calendar)].reset_index(drop=True)
            m = Months(calendar, x.date)
            report = out[name] = {}
            for side in SIDES:
                arms = _arms(x, prefix, side)
                report[side] = _matched(x, arms, m, x.d.ne(0))
                if side == "follow":
                    report["approvals"] = _matched(x, arms, m, x.approved)
                    report["fills"] = _matched(x, arms, m, x[prefix + "_filled"])
            f = x[f"wide_{prefix}_follow_gross"]
            r = x[f"wide_{prefix}_fade_gross"]
            complete = f.notna() & r.notna()
            common = m.means(complete, shared_gross=(f + r) / 2, directional=(f - r) / 2)
            common["both_negative"] = int(((f < 0) & (r < 0)).sum())
            common["both_positive"] = int(((f > 0) & (r > 0)).sum())
            report["wide_pair"] = common
    return result


def published(root=ROOT, prior=PRIOR):
    days = json.loads((prior.parent / "model14" / "summary.json").read_text())["days"]
    return study(_panel(source(prior), load(root), prior), days)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rebuild", action="store_true", help="Price new exits from private ES tapes")
    cli.add_argument("--workers", type=int, default=1)
    args = cli.parse_args()
    if args.rebuild:
        rebuild(source(), workers=args.workers)
    dump(ROOT / "paths.json", published())
