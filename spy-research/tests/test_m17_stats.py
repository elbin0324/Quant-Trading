"""V17 paired cashflow, mirrored gross errors and scrambled ETF refits."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m17_learn as learner
    from quant.m17_sign import reference
    from quant.m17_stats import diagnostics, validate
    from tools.m13_challenge import Months
    from tools.m17_stats import study


def panel():
    a = pd.DataFrame(
        dict(
            date=[f"2025-0{i}-03" for i in range(1, 8)],
            s=59400,
            cash=1,
            c_ok=[1, 0, 1, 1, 1, 1, 1],
            pts=[4, 4, 10, 10, 10, 20, 20],
            es_return=-1,
        )
    )
    for pre in ("n", "z"):
        for side, pay in (("long", 12.5), ("short", -5)):
            a[f"{pre}_{side}_gross"] = [pay] * 5 + [0.0, pay]
            a[f"{pre}_{side}_reason"] = ["time"] * 5 + ["cancel", "time"]
        a.loc[6, [f"{pre}_short_gross", f"{pre}_short_reason"]] = [np.nan, "unresolved"]
    for name in learner.DESIGNS:
        c = np.zeros(7)
        d = np.zeros(7)
        if name == "es":
            d = np.array([0, 5, -5, 0, -5, 0, 0])
        if name == "breadth":
            c[3] = 1
            d = np.array([3.72, 5, 5, -3, 0, -5, 5])
        a[name + "_common"] = c
        a[name + "_direction"] = d
        a[name + "_side"] = learner.decision(c, d)
    return a


def synthetic():
    rng = np.random.default_rng(124)
    rows = []
    for year in (2020, 2021, 2025):
        for day in range(4):
            for s in sorted(learner.CASH):
                rows.append(
                    dict(
                        date=f"{year}-01-{day + 3:02d}",
                        s=s,
                        cash=1,
                        pts=10,
                        **{k: rng.uniform(-2, 2) for k in learner.ES},
                    )
                )
    clock = pd.DataFrame(rows)
    breadth = clock[learner.ID].copy()
    breadth["c_ok"] = breadth.s.ne(clock.s.iloc[0]).astype(int)
    for k in learner.ETF:
        breadth[k] = rng.uniform(-2, 2, len(breadth)) * breadth.c_ok
    gross = 1.25 * np.round((breadth[learner.ETF[0]] * 150 + 50 * clock.es_return) / 1.25)
    paths = clock[learner.ID].assign(
        n_long_gross=gross, n_short_gross=-gross, n_long_reason="time", n_short_reason="stop"
    )
    paths.loc[paths.s.eq(clock.s.iloc[2]), learner.OUTCOMES] = ["cancel", 0, "cancel", 0]
    paths.loc[paths.s.eq(clock.s.iloc[3]), ["n_short_reason", "n_short_gross"]] = [
        "unresolved",
        np.nan,
    ]
    return clock, breadth, paths


@unittest.skipUnless(RESEARCH, "research dependencies")
class PairedClock(unittest.TestCase):
    def test_reconciled_order_changes_and_unpriced_pairs(self):
        a = panel()
        validate(a)
        report = study(a, a.date.tolist())
        json.dumps(report, allow_nan=False)
        normal = report["all"]["cash"]["normal"]
        self.assertEqual((normal["mse"]["n"], normal["canceled"], normal["incomplete"]), (5, 1, 1))
        self.assertAlmostEqual(normal["mse"]["zero"], (12.5**2 + 5**2) / 2)
        forecast_l = (a.breadth_common + a.breadth_direction).iloc[:5]
        forecast_s = (a.breadth_common - a.breadth_direction).iloc[:5]
        self.assertAlmostEqual(
            normal["mse"]["breadth"], ((forecast_l - 12.5) ** 2 + (forecast_s + 5) ** 2).mean() / 2
        )
        approvals = normal["approvals"]["breadth"]
        self.assertEqual(
            (approvals["n"], approvals["known"], approvals["requires_common"]), (5, 5, 1)
        )
        self.assertAlmostEqual(approvals["net_sum"], 3 * 12.5 - 5 - 4 * 3.72)
        self.assertEqual(approvals["attribution"]["n"], 3)
        self.assertAlmostEqual(approvals["attribution"]["common"], 3.75)
        self.assertEqual(approvals["widths"]["maximum"]["selected"], 2)
        result = normal["comparison"]["breadth_vs_es"]
        self.assertEqual(result["n"], 6)
        self.assertEqual(result["changed_days"], 4)
        self.assertEqual(result["groups"]["opposite"]["delta_sum"], 17.5)
        self.assertEqual(result["groups"]["added"]["delta_sum"], -8.72)
        self.assertEqual(result["groups"]["removed"]["delta_sum"], 8.72)
        self.assertAlmostEqual(result["delta"], 17.5 / 6)
        self.assertIsNone(normal["approvals"]["momentum"]["net"])
        self.assertAlmostEqual(
            report["recent"]["cash"]["stress"]["approvals"]["breadth"]["net_sum"],
            3 * 12.5 - 5 - 4 * 6.22,
        )

    def test_scope_gate_fallback_and_disposition_validation(self):
        for bad in (dict(c_ok=0), dict(breadth_side=1), dict(n_long_reason="cancel"), dict(cash=0)):
            with self.assertRaises(ValueError):
                validate(panel().assign(**bad))
        a = panel()
        with self.assertRaises(ValueError):
            study(a, a.date.tolist()[:-1])

    def test_scrambled_refits_match_independent_annual_predictions_and_cashflow(self):
        clock, breadth, paths = synthetic()

        def score(table):
            estimates, _ = learner.forecasts(clock, table, paths)
            return clock.merge(table).merge(paths).merge(estimates, how="left", on=learner.ID)

        data = score(breadth)
        report, ledger = reference(data.sample(frac=1, random_state=1), draws=4, seed=100)
        json.dumps(report, allow_nan=False)
        self.assertEqual((report["sessions"], len(ledger)), (12, 10))
        dates = sorted(set(clock.date))
        signs = np.random.default_rng(100).choice([-1, 1], size=(4, 12))
        for i, row in enumerate(signs, 1):
            altered = breadth.copy()
            altered[list(learner.ETF)] = altered[list(learner.ETF)].mul(
                altered.date.map(dict(zip(dates, row, strict=True))), axis=0
            )
            live = score(altered)
            for period, start in (("all", "2021"), ("recent", "2025")):
                use = live.loc[live.date.ge(start)]
                sample = ledger.loc[ledger.period.eq(period) & ledger.draw.eq(i)].iloc[0]
                d = diagnostics(use, Months(dates, use.date), "n", 3.72, cash=True)
                self.assertAlmostEqual(
                    sample.direction_mse_delta, d["mse"]["breadth_vs_es_direction"]
                )
                self.assertAlmostEqual(sample.net_delta, d["comparison"]["breadth_vs_es"]["delta"])
                self.assertEqual(sample.approved, d["approvals"]["breadth"]["n"])
        wrong = data.assign(breadth_direction=data.breadth_direction + 1)
        with self.assertRaises(ArithmeticError):
            reference(wrong, draws=1)
        with self.assertRaises(ValueError):
            reference(data.loc[data.date.ge("2021")], draws=1)
