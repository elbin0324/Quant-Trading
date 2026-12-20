"""Build or cross-check V21 and V22 supplementary evidence, with optional refitting."""

import argparse
import hashlib
import json

import pandas as pd

from quant import m21_clock, m21_learn, m21_stats, m22_learn, m22_stats
from quant.m2_sim import sessions
from quant.m21_account import replay
from quant.m21_events import verify_ancestry
from quant.m21_margin import explain
from quant.m21_reconcile import verify
from quant.m21_risk import risk
from quant.m21_traces import record, recover
from tools.m20_verify import same
from tools.m21_study import END, EVAL, KEY, evaluated, read, save
from tools.m21_study import HOME as FIRST
from tools.m22_study import HOME as SECOND
from tools.m22_study import context


def load(home, key):
    return json.loads((home / (key + ".json")).read_text())


def compare(expected, actual):
    pd.testing.assert_frame_equal(
        expected.convert_dtypes(),
        actual.convert_dtypes(),
        check_dtype=False,
        check_exact=False,
        rtol=1e-11,
        atol=1e-11,
    )


def coverage(events):
    verify_ancestry(events)
    dates = load(FIRST, "coverage")
    if [r["date"] for r in dates] != list(sessions("2020-01-27", END)):
        raise ArithmeticError("Coverage calendar differs")
    groups = events.groupby("date")
    counts = groups.size().to_dict()
    first = events.loc[events.ordinal == 1].groupby("date").size().to_dict()
    for row in dates:
        day = row["date"]
        if (
            counts.get(day, 0) != row["events"]
            or first.get(day, 0) != row["first"]
            or (row["events"] and (row["roll"] or not row["sources"]["m2"]))
        ):
            raise ArithmeticError("Coverage evidence disagrees")
    if (
        events.duplicated(KEY).any()
        or (events.pivot_s >= events.confirm_s).any()
        or (events.confirm_s >= events.first_s).any()
        or (events.peer_s > events.s - 6).any()
        or ((events.volume_m + 1) * 60 + 2 > events.s).any()
    ):
        raise ArithmeticError("Invalid feature clocks")
    repeats = events[events.ordinal > 1]
    if not ((repeats.departure_s > repeats.prior_s) & (repeats.departure_s < repeats.s)).all():
        raise ArithmeticError("Repeat lacks a previous response")
    initial = events[events.ordinal == 1]
    old = read(FIRST.parent / "model15", "timing")
    from quant.m15_learn import initial_visits

    prior = initial_visits(old)
    compare(
        initial[
            KEY + ["d", "pivot_s", "origin_s", "level", "band", "excursion", "visit"]
        ].reset_index(drop=True),
        prior[KEY + ["d", "pivot_s", "origin_s", "level", "band", "excursion", "visit"]],
    )


def diagnostics(events, paths, scores, ledger):
    return dict(
        risk=risk(ledger),
        hurdle=m21_stats.hurdle(events, scores),
        margin=explain(events, paths, scores),
    )


def produce(home):
    events = evaluated(FIRST, "events")
    for prefix, horizon in [("", 600)] if home == FIRST else [("", 1800), ("short_", 600)]:
        sc = read(home, prefix + "scores")
        record(events, sc, home / (prefix + "traces.json.gz"), horizon=horizon)
        led = read(home, prefix + "ledger")
        if home == FIRST:
            for k, v in diagnostics(events, evaluated(home, "paths"), sc, led).items():
                save(home, k, v)
        else:
            save(home, prefix + "risk", risk(led))


def check(home, refit=False):
    dates = sessions(EVAL, END)
    primary = home == FIRST
    base = read(FIRST, "events") if primary else context(home, FIRST)
    coverage(base)
    events = base[base.date >= EVAL].reset_index(drop=True)
    for prefix, horizon in [("", 600)] if primary else [("short_", 600), ("", 1800)]:
        src = FIRST if horizon == 600 else SECOND
        paths = evaluated(src, "paths")
        sc = read(home, prefix + "scores")
        models = load(home, prefix + "fits")
        if refit:
            fitted, trees = (m21_learn if primary else m22_learn).fit(base, read(src, "paths"))
            compare(sc, fitted)
            same(models, trees, "refitted")
        recovered = (
            m21_learn.predict(events, paths, models)
            if primary
            else m22_learn.predict(events, models)
        )
        compare(sc, recovered)
        ledger = read(home, prefix + "ledger")
        daily = read(home, prefix + "daily")
        accounts = load(home, prefix + "accounts")
        verify(
            dates,
            events,
            paths,
            sc,
            ledger,
            daily,
            accounts,
            horizon=horizon,
            deterministic=not primary,
        )
        tapes = recover(events, sc, home / (prefix + "traces.json.gz"), paths, horizon=horizon)
        check_ledger, check_days, check_all = replay(
            dates, events, paths, sc, tapes.__getitem__, deterministic=not primary
        )
        compare(ledger, check_ledger)
        compare(daily, check_days)
        same(accounts, check_all, "cash")
        if primary:
            audit = m21_stats.stats(dates, daily, events, paths, sc)
            for k, value in diagnostics(events, paths, sc, ledger).items():
                same(load(home, k), value, k)
        else:
            same(load(home, prefix + "risk"), risk(ledger), prefix + "risk")
            if prefix:
                short_daily = daily
                continue
            audit = m22_stats.stats(dates, daily, events, paths, sc, short_daily)
        same(load(home, "stats"), audit, "statistics")
        m21_clock.verify(load(home, "clock"), events, sc, paths, horizon=horizon)
    print(
        f"{home.name} verified: forecasts, triggered paths, cash and exposure, diagnostics and clock audit",
        flush=True,
    )


def manifests(home):
    marks = load(home, "sha256")
    for name, digest in marks.items():
        if "/" in name or hashlib.sha256((home / name).read_bytes()).hexdigest() != digest:
            raise ArithmeticError(f"Manifest differs at {home.name} {name}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", type=int, choices=(21, 22))
    cli.add_argument(
        "--build",
        action="store_true",
        help="Rebuild trace and risk evidence from original local tapes",
    )
    cli.add_argument(
        "--refit", action="store_true", help="Also refit all annual models from archived inputs"
    )
    args = cli.parse_args()
    for folder in [FIRST, SECOND]:
        if args.model and str(args.model) != folder.name[-2:]:
            continue
        if args.build:
            produce(folder)
        else:
            manifests(folder)
        check(folder, args.refit)
