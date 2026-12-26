"""Audit delayed paths, always-long and signed 15-minute momentum on the same ES clocks."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import MAX_GAP, USD, read
from quant.m5_panel import dump
from quant.m12_execution import DELAYS, FEES
from quant.m17_paths import HOLD, INPUT, KEY, SIDES, paths
from tools.m13_challenge import DRAWS, SEED, Months

ROOT = Path("artifacts/model17")


def _daily(item):
    day, x = item
    return paths(day, read(Path("data/m2") / f"{day}.npy"), x)


def rebuild(clock, root=ROOT, workers=1):
    with ProcessPoolExecutor(workers) as pool:
        jobs = clock[INPUT].groupby("date", sort=True)
        outcomes = pd.concat(pool.map(_daily, jobs, chunksize=4)).sort_index()
    validate(clock, outcomes)
    root.mkdir(parents=True, exist_ok=True)
    outcomes.to_csv(root / "paths.csv.gz", index=False, compression={"method": "gzip", "mtime": 0})


def _side(outcomes, pre, name):
    prefix = f"{pre}_{name}_"
    return outcomes.filter(regex="^" + prefix).rename(columns=lambda k: k[len(prefix) :])


def validate(clock, outcomes):
    if outcomes.duplicated(KEY).any() or not outcomes[KEY].equals(clock[KEY]):
        raise ValueError("Missing or ambiguous anchor")
    final = clock.s + HOLD
    for pre, delay in DELAYS.items():
        entry_s, entry = outcomes[pre + "_entry_s"], outcomes[pre + "_entry"]
        cancel = entry.isna()
        if (
            not entry_s.isna().equals(cancel)
            or (entry_s < clock.s + delay).any()
            or (entry_s >= clock.s + delay + MAX_GAP).any()
        ):
            raise ValueError("Invalid entry delay")
        for name, side in SIDES.items():
            a = _side(outcomes, pre, name)
            gross = (USD * side * (a.exit - entry)).mask(cancel, 0.0)
            timed = a.reason.isin(["time", "stop"])
            priced = timed | a.reason.eq("gap")
            hit = a.trigger.notna()
            timely = a.trigger + delay < final
            due = np.fmin(a.trigger + delay, final)
            if (
                not a.reason.isin(["time", "stop", "cancel", "gap", "unresolved"]).all()
                or not a.reason.eq("cancel").equals(cancel)
                or not a.exit.notna().equals(priced)
                or not a.low.notna().equals(priced)
                or not a.high.notna().equals(priced)
                or not np.array_equal(a.gross, gross, equal_nan=True)
                or not np.array_equal(a.stop, entry - side * clock.pts, equal_nan=True)
                or a.exit_s.isna().any()
                or (a.exit_s < entry_s).any()
                or not hit.equals(a.mark.notna())
                or (
                    hit
                    & (
                        cancel
                        | (a.trigger <= entry_s)
                        | (a.trigger > final)
                        | (a.trigger > a.exit_s)
                    )
                ).any()
                or (side * (a.mark - a.stop) > 0).any()
                or (timed & (a.exit_s < due)).any()
                or (timed & (a.exit_s >= due + MAX_GAP)).any()
                or (a.reason.eq("stop") & ~timely).any()
                or (a.reason.eq("time") & timely).any()
                or (priced & ~a.exit.between(a.low, a.high)).any()
                or (priced & ~entry.between(a.low, a.high)).any()
                or (priced & hit & ~a.mark.between(a.low, a.high)).any()
            ):
                raise ValueError(f"Inconsistent {pre} {name} settlement")


def selected(x, pre, side):
    """Keep skips and canceled orders at zero. Never impute an unpriced selected exit."""
    if not side.isin([-1, 0, 1]).all() or not x.index.equals(side.index):
        raise ValueError("Invalid side or alignment")
    out = pd.DataFrame(index=x.index)
    for k in ("exit_s", "exit", "reason", "gross", "trigger", "mark", "stop"):
        out[k] = x[f"{pre}_long_{k}"].where(side.gt(0), x[f"{pre}_short_{k}"])
    out.loc[side.eq(0), "reason"] = "pass"
    out.loc[side.eq(0), "gross"] = 0.0
    out["paid"] = out.reason.isin(["time", "gap", "stop"])
    out["cost"] = FEES[DELAYS[pre]] * out.paid
    out["net"] = (out.gross - out.cost).round(2)
    out["over"] = (-out.gross - x.pts * USD).round(2)
    return out


def _counts(rows):
    paid = rows.loc[rows.paid]
    return dict(
        counts=rows.reason.value_counts().to_dict(),
        losses=int(paid.net.lt(0).sum()),
        over=int(paid.over.gt(0).sum()),
        over_usd=round(float(paid.over.clip(lower=0).sum()), 2),
        gap_net=round(float(paid.net[paid.reason.eq("gap")].sum()), 2),
        worst_net=float(paid.net.min()) if len(paid) else None,
    )


def _controls(x, months, mask, pre):
    long = selected(x, pre, pd.Series(1, index=x.index))
    momentum = selected(x, pre, np.sign(x.es_return))
    known = mask & long.net.notna() & momentum.net.notna()
    return dict(
        clocks=int(mask.sum()),
        long=_counts(long.loc[mask]),
        momentum=_counts(momentum.loc[mask]),
        paired=months.means(
            known,
            long_gross=long.gross,
            long_cost=long.cost,
            long_net=long.net,
            momentum_gross=momentum.gross,
            momentum_cost=momentum.cost,
            momentum_net=momentum.net,
            delta=momentum.net - long.net,
        ),
    )


def _delay(x, months, side):
    """Price identical approvals twice. Isolate activation, entry, exit and fee changes."""
    n, z = (selected(x, pre, side) for pre in DELAYS)
    mask = side.ne(0)
    known = mask & n.net.notna() & z.net.notna()
    both = known & n.paid & z.paid
    entry = (USD * side * (x.n_entry - x.z_entry)).where(both, 0.0)
    exit_change = (USD * side * (z.exit - n.exit)).where(both, 0.0)
    cancel = (z.gross - n.gross).where(~both, 0.0)
    fee_count = FEES[6] * (n.paid.astype(int) - z.paid.astype(int))
    higher_fee = -(FEES[12] - FEES[6]) * z.paid
    change = z.net - n.net
    terms = dict(
        ordinary_gross=n.gross,
        ordinary_net=n.net,
        entry_change=entry,
        exit_change=exit_change,
        cancellation_gross=cancel,
        delay_gross=z.gross - n.gross,
        stress_gross=z.gross,
        cancellation_fee=fee_count,
        higher_fee=higher_fee,
        stress_net=z.net,
        net_change=change,
    )
    if not np.allclose(
        change[known],
        (entry + exit_change + cancel + fee_count + higher_fee)[known],
        atol=1e-10,
        rtol=0,
    ):
        raise ArithmeticError("Delay attribution does not reconcile")
    return dict(
        approvals=int(mask.sum()),
        days=int(x.date[mask].nunique()),
        paired_fills=int(both.sum()),
        changed_exit=int((both & n.exit_s.ne(z.exit_s)).sum()),
        changed_reason=int((both & n.reason.ne(z.reason)).sum()),
        ordinary=_counts(n.loc[mask]),
        stress=_counts(z.loc[mask]),
        totals={k: round(float(v[known].sum()), 2) for k, v in terms.items()},
        paired=months.means(known, **terms),
    )


def study(panel, days, *, sensitivity=False):
    if len(set(days)) != len(days) or not set(panel.date).issubset(days):
        raise ValueError("Expected unique scheduled calendar with all panel dates")
    report = dict(draws=DRAWS, seed=SEED, hold=HOLD)
    for period, start in (("all", "2021"), ("recent", "2025"), ("post_volume", "2026-08-01")):
        scheduled = [d for d in days if d >= start]
        if not scheduled:
            continue
        x = panel.loc[panel.date.isin(scheduled)].reset_index(drop=True)
        months = Months(scheduled, x.date)
        cash = x.cash.eq(1)
        out = report[period] = {}
        if sensitivity:
            if x.loc[~cash, "breadth_side"].ne(0).any():
                raise ValueError("Unexpected non-cash breadth order")
            combined = x.breadth_side.where(cash, x.all_side)
            out["breadth"] = _delay(x, months, x.breadth_side)
            out["combined"] = _delay(x, months, combined)
        else:
            masks = {"all": x.cash.notna(), "cash": cash, "other": ~cash}
            for scenario, pre in (("normal", "n"), ("stress", "z")):
                out[scenario] = {k: _controls(x, months, mask, pre) for k, mask in masks.items()}
    return report


def published(root=ROOT, *, sensitivity=False):
    def table(name):
        return pd.read_csv(root / f"{name}.csv.gz", float_precision="round_trip")

    days = json.loads((root.parent / "model14" / "summary.json").read_text())["days"]
    clock, outcomes = table("clock"), table("paths")
    validate(clock, outcomes)
    panel = pd.concat([clock, outcomes.drop(columns=KEY)], axis=1)
    panel = panel.loc[panel.date.ge("2021")].reset_index(drop=True)
    if sensitivity:
        learned = table("learn")
        pd.testing.assert_frame_equal(panel[KEY], learned[KEY], check_exact=True)
        panel = panel.join(learned[["breadth_side", "all_side"]])
    return study(panel, days, sensitivity=sensitivity)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rebuild", action="store_true", help="Reprice original ES observations")
    cli.add_argument("--workers", type=int, default=1)
    cli.add_argument(
        "--sensitivity", action="store_true", help="After training, decompose 6s and 12s returns"
    )
    args = cli.parse_args()
    if args.rebuild:
        rebuild(
            pd.read_csv(ROOT / "clock.csv.gz", float_precision="round_trip"), workers=args.workers
        )
    if args.sensitivity:
        dump(ROOT / "paths-delay.json", published(sensitivity=True))
    else:
        dump(ROOT / "paths.json", published())
