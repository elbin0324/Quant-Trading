"""Price the closing and overnight hypotheses with independent timed exits."""

import argparse
from pathlib import Path

import pandas as pd

from quant.m21_account import replay
from quant.m21_traces import record, recover
from tools.m20_verify import same
from tools.m21_audit import compare, manifests
from tools.m21_audit import load as report
from tools.m21_study import (
    DATA,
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
from tools.m23_study import DAYS

HOME = Path("artifacts/model25")
NIGHT = HOME.parent / "model26"


def _horizon(home):
    return 7200 if home == NIGHT else 1800


def _day(args):
    from quant.m25_events import previous

    row, data, night = args
    if night:
        from quant.m26_events import events
    else:
        from quant.m25_events import events
    day = row["date"]
    prev = previous(day)
    file = data / "m2" / f"{prev}.npy"
    prior = fingerprint(file) if file.exists() else None
    bars = data / "m3bars" / (prev + ".npy")
    row.update(
        previous=prev,
        prior_sha256=prior,
        prior_bars=fingerprint(bars) if bars.is_file() else None,
        counts={},
        events=0,
    )
    if night:
        flow = data / "m4flow" / (prev + ".npy")
        row.update(prior_flow=fingerprint(flow) if flow.is_file() else None)
    del row["first"]
    if row["roll"] or not row["sources"]["m2"]:
        return row, None
    for name, digest in row["sources"].items():
        p = data / name / f"{day}.npy"
        if (fingerprint(p) if p.exists() else None) != digest:
            raise ValueError(f"Changed source at {day}, {name}")
    frame = events(day, load(data, day), data)
    if len(frame) > 1 or (
        len(frame) and (frame.date.iat[0] != day or frame.prev_date.iat[0] != prev or prior is None)
    ):
        raise ValueError("Invalid sample clock")
    row.update(counts=frame.attrs["counts"], events=len(frame))
    return row, frame if len(frame) else None


def population(home, data, workers):
    rows, parts = zip(
        *parallel(_day, ((r, data, home == NIGHT) for r in report(FIRST, "coverage")), workers),
        strict=True,
    )
    events = pd.concat([f for f in parts if f is not None], ignore_index=True)
    table(home, "events", events)
    save(home, "coverage", rows)
    print(len(events), "qualified observations", flush=True)


def signals(e, always=False):
    return e[KEY].assign(
        full_side=1 if always else e.d,
        base_side=0 if always else e.open_side,
        n_long_trail=1,
        n_short_trail=1,
        z_long_trail=1,
        z_short_trail=1,
    )


def opportunities(home, workers):
    from quant.m25_paths import convert

    price(home, DATA, workers, horizon=_horizon(home), paired_only=True)
    e = read(home, "events")
    record(e, signals(e, True), home / "traces.json.gz", horizon=_horizon(home))
    p = convert(e, read(home, "paths"), home / "traces.json.gz", horizon=_horizon(home))
    table(home, "timed", p)
    table(home, "scores", signals(e[e.date >= EVAL]))


def sample(home):
    return [evaluated(home, k) for k in ("events", "timed", "scores")]


def account(home, *, tapes=None):
    e, p, sc = sample(home)
    loader = tapes.__getitem__ if tapes is not None else lambda day: load(DATA, day)
    for prefix, x in (("", sc), ("long_", signals(e, True))):
        ledger, daily, accounts = replay(DAYS, e, p, x, loader, deterministic=True)
        if tapes is None:
            table(home, prefix + "ledger", ledger)
            table(home, prefix + "daily", daily)
            save(home, prefix + "accounts", accounts)
            print(
                prefix or "primary",
                [
                    (k, b["6"]["n"], b["6"]["gross_cents"], b["6"]["net_cents"])
                    for k, b in accounts["policies"].items()
                ],
                flush=True,
            )
        else:
            compare(read(home, prefix + "ledger"), ledger)
            compare(read(home, prefix + "daily"), daily)
            same(report(home, prefix + "accounts"), accounts, prefix + "cash")


def diagnostics(home):
    if home == NIGHT:
        from quant import m26_funding as funding
        from quant import m26_pressure as pressure
        from quant import m26_stats as stats
    else:
        from quant import m25_funding as funding
        from quant import m25_pressure as pressure
        from quant import m25_stats as stats

    e, p, sc = sample(home)
    accounts = {}
    for prefix in ("", "long_"):
        accounts[prefix or "primary"] = funding.check(
            e,
            p,
            sc,
            read(home, prefix + "ledger"),
            read(home, prefix + "daily"),
            report(home, prefix + "accounts"),
            long=bool(prefix),
        )
    return dict(
        stats=stats.stats(DAYS, read(home, "daily"), read(home, "long_daily"), e, p, sc),
        funding=accounts,
        pressure=pressure.audit(e, p),
    )


def verify(home):
    from quant import m25_events, m25_paths

    if home == NIGHT:
        from quant import m26_clock as clock
        from quant import m26_events as detector
    else:
        from quant import m25_clock as clock
        from quant import m25_events as detector

    manifests(home)
    e, p = read(home, "events"), read(home, "paths")
    detector.verify(e)
    seen = e.date.tolist()
    coverage = report(home, "coverage")
    if seen != [r["date"] for r in coverage if r["events"]]:
        raise ValueError("Coverage mismatch")
    src = report(FIRST, "coverage")
    by_day = {r["date"]: r["sources"] for r in src}
    for row, original in zip(coverage, src, strict=True):
        if any(
            row[k] != original[k] for k in ["date", "sources", "observations", "roll", "period"]
        ):
            raise ValueError("Session evidence mismatch")
        if home == NIGHT and row["events"] and not row["prior_flow"]:
            raise ValueError("No prior flow source")
        if row["previous"] != m25_events.previous(row["date"]) or (
            row["events"]
            and (
                row["roll"]
                or not row["prior_sha256"]
                or by_day.get(row["previous"], {}).get("m2") != row["prior_sha256"]
                or by_day.get(row["previous"], {}).get("m3bars") != row["prior_bars"]
            )
        ):
            raise ValueError("Missing prior session")
    tapes = recover(
        e.assign(d=1), signals(e, True), home / "traces.json.gz", p, horizon=_horizon(home)
    )
    compare(
        read(home, "timed"),
        m25_paths.convert(e, p, home / "traces.json.gz", horizon=_horizon(home)),
    )
    ev, paths, sc = sample(home)
    compare(sc, signals(ev))
    account(home, tapes=tapes)
    for k, v in diagnostics(home).items():
        same(report(home, k), v, k)
    clock.verify(report(home, "clock"), ev, sc, paths)
    print(
        f"Verified {home.name} dated anchors, directional decisions, prices, cash, risk and statistical comparisons."
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "steps", nargs="+", choices=("events", "price", "account", "stats", "clock", "check")
    )
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument("--dated", type=Path, default=DATA / "tednovak.zip")
    cli.add_argument(
        "--overnight", action="store_true", help="Run V26 overnight instead of V25 close."
    )
    args = cli.parse_args()
    home = NIGHT if args.overnight else HOME
    home.mkdir(exist_ok=True, parents=True)
    for step in args.steps:
        if step == "events":
            population(home, DATA, args.workers)
        elif step == "price":
            opportunities(home, args.workers)
        elif step == "account":
            account(home)
        elif step == "stats":
            for k, v in diagnostics(home).items():
                save(home, k, v)
        elif step == "clock":
            if args.overnight:
                from quant.m26_clock import audit
            else:
                from quant.m25_clock import audit

            e, p, sc = sample(home)
            save(home, "clock", audit(e, sc, p, data=DATA, dated=args.dated))
        else:
            verify(home)


if __name__ == "__main__":
    main()
