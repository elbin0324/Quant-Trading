"""Walk-forward study. All outputs describe hypothetical portfolios in US dollars."""

from __future__ import annotations

import argparse
import gc
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import context, learning, structure
from .bench import bands, base_state
from .execution import Config, matched, simulate
from .execution.audit import alter
from .learning import review
from .metrics import per_year, summarize
from .models import forecast, option_overlay, research, restrict
from .risk import AGGRESSIVE, RESEARCH
from .samples import subset
from .tape import load

CONFIGS = {"base": Config(), "larger": RESEARCH, "highest": AGGRESSIVE}
STAGES = {
    "pilot": (2015, 2021),
    "validation": (2022, 2024),
    "recent": (2025, 2026),
    "history": (2018, 2026),
}
CHECKS = {
    "normal": {},
    "stress": dict(delay=3, slip=0.02),
    "arrival": dict(delay=3),
    "slippage": dict(slip=0.02),
    "tiered": dict(fee="tiered"),
    "zero": dict(fee="none", slip=0.0),
    "long": dict(long_only=True),
    "overshoot": dict(stop_slip=0.02),
    "close_only": dict(mode="close_only"),
    "severe": dict(stop_slip=0.02, slip=0.02, delay=3),
    "optimistic": dict(mode="target_first"),
}


def write(frame, file):
    frame.to_csv(file, index=False, float_format="%.11g", compression="infer")


def sliced(env, lo, hi, variant="integrated"):
    pred, models = forecast(env, hi, variant, start=lo)
    o, ctl = learning.apply(env.panel, pred, management="fixed", calibrated=False)
    return pred, models, o, ctl


class Experiment:
    def __init__(self, src, dst, stage, cboe):
        self.src = Path(src)
        self.out = Path(dst) / stage
        self.out.mkdir(parents=True, exist_ok=True)
        self.stage = stage
        self.lo, self.hi = STAGES[stage]
        self.cboe = Path(cboe)
        self.log = []
        self.by_year = []
        self.by_day = []
        print("building", stage, self.lo, self.hi, flush=True)
        self.env = research(self.src, self.hi, cboe=self.cboe)
        self.data = self.env.data
        self.pred, self.models, self.o, self.ctl = sliced(self.env, self.lo, self.hi)
        learning.save_models(self.out / "models.json", self.models)
        assert len(self.models) == self.hi - self.lo + 1
        scores = structure.explain(self.env.panel, self.models, self.o, self.env.zones)
        write(scores, self.out / "rationale.csv.gz")
        write(self.o, self.out / "proposals.csv.gz")
        print("annual models through", self.hi, "proposed", len(self.o), flush=True)

    def account(
        self,
        name,
        orders,
        controls,
        cfg=Config(),
        scenarios=("normal", "stress"),
        *,
        data=None,
        samples=None,
        full=(),
        start=None,
    ):
        book = None
        for s in scenarios:
            c = replace(cfg, **CHECKS[s])
            r = simulate(self.data if data is None else data, orders, c, controls, samples=samples)
            lo = start or self.lo
            row = summarize(r, lo, name=name, scenario=s, config=c, end=self.hi)
            self.log.append(row)
            d = r.daily.loc[r.daily.date >= lo * 10000].copy()
            self.by_day.append(d.assign(name=name, scenario=s))
            self.by_year.append(per_year(r, lo).assign(name=name, scenario=s))
            if s == "normal":
                book = r
            if s in full:
                path = self.out / name / s
                path.mkdir(parents=True, exist_ok=True)
                for col in ("decisions", "trades", "fills", "stops"):
                    write(getattr(r, col), path / (col + ".csv.gz"))
                write(d, path / "daily.csv")
            print(name, s, row["trades"], row["net"], row["marked_dd"], flush=True)
        return book

    def core(self):
        # Study the economic impact of entry costs and lag without changing historical proposals.
        wide = tuple(k for k in CHECKS if k != "optimistic")
        self.bases = {}
        for name, cfg in CONFIGS.items():
            full = ("normal", "stress") if name != "highest" else ("normal",)
            self.bases[name] = self.account(
                name,
                self.o,
                self.ctl,
                cfg,
                wide if name != "highest" else ("normal", "stress"),
                full=full,
            )
        for key, mask in [
            ("flip", -self.o.side),
            ("all_long", np.ones(len(self.o))),
            ("all_short", -np.ones(len(self.o))),
        ]:
            self.account(key, self.o.assign(side=mask), {}, scenarios=("normal",))
        self.save()

    def manage(self):
        comparisons = []
        for name in ("base", "larger"):
            cfg = CONFIGS[name]
            base = self.bases[name]
            for label in ("full1", "half1", "trail", "thirds", "hold45", "hold180", "to_close"):

                def modify(df):
                    if label in ("hold45", "hold180", "to_close"):
                        return df.assign(
                            hold={"hold45": 45, "hold180": 180, "to_close": 390}[label]
                        )
                    return alter(df, label)

                actual = self.account(
                    name + "_" + label,
                    modify(self.o),
                    {},
                    cfg,
                    ("normal", "stress", "optimistic")
                    if label in ("full1", "half1", "thirds")
                    else ("normal", "stress"),
                    full=("normal",) if label in ("thirds", "hold180") else (),
                )
                same = matched(self.data, modify(base.trades), cfg).paths
                if not same.status.eq("filled").all():
                    raise RuntimeError("unresolved matched exits")
                a = actual.trades.set_index("order_id")
                b = base.trades.set_index("order_id")
                paired = same.set_index("order_id")
                common = b.index.intersection(a.index)
                new_only = a.index.difference(b.index)
                old_only = b.index.difference(a.index)
                pieces = [
                    (paired.net - b.net).sum(),
                    (a.net[common] - paired.net[common]).sum(),
                    a.net[new_only].sum(),
                    -paired.net[old_only].sum(),
                ]
                np.testing.assert_allclose(sum(pieces), a.net.sum() - b.net.sum(), atol=0.005)
                comparisons.append(
                    dict(
                        account=name,
                        policy=label,
                        base=len(b),
                        funded=len(a),
                        shared=len(common),
                        added=len(new_only),
                        removed=len(old_only),
                        matched_gross=paired.gross.sum() - b.gross.sum(),
                        extra_fees=paired.fees.sum() - b.fees.sum(),
                        same_entry_change=pieces[0],
                        sizing_change=pieces[1],
                        new_positions=pieces[2],
                        removed_positions=pieces[3],
                        funded_change=sum(pieces),
                    )
                )
        write(pd.DataFrame(comparisons), self.out / "position_effects.csv")
        for aft in (45, 90):
            rs = review.states(self.data, self.env.panel, after=aft)
            models = review.fit_reviews(self.env.panel, rs, first=self.lo, last=self.hi)
            (self.out / f"hold{aft}.json").write_text(
                json.dumps(models, sort_keys=True, allow_nan=False) + "\n"
            )
            for scenario in ("normal", "stress"):
                if scenario == "stress":
                    rs = review.states(self.data, self.env.panel, after=aft, delay=3, labels=False)
                values = review.decisions(self.env.panel, rs, models)
                o = review.amend(self.env.panel, self.o, values, after=aft)
                for name in ("base", "larger"):
                    self.account(
                        f"{name}_review{aft}", o, {}, CONFIGS[name], (scenario,), full=("normal",)
                    )
                del rs
        self.save()

    def reliability(self):
        # Remove a feed, or ignore suspect wicks in every feature only. Execution
        # always sees the original price tape. Frozen model weights in both runs.
        for case in ("no_premarket", "guard_wicks"):
            current = dict(self.data)
            if case == "no_premarket":
                for k in ("premarket_high", "premarket_low"):
                    current[k] = np.full_like(self.data[k], np.nan)
            else:
                current["bars"] = self.data["bars"].copy()
                o, h, lo, c, v = np.moveaxis(current["bars"], -1, 0)
                h[:] = np.where(h > np.maximum(o, c) * 1.01, np.maximum(o, c), h)
                lo[:] = np.where(lo < np.minimum(o, c) * 0.99, np.minimum(o, c), lo)
            z = structure.build(
                current["dates"],
                current["bars"],
                current["valid"],
                levels={k: current[k] for k in structure.LEVELS},
            )
            panel = learning.make_panel(
                current, z, context.build(current, self.cboe)[0], labels=False
            )
            o, ctl = learning.apply(
                panel, learning.predict(panel, self.models), management="fixed", calibrated=False
            )
            self.account(case, o, ctl)
            del z, panel
        self.save()

    def comparisons(self):
        # Removing a group requires re-fitting, not deleting its fitted contribution.
        for family in ("flow", "core", "nozone", "nocontext"):
            _, _, o, ctl = sliced(self.env, self.lo, self.hi, family)
            self.account(family, o, ctl)
        o, ctl = learning.apply(self.env.panel, self.pred, management="fixed", calibrated=True)
        self.account("calibrated", o, ctl)
        st = base_state(self.data)
        for label, kw in [
            ("band", dict()),
            ("band_wide", dict(width=1.5)),
            ("market", dict(option="rth", exit_policy="hold")),
            ("close", dict(option="close", exit_policy="hold")),
        ]:
            o, ctl = bands(self.data, st, **kw)
            self.account(label, restrict(o, self.data, self.lo), ctl)
        del st
        for lag, level in [(1, "grid"), (1, "oi"), (1, "gamma"), (2, "gamma")]:
            aug, _, opt = option_overlay(
                self.env, self.src, self.pred, lag, level, self.hi, self.lo
            )
            o, ctl = learning.apply(self.env.panel, aug, management="fixed", calibrated=False)
            label = level + str(lag)
            self.account(label, o, ctl)
            share = opt["has"].any(1)
            selected = share[o.day.values]
            self.account(label + "_mapped", o[selected], ctl, scenarios=("normal",))
            self.account(
                label + "_control", self.o[share[self.o.day.values]], {}, scenarios=("normal",)
            )
            del aug, opt
        self.save()

    def feeds(self):
        lo = max(self.lo, 2020)
        samples = subset(load(self.src / "samples.npz"), len(self.data["dates"]))
        original = restrict(self.o, self.data, lo)
        for key in ("base", "larger"):
            r = self.account(
                key + "_sampled",
                original,
                {},
                CONFIGS[key],
                samples=samples,
                start=lo,
                full=("normal", "stress"),
            )
            m = self.account(
                key + "_same_period",
                original,
                {},
                CONFIGS[key],
                start=lo,
                scenarios=("normal",),
                full=("normal",),
            )
            wl = r.trades.set_index("order_id")
            ml = m.trades.set_index("order_id")
            common = wl.index.intersection(ml.index)
            if len(common):
                imp = pd.DataFrame(
                    {
                        "date": ml.date[common],
                        "t": ml.t[common],
                        "side": ml.side[common],
                        "entry_delta": wl.entry[common] - ml.entry[common],
                        "exit_second": wl.exit_s[common],
                        "minute_net": ml.net[common],
                        "sample_net": wl.net[common],
                        "minute_reason": ml.reason[common],
                        "sample_reason": wl.reason[common],
                    }
                )
                write(imp.reset_index(), self.out / (key + "_common_sample.csv.gz"))
        del samples
        gc.collect()
        if self.hi >= 2023:
            # Reuse the annual weights to distinguish fill sensitivity from input sensitivity.
            alt = {
                k: v[: len(self.data["dates"])] for k, v in load(self.src / "alternate.npz").items()
            }
            np.testing.assert_array_equal(alt["dates"], self.data["dates"])
            for key in ("base", "larger"):
                self.account(
                    key + "_alternate_fills", self.o, {}, CONFIGS[key], data=alt, full=("normal",)
                )
            ctx, _ = context.build(alt, self.cboe)
            z = structure.build(
                alt["dates"],
                alt["bars"],
                alt["valid"],
                levels={k: alt[k] for k in structure.LEVELS},
            )
            alt_panel = learning.make_panel(alt, z, ctx, labels=False)
            preds = learning.predict(alt_panel, self.models)
            o, ctl = learning.apply(alt_panel, preds, management="fixed", calibrated=False)
            for key in ("base", "larger"):
                self.account(key + "_alternate", o, ctl, CONFIGS[key], data=alt, full=("normal",))
        self.save()

    def save(self):
        write(pd.DataFrame(self.log), self.out / "summary.csv")
        write(pd.concat(self.by_year), self.out / "years.csv")
        write(pd.concat(self.by_day), self.out / "sessions.csv.gz")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("data", type=Path)
    p.add_argument("cboe", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("stage", choices=list(STAGES))
    p.add_argument("--core-only", action="store_true")
    args = p.parse_args()
    r = Experiment(args.data, args.out, args.stage, args.cboe)
    r.core()
    if not args.core_only:
        r.manage()
        r.feeds()
        r.reliability()
        r.comparisons()


if __name__ == "__main__":
    main()
