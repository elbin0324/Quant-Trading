"""One-second sensitivity, exact pairs, delays and independent decision clocks."""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m13_execution import paths
    from tools import m13_seconds as seconds

DAY, OTHER = "2026-03-23", "2026-03-24"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Seconds(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(1500, 9001)
        self.p = 5000 + 0.25 * ((self.t - 1500) // 120)
        self.marks = pd.DataFrame(dict(date=DAY, s=self.t, es=self.p, mes=self.p)).set_index(
            ["date", "s"]
        )

    def panel(self, offset=0, end=9000, taken=True):
        events = pd.DataFrame(
            dict(
                date=DAY,
                s=1500,
                visit_s=[1500, 1514],
                trigger=np.array([1500, 1520]) + offset,
                stage=[1, 2],
                kind=["break", "hold"],
                mark=5000,
                level=5000,
                current_atr=1,
                d=1,
                best_side=[-1, 1],
                rule=1,
                score=[-1.0, 0.3],
                edge_r=0.5 if taken else 0.1,
                cutoff=0.4,
                v13_side=[-1, 1] if taken else 0,
            )
        )
        raw = np.column_stack([self.t, self.p])[self.t <= end]
        return pd.concat([events, paths(DAY, raw, events)], axis=1)

    def run_study(self, one, main, times):
        mask = np.isin(np.arange(82800), times)
        common = {DAY: mask, OTHER: mask.copy()}
        with patch.object(seconds, "_source", return_value=(self.marks, common, {})):
            result = seconds.study(one, main, [DAY, OTHER])
        json.dumps(result, allow_nan=False)
        return result

    def test_window_replays_only_the_decisions_in_common_and_retains_later_fills(self):
        self.marks.loc[(DAY, 1526), "mes"] += 0.25
        self.marks.loc[(DAY, 1532), "mes"] = np.nan
        result = self.run_study(self.panel(), self.panel(1), [1520, 1521, 82000])
        self.assertEqual(result["coverage"]["eligible_common_seconds"], 4)
        self.assertEqual(result["one_second"]["decisions"], 2)
        sample = result["common_one_second"]
        self.assertEqual(sample["decisions"], 1)
        self.assertEqual(sample["contact_to_decision_seconds"]["median"], 20)
        self.assertEqual(sample["visit_to_decision_seconds"]["median"], 6)
        order = sample["accounts"]["normal"]
        self.assertEqual(order["hist"], [1, 1, 0, 0, 0])
        self.assertEqual(order["mes_minus_one"], -1.25)
        self.assertEqual(order["closed_net"], 71.28)
        stress = sample["accounts"]["both"]
        self.assertEqual((stress["es_pairs"], stress["mes_exit_only"]), (1, 1))
        self.assertEqual(stress["unmatched_source_net"], 68.78)
        self.assertIsNone(stress["matched_mes_net"])
        match = result["overlap"]["accounts"]["normal"]
        self.assertEqual(match["same_side_closed"], 1)
        self.assertEqual(match["main_minus_one_entry_seconds"]["median"], 1)

    def test_matching_requires_date_direction_and_stage_without_reusing_a_trigger(self):
        def frame(stamps, directions, stages):
            return pd.DataFrame(
                dict(date=DAY, s=stamps, trigger=stamps, d=directions, stage=stages)
            )

        one = frame([10, 12, 20, 30, 40, 60], [1, 1, -1, 1, 1, 1], [1, 1, 1, 2, 1, 1])
        main = frame([9, 20, 30, 43, 56], [1] * 5, [1] * 5)
        a, b = seconds._pairs(one, main)
        self.assertEqual(a.trigger.tolist(), [10, 40])
        self.assertEqual(b.trigger.tolist(), [9, 43])

    def test_substitution_separates_es_sampling_and_mes_contract(self):
        self.marks.loc[(DAY, 1527), ["es", "mes"]] = [4999.5, 4999.75]
        result = self.run_study(self.panel(), self.panel(1), [1520, 1521])
        account = result["common_main"]["accounts"]["normal"]
        self.assertEqual(account["one_minus_source"], 2.50)
        self.assertEqual(account["mes_minus_one"], -1.25)
        self.marks = self.marks.drop(index=(DAY, 1526))
        with self.assertRaisesRegex(ValueError, "execution mismatch"):
            self.run_study(self.panel(), self.panel(1), [1520, 1521])

    def test_unresolved_and_cancelled_are_never_paired(self):
        one = self.panel(end=1530)
        main = self.panel(taken=False)
        result = self.run_study(one, main, [1520])
        sample = result["common_one_second"]["accounts"]
        self.assertEqual(sample["normal"]["unresolved"], 1)
        self.assertEqual(sample["both"]["cancelled"], 1)
        self.assertEqual(sample["normal"]["closed"], 0)
        self.assertIsNone(sample["normal"]["matched_mes_net"])
        self.assertEqual(result["common_main"]["accounts"]["normal"]["attempts"], 0)
        self.assertEqual(result["overlap"]["only_one_second_pass"], 1)
        idle = self.run_study(one, main, [])
        self.assertEqual(idle["overlap"]["pairs"], 0)
        self.assertIsNone(idle["common_main"]["passed_per_common_hour"])

    def test_both_tapes_must_keep_the_prescribed_daily_gate(self):
        with self.assertRaisesRegex(ValueError, "same historical cutoff"):
            self.run_study(self.panel().assign(cutoff=0.3), self.panel(), [1520])
        with self.assertRaisesRegex(ValueError, "disagrees with historical cutoff"):
            self.run_study(self.panel().assign(v13_side=0), self.panel(), [1520])
