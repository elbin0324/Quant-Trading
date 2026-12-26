"""Causality, displacement, provenance and denominator tests for the V15 watches."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m13_execution, m13_signal
    from quant.m15_levels import ARMS, evaluate, events
    from tests.test_m12_swing import DAY, tape
    from tools.m15_levels import compare, payoffs, validate


def quality(day, raw, idx, *, seconds=False):
    return pd.DataFrame({"ok": np.ones(len(idx), bool), "quality": "aligned"})


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Watches(unittest.TestCase):
    def test_unvisited_original_and_contact_independence(self):
        idle, empty, audit = events(DAY, tape([0, 4, 1]))
        self.assertEqual(len(idle), 1)
        self.assertTrue(empty.empty)
        self.assertEqual(sum(x["contacts"] for x in audit.values()), 0)
        pivots, e, audit = events(DAY, tape([0, 4, 1, 1.5, 3.25]))
        pd.testing.assert_frame_equal(idle, pivots, check_exact=True)
        self.assertEqual(e.arm.tolist(), ["near"])
        self.assertEqual(e.s.tolist(), [1269])
        self.assertEqual(e.trigger.tolist(), [1272])
        self.assertAlmostEqual(e.null_prob.iat[0], 0.5 - 0.25 / 3)
        self.assertEqual([audit[k]["contacts"] for k in ARMS], [1, 0, 0])

    def test_three_levels_reflection_and_retest(self):
        for d in (-1, 1):
            raw = tape([0, 4, 1, 1.5, 4, 5.5, 6, 7.75, 6.5, 8], d)
            pivots, e, _ = events(DAY, raw)
            self.assertEqual(len(pivots), 2)
            self.assertEqual(e.arm.tolist(), ["near", "real", "far", "far"])
            self.assertEqual(e.kind.tolist(), ["break", "break", "break", "hold"])
            self.assertEqual(e.visit_s.tolist(), [1269, 1272, 1278, 1284])
            self.assertEqual(e.rule.tolist(), [d] * 4)
            self.assertEqual(((e.level - e["pivot"]) * d).tolist(), [-2.25, 0, 2.25, 2.25])
            self.assertEqual(e.confirmed_s.tolist(), [1266] * 4)
            self.assertAlmostEqual(e.null_prob.iat[-1], 0.5 + 0.25 / 3)

    def test_rounding_and_tick_attainability(self):
        raw = tape([0, 5, 1, 4.5, 3.5, 3.25], width=0.75)
        raw[:60:2, 1] = 5000.5
        _, e, _ = events(DAY, raw)
        near, real = (e[e.arm.eq(arm)].iloc[0] for arm in ("near", "real"))
        self.assertEqual((near.excursion, near.band, near.level), (3.25, 0.5, 5002.75))
        self.assertAlmostEqual(real.null_prob, 0.5 - 0.5 / 3.5)
        self.assertEqual(real.trigger, 1275)

    def test_jumps_gap_replacement_and_retained_retest(self):
        raw = tape([0, 4, 1, 7.75, 4.25, 2.5])
        _, e, _ = events(DAY, raw)
        self.assertEqual(e.stage.tolist(), [1, 1, 1, 2, 2])
        self.assertEqual(e.null_prob.tolist()[:4], [1, 1, 1, 0])
        self.assertEqual(e.trigger.tolist(), [1269, 1269, 1269, 1272, 1275])
        raw[-3:, 0] += 8
        self.assertTrue(events(DAY, raw)[1].empty)
        _, e, _ = events(DAY, tape([0, 4, 1, 5, 1.75, 6.25, 3.25, 12]))
        self.assertEqual(e.loc[e.arm.eq("far"), "pivot_s"].tolist(), [1275])
        old = e.loc[e.pivot_s.eq(1263)]
        self.assertEqual(old.kind.tolist(), ["break", "sweep", "hold"])

    def test_real_panel_matches_and_controls_replay_exactly_through_each_trigger(self):
        raw = tape(np.cumsum(np.random.default_rng(17).integers(-4, 5, 7200)) / 4)
        with patch("quant.m13_signal.m5_quality.assess", quality):
            pivots, rows, audit = evaluate(DAY, raw)
            original = m13_signal.screen(DAY, raw, m13_signal.events(DAY, raw))
        ref = pd.concat([original, m13_execution.paths(DAY, raw, original)], axis=1)
        self.assertGreater(compare(rows, ref), 8)
        with self.assertRaises(AssertionError):
            compare(rows, ref.assign(n_short_net=100))
        _, all_rows, _ = events(DAY, raw)
        for cutoff in all_rows.trigger.unique():
            p, e, _ = events(DAY, raw[raw[:, 0] <= cutoff])
            pd.testing.assert_frame_equal(
                p, pivots.loc[pivots.confirmed_s <= cutoff], check_exact=True
            )
            pd.testing.assert_frame_equal(
                e, all_rows.loc[all_rows.trigger <= cutoff], check_exact=True
            )
        info = pd.DataFrame(
            [dict(date=DAY, arm=arm, status="tape", **counts) for arm, counts in audit.items()]
        ).fillna(0)
        for key in ("primary_pending", "primary_late", "retest_pending", "retest_late"):
            if key not in info:
                info[key] = 0
        validate(pivots, rows, info, [DAY])
        with self.assertRaises(ValueError):
            validate(pivots, rows.assign(null_prob=0.0), info, [DAY])
        with self.assertRaises(ValueError):
            validate(pivots, rows.assign(n_long_net=0.0), info, [DAY])

    def test_later_quality_failure_removes_only_the_affected_retest(self):
        raw = tape([0, 4, 1, 7.75, 4.25, 2.5])

        def fail_late(day, data, idx, *, seconds=False):
            return quality(day, data, idx).assign(ok=data[idx, 0] != 1275)

        with patch("quant.m13_signal.m5_quality.assess", fail_late):
            _, e, audit = evaluate(DAY, raw)
        self.assertEqual(e.kind.tolist(), ["break", "break", "break", "fail"])
        self.assertEqual(audit["real"]["retest_excluded"], 1)
        self.assertEqual(audit["far"]["retest_excluded"], 0)

    def test_original_pivot_weight_omits_unknown_and_includes_inactivity(self):
        days = ["2024-01-03", "2024-02-05"]
        pivots = pd.DataFrame(dict(date=[days[0]] * 2 + [days[1]] * 2, d=1, pivot_s=[1, 2, 3, 4]))
        # 1 has two reactions, 2 is idle, 3 misses one side in a control,
        # 4 has one real cancellation and a known flank only.
        fields = ["pivot_s", "arm", "stage", "kind", "rule", "n_long_net", "n_short_net"]
        frame = pd.DataFrame(
            [
                (1, "real", 1, "break", 1, 6.0, -10.0),
                (1, "real", 2, "fail", -1, -8.0, 2.0),
                (1, "near", 1, "reject", -1, -5.0, 3.0),
                (3, "real", 1, "break", 1, 100.0, -100.0),
                (3, "far", 1, "break", 1, np.nan, -20.0),
                (4, "real", 1, "break", 1, 0.0, 0.0),
                (4, "far", 1, "break", 1, 2.0, -2.0),
            ],
            columns=fields,
        )
        frame["date"] = np.where(frame.pivot_s <= 2, *days)
        frame["d"] = 1
        frame["n_long_reason"] = np.where(frame.n_long_net.isna(), "unresolved", "time")
        frame["n_short_reason"] = "time"
        frame.loc[frame.n_long_net.eq(0), ["n_long_reason", "n_short_reason"]] = "cancel"
        out = payoffs(days, pivots, frame, "n_")
        p, c = out["pivots"], out["conditional"]["all"]
        self.assertEqual((p["n"], p["omitted"]), (3, 1))
        self.assertAlmostEqual(p["real"]["advantage"], 13 / 3)
        self.assertAlmostEqual(p["contrast"]["advantage"], (13 - (4 + 2) / 2) / 3)
        self.assertEqual(p["contrast"]["advantage_ci"], [-1.0, 5.5])
        self.assertEqual(c["real"]["n"], 4)
        self.assertEqual(c["real"]["advantage"], 113 / 4)
        self.assertEqual(out["execution"]["real"]["canceled"], 1)
        self.assertEqual(out["execution"]["far"]["unresolved"], 1)
        self.assertIsNone(c["contrast"]["advantage_ci"])
