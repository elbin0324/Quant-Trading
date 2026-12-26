"""Run funded SPY simulations on a predeclared chronological block."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from ..m28 import context, execution, learning, metrics, models, structure
from ..m28.execution.audit import alter
from ..m28.learning import peers
from ..m28.risk import RESEARCH
from ..m28.samples import subset
from ..m28.structure import auction, combined
from ..m28.suite import CHECKS, STAGES, write
from ..m28.tape import load
from . import capital, confirmation


def approval(panel, raw, marks, snapshot=None, *, roll=True, lag=1, vix=False):
    return peers.score(
        panel,
        raw,
        marks,
        mask_roll=roll,
        lag=lag,
        include_vix=vix,
        snapshot=snapshot,
    )


def annotate(env, annual, orders, q, raw):
    scores = structure.explain(env.panel, annual, orders.drop(columns=["forecast"]), env.zones)
    d = orders.day.to_numpy()
    k = np.searchsorted(env.panel.times, orders.t.to_numpy())
    s = (orders.side.to_numpy() < 0).astype(int)
    scores["peer_effect"] = q[d, k, s] - raw[d, k, s]
    scores["adjusted"] = q[d, k, s]
    scores["other"] = q[d, k, 1 - s]
    scores["roll_masked"] = peers.roll_window(env.panel.dates)[d]
    votes, _, _ = confirmation.signals(env.panel, q)
    scores["previous_5"] = confirmation.lag(votes)[d, k]
    scores["previous_10"] = confirmation.lag(votes, 2)[d, k]
    np.testing.assert_allclose(scores.score + scores.peer_effect, orders.forecast, atol=1e-8)
    if not ((scores.side == scores.previous_5) | (scores.side == scores.previous_10)).all():
        raise ValueError("failed confirmation test")
    return scores


def build(src, archive, end):
    env = models.research(src, end, cboe=archive / "m14cboe")
    quotes, audit = peers.marks(archive / "m2", env.panel.dates)
    pred, annual = models.forecast(env, end, start=2015)
    raw = pred.raw[:, :, 2, :].copy()
    snapshot = {}
    q, slopes = approval(env.panel, raw, quotes, snapshot)
    return env, quotes, audit, annual, raw, q, slopes, snapshot


def run(src, archive, dst, stage, *, small=False):
    lo, hi = STAGES[stage]
    out = dst / stage
    out.mkdir(exist_ok=True, parents=True)
    env, quotes, audit, annual, raw, q, slopes, snapshot = build(src, archive, hi)
    p = env.panel
    data = env.data
    years = p.dates // 10000
    learning.save_models(out / "annual.json", annual)
    (out / "peer_state.json").write_text(json.dumps(snapshot, allow_nan=False))
    write(pd.DataFrame(audit), out / "peer_minutes.csv")
    write(pd.DataFrame(slopes, columns=snapshot["names"]).assign(date=p.dates), out / "slopes.csv")
    summary = []
    ann = []
    daily = []

    def save():
        write(pd.DataFrame(summary), out / "summary.csv")
        write(pd.concat(ann, ignore_index=True), out / "years.csv")
        write(pd.concat(daily, ignore_index=True), out / "sessions.csv.gz")

    def replay(
        name,
        orders,
        controls,
        cfg=RESEARCH,
        *,
        cases=("normal", "stress"),
        detail=(),
        feed=data,
        samples=None,
        start=lo,
    ):
        orders = models.restrict(orders, feed, start, hi)
        for case in cases:
            opts = dict(slip=0.04, delay=3, stop_slip=0.05) if case == "extreme" else CHECKS[case]
            adj = replace(cfg, **opts)
            r = execution.simulate(feed, orders, adj, controls, samples=samples)
            if not r.summary["resolved"]:
                raise ValueError(f"unresolved {name}/{case}")
            stats = metrics.summarize(r, start, name=name, scenario=case, config=adj, end=hi)
            summary.append(stats | capital.path_risk(r, adj, start, hi))
            ann.append(metrics.per_year(r, start).assign(name=name, scenario=case))
            d = r.daily.loc[r.daily.date // 10000 >= start]
            daily.append(d.assign(name=name, scenario=case))
            print(
                stage,
                name,
                case,
                stats["trades"],
                stats["net"],
                stats["loss_minus_top5"],
                stats["low_day"],
                flush=True,
            )
            if case in detail:
                folder = out / name / case
                folder.mkdir(exist_ok=True, parents=True)
                for key in ("fills", "trades", "decisions", "stops"):
                    write(getattr(r, key), folder / (key + ".csv.gz"))
                write(d, folder / "daily.csv")
            if name == "primary" and case == "normal" and stage in ("history", "recent"):
                (out / "visits.json").write_text(
                    json.dumps(structure.episodes(data, env.zones, r.trades), allow_nan=False)
                )

    o, ctl = confirmation.plan(p, q, "repeat", "reverse")
    o = models.restrict(o, data, lo, hi)
    write(o, out / "opportunities.csv.gz")
    # Sparse reverse actions are all that is needed for an independent account replay.
    d_rev, t_rev = np.where(ctl["exit_long"] | ctl["exit_short"])
    write(
        pd.DataFrame(
            dict(day=d_rev, t=t_rev, side=np.where(ctl["exit_long"][d_rev, t_rev], -1, 1))
        ),
        out / "changes.csv.gz",
    )
    write(annotate(env, annual, o, q, raw), out / "rationale.csv.gz")
    replay(
        "primary",
        o,
        ctl,
        cases=tuple(k for k in CHECKS if k != "optimistic") + ("extreme",),
        detail=("normal", "stress"),
    )
    save()
    if small:
        return
    for alt, params in [
        ("raw", None),
        ("unmasked", dict(roll=False)),
        ("lag5", dict(lag=5)),
        ("vix", dict(vix=True)),
    ]:
        scores = raw if params is None else approval(p, raw, quotes, **params)[0]
        replay(alt, *confirmation.plan(p, scores, "repeat", "reverse"))
    for name, entry, exit, horizon in [
        ("smooth", "smooth", "reverse", 390),
        ("now", "now", "reverse", 390),
        ("hold", "repeat", "hold", 390),
        ("timeout", "repeat", "hold", 90),
        ("two_reversals", "repeat", "repeat", 390),
    ]:
        replay(name, *confirmation.plan(p, q, entry, exit, horizon=horizon))
    for method in ("full1", "half1", "trail", "thirds"):
        replay(method, alter(o, method), ctl)
    af = combined.failure_orders(p, auction.record(data, p), RESEARCH)
    replay("auction", af, {})
    union = models.restrict(combined.union(p, o, ctl, af, avoid_opposite=True), data, lo, hi)
    write(union, out / "combined_proposals.csv.gz")
    replay(
        "combined",
        union,
        ctl,
        cases=("normal", "stress", "extreme", "long", "tiered"),
        detail=("normal", "stress"),
    )
    replay(
        "combined_three",
        union,
        ctl,
        capital.PROFILES["three"],
        cases=("normal", "stress", "extreme"),
        detail=("normal", "stress"),
    )
    replay(
        "combined_18",
        union,
        ctl,
        capital.PROFILES["below_two"],
        cases=("normal", "stress", "extreme"),
    )
    for variant in ("half1", "thirds", "trail"):
        replay("combined_" + variant, alter(union, variant), ctl)
    replay(
        "mirror",
        o.assign(side=-o.side),
        dict(exit_long=ctl["exit_short"], exit_short=ctl["exit_long"]),
    )
    for key, cfg in capital.PROFILES.items():
        if key != "fixed150":
            replay(
                key,
                o,
                ctl,
                cfg,
                cases=("normal", "stress", "extreme"),
                detail=("normal", "stress") if key in ("three", "three_wide", "below_two") else (),
            )
    save()
    # Independent prices for fills, then a complete regenerate of the inputs and
    # peer learning history at the frozen original annual weights.
    if hi >= 2023:
        alt = {k: v[: len(years)] for k, v in load(src / "alternate.npz").items()}
        np.testing.assert_array_equal(alt["dates"], p.dates)
        replay("alt_fills", o, ctl, feed=alt)
        z = structure.build(
            p.dates, alt["bars"], alt["valid"], levels={k: alt[k] for k in structure.LEVELS}
        )
        other = learning.make_panel(alt, z, context.build(alt, archive / "m14cboe")[0])
        alt_raw = learning.predict(other, annual).raw[:, :, 2, :]
        alt_q = approval(other, alt_raw, quotes)[0]
        replay("alt_full", *confirmation.plan(other, alt_q, "repeat", "reverse"), feed=alt)
        other_o, other_ctl = confirmation.plan(other, alt_q, "repeat", "reverse")
        other_af = combined.failure_orders(other, auction.record(alt, other), RESEARCH)
        replay(
            "combined_alt",
            combined.union(other, other_o, other_ctl, other_af, avoid_opposite=True),
            other_ctl,
            feed=alt,
        )
        del alt, z, other, alt_raw, alt_q
    samples = subset(load(src / "samples.npz"), len(p.dates))
    replay("sampled", o, ctl, start=max(2020, lo), samples=samples, detail=("normal",))
    replay("matched_window", o, ctl, start=max(2020, lo))
    replay("combined_sampled", union, ctl, start=max(2020, lo), samples=samples)
    replay("combined_window", union, ctl, start=max(2020, lo))
    save()
    if stage == "history":
        learning.save_models(out / "next.json", learning.fit_next(p))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("--small", action="store_true")
    run(**vars(parser.parse_args()))
