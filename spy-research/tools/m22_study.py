"""Closed V22 design. Reuse the exact V21 contacts and ten-minute labels."""

import argparse
import json
from pathlib import Path

import pandas as pd

from quant.m2_sim import sessions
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
from tools.m21_study import HOME as PRIOR

HOME = Path("artifacts/model22")


def _session(args):
    from quant.m22_context import extend

    day, rows, data, hashes = args
    for src, h in hashes.items():
        path = data / src / (day + ".npy")
        if (fingerprint(path) if path.is_file() else None) != h:
            raise ValueError("Underlying observations changed")
    return extend(day, load(data, day), rows, data)


def add_context(home, prior, data, workers):
    events = read(prior, "events")
    hashes = {r["date"]: r["sources"] for r in json.loads((prior / "coverage.json").read_text())}
    tasks = (
        (d, g.reset_index(drop=True), data, hashes[d])
        for d, g in events.groupby("date", sort=False)
    )
    result = pd.concat(parallel(_session, tasks, workers), ignore_index=True)
    if not result[KEY].equals(events[KEY]):
        raise ValueError("Changed opportunity set")
    table(home, "context", result)
    print("Auction fields", result.shape, flush=True)


def context(home, prior):
    e = read(prior, "events")
    c = read(home, "context")
    if not c[KEY].equals(e[KEY]) or any(k in e for k in c if k not in KEY):
        raise ValueError("Unmatched auction features")
    return pd.concat([e, c.drop(columns=KEY)], axis=1)


def train(home, prior):
    from quant.m22_learn import fit

    events = context(home, prior)
    for src, prefix in ((prior, "short_"), (home, "")):
        scores, models = fit(events, read(src, "paths"))
        save(home, prefix + "fits", models)
        table(home, prefix + "scores", scores)
        print(prefix, "accepted", scores.full_side.ne(0).sum(), flush=True)


def compare(home, prior, data):
    from quant.m21_account import replay
    from quant.m22_stats import stats

    days = sessions(EVAL, END)
    events = context(home, prior).query("date >= @EVAL").reset_index(drop=True)
    for src, prefix in ((prior, "short_"), (home, "")):
        paths = evaluated(src, "paths")
        scores = read(home, prefix + "scores")
        ledger, daily, accounts = replay(
            days, events, paths, scores, lambda day: load(data, day), deterministic=True
        )
        table(home, prefix + "ledger", ledger)
        table(home, prefix + "daily", daily)
        save(home, prefix + "accounts", accounts)
        print(
            prefix,
            {k: (v["6"]["n"], v["6"]["net_cents"]) for k, v in accounts["policies"].items()},
            flush=True,
        )
        if prefix:
            short_daily = daily
        else:
            save(home, "stats", stats(days, daily, events, paths, scores, short_daily))


def clock(home, prior, data):
    from quant.m21_clock import audit

    events = evaluated(prior, "events")
    save(
        home,
        "clock",
        audit(events, read(home, "scores"), evaluated(home, "paths"), data=data, horizon=1800),
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=DATA)
    cli.add_argument("--out", type=Path, default=HOME)
    cli.add_argument("--prior", type=Path, default=PRIOR)
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument(
        "--stage", choices=["context", "paths", "fit", "accounts", "clock", "all"], default="all"
    )
    args = cli.parse_args(argv)
    home = args.out
    home.mkdir(exist_ok=True, parents=True)
    if args.stage in ("context", "all"):
        add_context(home, args.prior, args.data, args.workers)
    if args.stage in ("paths", "all"):
        price(home, args.data, args.workers, source=args.prior, horizon=1800)
    if args.stage in ("fit", "all"):
        train(home, args.prior)
    if args.stage in ("accounts", "all"):
        compare(home, args.prior, args.data)
    if args.stage in ("clock", "all"):
        clock(home, args.prior, args.data)


if __name__ == "__main__":
    main()
