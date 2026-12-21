"""Construct and replay the integrated policy on the archived V23 and V24 clocks."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m27_context, m27_origin, m27_paths, m27_state
from tools.m17_report import manifest
from tools.m20_verify import same
from tools.m21_audit import compare, load, manifests
from tools.m21_study import DATA, fingerprint, parallel, read, save, table
from tools.m23_study import DAYS

HOME = Path("artifacts/model27")
PRIOR = HOME.parent / "model24"


def _market(arg):
    day, requests, sources = arg
    for name in ("m2", "m3bars"):
        p = DATA / name / (day + ".npy")
        if (fingerprint(p) if p.is_file() else None) != sources[name]:
            raise ValueError(f"Input changed on {day}: {name}")
    raw = np.load(DATA / "m2" / (day + ".npy"), allow_pickle=False)
    return m27_context.context(day, raw, requests.assign(s=requests["at"]), DATA)


def build_features(workers):
    e, p = m27_paths.population()
    req = m27_state.requests(e, p)
    sources = {r["date"]: r["sources"] for r in load(PRIOR, "coverage")}
    tasks = ((day, group, sources[day]) for day, group in req.groupby("date", sort=False))
    context = pd.concat(parallel(_market, tasks, workers))
    result = m27_state.assemble(req, context)
    table(HOME, "states", result)
    check = m27_state.pack(req, read(HOME, "states"))
    print(len(check), "market states", flush=True)


def train(events, outcomes, features):
    """Freeze both alternatives before letting the current year's paths teach the next fit."""
    from quant import m27_control, m27_learn

    by_year = {yr: g for yr, g in events.groupby(events.date.str[:4], sort=True)}
    expected = sorted({d[:4] for d in DAYS})
    if sorted(by_year) != ["2020", *expected]:
        raise ValueError("Unexpected research years")
    history = m27_control.examples(by_year["2020"], outcomes, features, None)
    fits = {"joint": {}, "local": {}}
    for year in expected:
        if not history or any(row.day[:4] >= year for row in history):
            raise ValueError("Training date reaches the period being forecast")
        for name, records in fits.items():
            actor = m27_learn.fit(history, joint=name == "joint")
            records[year] = actor.export()
        print(year, len(history), "paired action records", flush=True)
        if year != expected[-1]:
            joint = m27_learn.restore(fits["joint"][year])
            for continuation in (None, joint):
                history.extend(
                    m27_control.examples(by_year[year], outcomes, features, continuation)
                )
    return fits


def policies(fits):
    from quant.m27_learn import restore

    lookup = {}
    for key in ("joint", "local"):
        if set(fits[key]) != {d[:4] for d in DAYS}:
            raise ValueError("No complete calendar of frozen policies")
        lookup[key] = {}
        for year, data in fits[key].items():
            if data["joint"] != (key == "joint") or any(
                not data[stage]["latest"] or data[stage]["latest"][:4] >= year
                for stage in ("entry", "review")
            ):
                raise ValueError("Policy family or estimation dates disagree")
            lookup[key][year] = restore(data)
    for year in lookup["joint"]:
        for stage in ("entry", "review"):
            a = fits["joint"][year][stage]
            b = fits["local"][year][stage]
            for key in a:
                if key not in ("coef", "intercept") and a[key] != b[key]:
                    raise ValueError(f"Twin training inputs disagree on {year} {stage} {key}")
            for key in ("coef", "intercept"):
                if not np.array_equal(np.asarray(a[key])[..., 0], np.asarray(b[key])[..., 0]):
                    raise ValueError(f"Direct model differs on {year} {stage} {key}")
    return lookup


def books(events, outcomes, features, fits):
    from quant.m27_control import simulate

    actors = policies(fits)
    ledgers, panels = [], []
    for policy, actor in {**actors, "anchor": None, "higher": actors["joint"]}.items():
        for funding in ("continuous", "reset"):
            for delay in (6, 12):
                ledger, daily = simulate(
                    events,
                    outcomes,
                    features,
                    DAYS,
                    actor,
                    delay,
                    reset=funding == "reset",
                    cap=24000 if policy == "higher" else 12000,
                )
                labels = dict(policy=policy, funding=funding, delay=delay)
                ledgers.append(ledger.assign(**labels))
                panels.append(daily.assign(**labels))
    return pd.concat(ledgers, ignore_index=True), pd.concat(panels, ignore_index=True)


def exposure(ledger, fits):
    """Flag sizing and intraday-account inputs outside the training population."""
    out = {}
    for (policy, funding, lag), g in ledger.groupby(["policy", "funding", "delay"]):
        if policy == "anchor":
            continue
        sent = g[g.status.eq("sent")]
        clipped = 0
        outside = 0
        for r in sent.itertuples():
            training = fits["local" if policy == "local" else "joint"][r.date[:4]]["entry"][
                "support"
            ]
            span = training["risk_ticks"].get(str(r.qty))
            outside += int(span is None or not span[0] <= r.r <= span[1])
            clipped += int(not -15000 <= r.pnl_cents <= 0)
        out.setdefault(policy, {}).setdefault(funding, {})[str(lag)] = dict(
            n=len(sent), pnl_clipped=clipped, size_range_exceeded=outside
        )
    return out


def run(*, build=False, refit=False):
    from quant import m27_control, m27_gate, m27_stats

    if not build:
        manifests(HOME)
    for version in (23, 24):
        manifests(HOME.parent / f"model{version}")
    e, p = m27_paths.population()
    feat = m27_state.pack(m27_state.requests(e, p), read(HOME, "states"))
    outcomes = m27_paths.settlement(e, p)
    print("Verified", len(outcomes), "action branches", flush=True)
    print("Historical settlement checks", m27_paths.audit_legacy(e, outcomes), flush=True)
    if build:
        save(HOME, "fits", train(e, outcomes, feat))
    fits = load(HOME, "fits")
    if refit and not build:
        same(fits, train(e, outcomes, feat), "prior-year estimates")
    ledger, daily = books(e, outcomes, feat, fits)
    if build:
        table(HOME, "ledger", ledger)
        table(HOME, "daily", daily)
    else:
        compare(ledger, read(HOME, "ledger"))
        compare(daily, read(HOME, "daily"))
    m27_control.verify_anchor(ledger, daily)
    reports = {
        "origin": m27_origin.audit(),
        "gate": m27_gate.audit(ledger, fits, feat),
        "support": exposure(ledger, fits),
        "stats": m27_stats.stats(daily, ledger, days=DAYS),
    }
    for key, value in reports.items():
        if build:
            save(HOME, key, value)
        else:
            same(load(HOME, key), value, key)
    for name, books_ in reports["stats"]["books"].items():
        print(name, [(b["n"], b["net"]) for b in books_["continuous"].values()], flush=True)
    if build:
        manifest(HOME)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("extract", "fit", "check"))
    cli.add_argument("--workers", type=int, default=3)
    cli.add_argument(
        "--refit",
        action="store_true",
        help="Also regenerate training labels and refit annual models",
    )
    opts = cli.parse_args()
    if opts.action == "extract":
        m27_paths.supplement()
        build_features(opts.workers)
    else:
        run(build=opts.action == "fit", refit=opts.refit)


if __name__ == "__main__":
    main()
