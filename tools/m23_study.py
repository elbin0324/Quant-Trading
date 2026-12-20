"""Generate and independently replay auction response experiments on archived ES paths."""

import argparse
from pathlib import Path

import pandas as pd

from quant.m2_sim import sessions
from quant.m21_account import replay
from quant.m21_risk import risk
from quant.m21_traces import record, recover
from tools.m20_verify import same
from tools.m21_audit import compare, manifests
from tools.m21_audit import load as report
from tools.m21_study import (
    DATA,
    END,
    EVAL,
    KEY,
    evaluated,
    fingerprint,
    load,
    parallel,
    price,
    read,
    save,
    table,
)
from tools.m21_study import HOME as FIRST

HOME = Path("artifacts/model23")
DAYS = list(sessions(EVAL, END))


def _day(args):
    row, data, sweep = args
    if sweep:
        from quant.m24_events import events
    else:
        from quant.m23_events import events
    day = row["date"]
    if row["roll"] or not row["sources"]["m2"]:
        return day, None, {}
    for name, digest in row["sources"].items():
        path = data / name / f"{day}.npy"
        if (fingerprint(path) if path.is_file() else None) != digest:
            raise ValueError(f"Source differs from V21 at {day} {name}")
    frame = events(day, load(data, day), data)
    if len(frame) and not frame.date.eq(day).all():
        raise ValueError("Date mismatch in range response")
    return day, frame if len(frame) else None, frame.attrs["counts"]


def population(home, data, workers, *, sweep=False):
    coverage = report(FIRST, "coverage")
    frames = []
    for row, (day, frame, counts) in zip(
        coverage, parallel(_day, ((r, data, sweep) for r in coverage), workers), strict=True
    ):
        if row["date"] != day:
            raise ValueError("Session order differs")
        del row["first"]
        row.update(events=0 if frame is None else len(frame), counts=counts)
        if frame is not None:
            frames.append(frame)
    visits = pd.concat(frames, ignore_index=True)
    if visits.duplicated(KEY).any() or not visits.sort_values(KEY).index.equals(visits.index):
        raise ValueError("Non-unique or unordered decisions")
    table(home, "events", visits)
    save(home, "coverage", coverage)
    print(f"{len(visits)} eligible decisions", flush=True)


def train(home):
    from quant.m23_learn import fit

    scores, models = fit(read(home, "events"), read(home, "paths"))
    save(home, "fits", models)
    table(home, "scores", scores)
    print(f"{len(scores)} rule, {scores.base_side.ne(0).sum()} after ML", flush=True)


def sample(home):
    return [evaluated(home, k) for k in ("events", "paths", "scores")]


def books(events, paths, scores, loader):
    for prefix, sc in (
        ("", scores),
        ("mirror_", scores.assign(full_side=-scores.full_side, base_side=0)),
    ):
        yield prefix, replay(DAYS, events, paths, sc, loader, deterministic=True)


def account(home, data):
    e, p, sc = sample(home)
    record(e, sc, home / "traces.json.gz", data=data, horizon=1800)
    for prefix, (ledger, daily, accounts) in books(e, p, sc, lambda day: load(data, day)):
        table(home, prefix + "ledger", ledger)
        table(home, prefix + "daily", daily)
        save(home, prefix + "accounts", accounts)
        print(
            prefix or "rule",
            [(k, b["6"]["n"], b["6"]["net_cents"]) for k, b in accounts["policies"].items()],
            flush=True,
        )


def diagnostics(home, e, p, sc):
    from quant import m23_latency, m23_stats

    led = read(home, "ledger")
    return dict(
        risk=risk(led),
        latency=m23_latency.audit(e, p, led, home / "traces.json.gz"),
        stats=m23_stats.stats(DAYS, read(home, "daily"), e, p, sc, read(home, "mirror_daily")),
    )


def check_coverage(home, events, *, sweep=False):
    counts = events.groupby("date").size().to_dict()
    rows = report(home, "coverage")
    for row, original in zip(rows, report(FIRST, "coverage"), strict=True):
        if {k: v for k, v in original.items() if k not in ("first", "events")} != {
            k: v for k, v in row.items() if k not in ("counts", "events")
        }:
            raise ValueError("Source provenance differs")
        if row["events"] != counts.pop(row["date"], 0) or (
            row["events"] and (row["roll"] or not row["sources"]["m2"])
        ):
            raise ValueError("Response calendar differs")
    if counts or events.duplicated(KEY).any() or events.duplicated(["date", "kind", "d"]).any():
        raise ValueError("Unexpected or duplicated activation")
    signed = (events.mark - events.level_tick) * events.d
    if not (
        events.d.isin([-1, 1])
        & events.kind.isin(["pre", "open"])
        & (
            (events.s.eq(events.sweep_s) & events.mark.eq(events.sweep_mark))
            if sweep
            else (events.s - events.sweep_s).between(60, 69)
        )
        & ((events.sweep_mark - events.level_tick) * events.d >= events.band)
        & (signed.abs() >= events.band)
        & ((events.mark - events.level_tick) * events.rule >= events.band)
        & events.rule.isin([-1, 1])
        & (events.band >= 2)
        & (events.r >= 12)
    ).all():
        raise ValueError("Incorrect response or decision timing")


def verify(home):
    from quant import m23_clock, m23_learn
    from quant.m21_reconcile import verify_rule

    manifests(home)
    all_events = read(home, "events")
    check_coverage(home, all_events)
    e, p, sc = sample(home)
    fits = report(home, "fits")
    m23_learn.verify(e, sc, fits)
    fitted, models = m23_learn.fit(all_events, read(home, "paths"))
    compare(sc, fitted)
    same(fits, models, "annual fits")
    tapes = recover(e, sc, home / "traces.json.gz", p, horizon=1800)
    for prefix, (ledger, daily, accounts) in books(e, p, sc, tapes.__getitem__):
        compare(read(home, prefix + "ledger"), ledger)
        compare(read(home, prefix + "daily"), daily)
        same(report(home, prefix + "accounts"), accounts, prefix + "cash")
        verify_rule(DAYS, e, p, sc, ledger, daily, accounts, mirror=bool(prefix))
    for key, value in diagnostics(home, e, p, sc).items():
        same(report(home, key), value, key)
    m23_clock.verify(report(home, "clock"), e, sc, p)
    print(
        "Verified V23 fits, all response paths, marked and settled accounts, diagnostics and timing."
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "steps",
        nargs="+",
        choices=("events", "price", "train", "account", "stats", "clock", "check"),
    )
    cli.add_argument("--workers", type=int, default=3)
    args = cli.parse_args()
    HOME.mkdir(exist_ok=True, parents=True)
    for step in args.steps:
        if step == "events":
            population(HOME, DATA, args.workers)
        elif step == "price":
            price(HOME, DATA, args.workers, horizon=1800)
        elif step == "train":
            train(HOME)
        elif step == "account":
            account(HOME, DATA)
        elif step == "stats":
            for key, value in diagnostics(HOME, *sample(HOME)).items():
                save(HOME, key, value)
        elif step == "clock":
            from quant.m23_clock import audit

            e, p, sc = sample(HOME)
            save(HOME, "clock", audit(e, sc, p, data=DATA))
        else:
            verify(HOME)


if __name__ == "__main__":
    main()
