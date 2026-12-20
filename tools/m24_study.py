"""Enter the first sweep, estimate conditional liquidation value, and replay each portfolio."""

import argparse
from pathlib import Path

from quant import m21_account, m21_reconcile, m21_risk
from quant.m21_traces import record, recover
from tools.m20_verify import same
from tools.m21_audit import compare, manifests
from tools.m21_audit import load as report
from tools.m21_study import DATA, EVAL, KEY, evaluated, load, price, read, save, table
from tools.m23_study import DAYS, check_coverage, population, sample
from tools.m23_study import HOME as PREVIOUS

HOME = Path("artifacts/model24")


def signal(e):
    return e[KEY].assign(
        full_side=e.d, base_side=0, n_long_trail=1, n_short_trail=1, z_long_trail=1, z_short_trail=1
    )


def opportunities(home):
    e = read(home, "events")
    sc = signal(e)
    table(home, "scores", sc[sc.date >= EVAL])
    record(e, sc, home / "traces.json.gz", horizon=1800)


def train(home):
    from quant import m24_learn, m24_paths

    rev = m24_paths.reviews(read(home, "events"), read(home, "paths"), home / "traces.json.gz")
    table(home, "reviews", rev)
    actions, models = m24_learn.fit(rev)
    table(home, "actions", actions)
    save(home, "fits", models)
    print(actions.groupby("delay")[["eligible", "flatten"]].sum(), flush=True)


def variants(p, rev, act):
    from quant.m24_paths import apply

    yield "", apply(p, rev, act)
    yield "hold_", p
    yield "flat_", apply(p, rev, act.assign(flatten=act.eligible.astype(int)))


def books(home, *, tapes=None):
    e, p, sc = sample(home)
    rev, act = evaluated(home, "reviews"), read(home, "actions")
    loader = tapes.__getitem__ if tapes is not None else lambda day: load(DATA, day)
    for prefix, adjusted in variants(p, rev, act):
        ledger, daily, accounts = m21_account.replay(
            DAYS, e, adjusted, sc, loader, deterministic=True
        )
        if tapes is None:
            table(home, prefix + "ledger", ledger)
            table(home, prefix + "daily", daily)
            save(home, prefix + "accounts", accounts)
            print(
                prefix or "learned",
                [
                    (k, b["6"]["n"], b["6"]["gross_cents"], b["6"]["net_cents"])
                    for k, b in accounts["policies"].items()
                ],
                flush=True,
            )
        else:
            from quant.m24_funding import check

            compare(read(home, prefix + "ledger"), ledger)
            compare(read(home, prefix + "daily"), daily)
            same(report(home, prefix + "accounts"), accounts, prefix + "cash")
            m21_reconcile.verify(
                DAYS, e, adjusted, sc, ledger, daily, accounts, horizon=1800, deterministic=True
            )
            check(e, p, adjusted, rev, act, ledger, variant=prefix.rstrip("_") or "learned")


def diagnostics(home):
    from quant.m24_learn import support
    from quant.m24_stats import stats

    def across(key):
        return [read(home, prefix + key) for prefix in ("", "hold_", "flat_")] + [
            read(PREVIOUS, key)
        ]

    ledgers = across("ledger")
    return dict(
        stats=stats(
            DAYS, *across("daily"), evaluated(home, "reviews"), read(home, "actions"), *ledgers
        ),
        risk=m21_risk.risk(ledgers[0]),
        support=support(read(home, "reviews"), read(home, "actions"), report(home, "fits")),
    )


def verify(home):
    from quant import m24_clock, m24_learn, m24_paths

    manifests(home)
    all_e, all_p = read(home, "events"), read(home, "paths")
    check_coverage(home, all_e, sweep=True)
    e, p, sc = sample(home)
    compare(sc, signal(e))
    if not all_e.rule.eq(all_e.d).all():
        raise ArithmeticError("Position is not outward")
    tapes = recover(all_e, signal(all_e), home / "traces.json.gz", all_p, horizon=1800)
    rev = m24_paths.reviews(all_e, all_p, home / "traces.json.gz")
    compare(read(home, "reviews"), rev)
    actions, fits = m24_learn.fit(rev)
    compare(read(home, "actions"), actions)
    same(report(home, "fits"), fits, "annual fits")
    m24_learn.verify(rev, actions, fits)
    books(home, tapes=tapes)
    for key, value in diagnostics(home).items():
        same(report(home, key), value, key)
    m24_clock.verify(report(home, "clock"), e, sc, p)
    print(
        "Verified all V24 original paths, review features, forecasts, liquidation and continuation accounts, timing and diagnostics.",
        flush=True,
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
            population(HOME, DATA, args.workers, sweep=True)
        elif step == "price":
            price(HOME, DATA, args.workers, horizon=1800)
            opportunities(HOME)
        elif step == "train":
            train(HOME)
        elif step == "account":
            books(HOME)
        elif step == "stats":
            for key, value in diagnostics(HOME).items():
                save(HOME, key, value)
        elif step == "clock":
            from quant.m24_clock import audit

            e, p, sc = sample(HOME)
            save(HOME, "clock", audit(e, sc, p, data=DATA))
        else:
            verify(HOME)


if __name__ == "__main__":
    main()
