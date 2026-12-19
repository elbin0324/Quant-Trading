"""Paired trade closes on observed seconds and parent-time eligibility."""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m12_execution import paths
    from tools import m12_seconds as seconds

DAY = "2026-03-23"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Seconds(unittest.TestCase):
    def test_common_support_never_looks_forward(self):
        raw = np.array([[10, 5000], [24, 5001], [28, 5002]])
        quality = pd.DataFrame({"ok": [True, False, True]})
        with patch.object(seconds, "assess", return_value=quality):
            active = seconds._available(DAY, raw, True)
        self.assertEqual(np.flatnonzero(active).tolist(), [*range(10, 21), *range(28, 39)])
        panel = pd.DataFrame(dict(date=DAY, s=[20, 20, 21, 21], trigger=[20, 40, 21, 41]))
        common = seconds._window(panel, {DAY: active})
        self.assertEqual(common.trigger.tolist(), [20, 40])

    def test_overlap_consumes_each_available_parent_once(self):
        def panel(s, d, levels, sides):
            return pd.DataFrame(dict(date=DAY, stage=0, s=s, d=d, level=levels, best_side=sides))

        one = panel([10, 12, 19, 49], [1, 1, -1, 1], [100, 100, 110, 90], [1, 1, -1, 1])
        main = panel([9, 19, 42, 49], [1, 1, -1, 1], [100.25, 110, 100, 91], [1, 1, -1, -1])
        self.assertEqual(
            seconds._overlap(one, main), dict(pairs=2, exact=1, within_tick=1, same_best_side=1)
        )

    def test_missing_leg_stays_unmatched_and_loss_remains_in_account(self):
        orders = pd.DataFrame(
            dict(
                date=DAY,
                reason=["time", "gap", "cancel", "unresolved"],
                side=[1, -1, 1, 1],
                cost=[3.72, 3.72, 0, 0],
                entry_s=[1, 21, None, 80],
                exit_s=[20, 50, 70, 100],
                entry=[100, 101, None, 103],
                exit=[101, 103, None, None],
                net=[1.28, -13.72, 0, None],
            )
        )
        marks = pd.DataFrame(
            dict(
                date=DAY,
                s=[1, 20, 21, 49, 50],
                es=[100, 101, 101, 102, 103],
                mes=[100.25, 100.75, 101, 102, np.nan],
            )
        ).set_index(["date", "s"])
        v = seconds._valuation(orders, marks, True)
        self.assertEqual((v["attempts"], v["closed"], v["both"], v["entry_only"]), (4, 2, 1, 1))
        self.assertEqual((v["net"], v["matched_net"], v["unmatched_net"]), (-12.44, 1.28, -13.72))
        self.assertEqual((v["matched_mes"], v["mes_difference"], v["worse"]), (-1.22, -2.50, 1))
        wrong = marks.drop(index=(DAY, 1))
        with self.assertRaises(ValueError):
            seconds._valuation(orders, wrong, True)
        result = seconds._valuation(orders, wrong, False)
        self.assertEqual(result["both"], 0)
        self.assertIsNone(result["matched_mes"])

    def test_routes_each_policy_before_mes_valuation_and_handles_idle_models(self):
        t = np.arange(1500, 2101)
        es = 5000 + 0.25 * ((t - t[0]) // 120)
        rows = pd.DataFrame(
            dict(
                date=DAY,
                s=1500,
                d=1,
                stage=[0, 1],
                trigger=[1500, 1520],
                mark=5000,
                level=5000,
                atr=1,
                v12_side=[0, -1],
                best_side=1,
                trade_side=0,
            )
        )
        panel = pd.concat([rows, paths(DAY, np.column_stack([t, es]), rows)], axis=1)
        mes = es.copy()
        mes[t == 1526] = np.nan
        marks = pd.DataFrame(dict(date=DAY, s=t, es=es, mes=mes)).set_index(["date", "s"])
        with patch.object(
            seconds, "_source", return_value=(marks, {DAY: t[0] == np.arange(2300)}, {})
        ):
            results = seconds.study(panel, panel.copy(), [DAY])
        json.dumps(results, allow_nan=False)
        for group in ("one_second", "common_one_second", "common_main"):
            plans = results[group]["accounts"]
            self.assertEqual(plans["v12"]["exit_only"], 1)
            self.assertEqual(plans["always"]["both"], 1)
            self.assertEqual(plans["v11"]["closed"], 0)
            self.assertIsNone(plans["v11"]["matched_mes"])
