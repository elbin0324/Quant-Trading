"""Visit-time information, frozen order timing and paired P&L on synthetic ES marks."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m15_timing import VISIT, visits
    from tests.test_m12_swing import DAY, tape
    from tests.test_m13_signal import RETEST, TOUCH
    from tools.m15_timing import _check, _supplement, study


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class VisitTiming(unittest.TestCase):
    def setUp(self):
        data = TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.data = Path(data.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def events(self, raw):
        return visits(DAY, raw, data=self.data)

    def test_prefix_invariance_at_every_visit_including_retests(self):
        rng = np.random.default_rng(1515)
        raw = tape(np.cumsum(rng.integers(-4, 5, 2600)) / 4)
        full = self.events(raw)
        self.assertEqual(set(full.stage), {1, 2})
        for cutoff in full.visit_s.unique():
            prefix = self.events(raw[raw[:, 0] <= cutoff])
            pd.testing.assert_frame_equal(
                prefix[list(VISIT)],
                full.loc[full.visit_s <= cutoff, list(VISIT)],
                check_exact=True,
            )

    def test_earlier_failure_blocks_retest_but_later_failure_cannot_drop_visit(self):
        raw = tape(RETEST + [5.5] + [5, 5.25] * 110)
        for bad, status in (
            (1269, []),
            (1275, ["quality"]),
            (1281, ["confirmed"]),
            (1284, ["confirmed", "quality"]),
        ):

            def assess(day, raw, indices, *, data, seconds):
                ok = raw[indices, 0] != bad
                return pd.DataFrame(dict(ok=ok, quality=np.where(ok, "aligned", "divergent")))

            with patch("quant.m5_quality.assess", assess):
                events = self.events(raw)
            self.assertEqual(events.status.tolist(), status)
            self.assertEqual(events.n_wait.tolist(), [int(s == "confirmed") for s in status])
            if "quality" in status:
                self.assertLess(events.n_split_s.iat[-1], events.n_exit_s.iat[-1])

    def test_late_pending_and_after_deadline_are_distinct(self):
        for path, status in (
            (TOUCH + [4, 4.25] * 110, "pending"),
            (TOUCH + [4, 4.25] * 110 + [2.5], "confirmed"),
            (TOUCH + [4, 4.25] * 99 + [2.5, 2.25, 2], "confirmed"),
        ):
            row = self.events(tape(path)).iloc[0]
            self.assertEqual((row.status, row.n_wait, row.z_wait), (status, 0, 0))
            self.assertEqual((row.n_exit_s, row.n_split_s, row.z_split_s), (1869, 1869, 1869))
        raw = tape(TOUCH + [4, 4.25, 2.5] + [2.25, 2] * 110, start=82800 - 3054)
        row = self.events(raw).iloc[0]
        self.assertEqual(row.visit_s, 82800 - 1845)
        self.assertEqual((row.status, row.n_wait, row.n_split_s), ("late", 0, row.trigger + 6))
        raw[:, 0] += 1
        self.assertTrue(self.events(raw).empty)

    def test_expiry_fill_requires_time_remaining_on_actual_sample(self):
        # Trigger 591 seconds after contact, split nominally ready three seconds
        # before expiry. No observation arrives between readiness and expiry.
        raw = tape(TOUCH + [4, 4.25] * 98 + [2.5, 2.25, 2, 2.25, 2])
        row = self.events(raw).iloc[0]
        self.assertEqual((row.trigger, row.n_split_s, row.n_wait, row.z_wait), (1860, 1866, 1, 0))
        raw = raw[raw[:, 0] != 1866]
        row = self.events(raw).iloc[0]
        self.assertEqual((row.n_split_s, row.n_wait), (1869, 0))

    def test_crossing_before_fill_is_not_a_free_cancel(self):
        for path, split in (
            (TOUCH + [5.5], 1278),
            ([0, 4, 1, 5.5], 1275),
        ):
            frame = self.events(tape(path + [6, 6.25] * 110))
            row = frame.iloc[0]
            self.assertLess(row.trigger, row.n_entry_s)
            self.assertEqual((row.n_entry_s, row.n_split_s), (1275, split))
            result = study(frame, [DAY])["normal"]["all"]["first"]
            self.assertEqual((result["cancel"], result["by_entry"]), (0, 1))
            self.assertAlmostEqual(
                result["paired"]["early_follow_net"], 5 * (row.n_split - row.n_entry) - 3.72
            )

    def test_retest_uses_fresh_visit_and_inverted_arrival(self):
        path = RETEST + [4.75, 5, 5.5, 5.25, 6] + [5.75, 6.25] * 110
        for d in (-1, 1):
            frame = self.events(tape(path, d=d))
            row = frame.iloc[1]
            self.assertEqual(
                (row.s, row.visit_s, row.n_entry_s, row.n_exit_s), (1269, 1281, 1287, 1881)
            )
            self.assertEqual(
                (row.n_split_low, row.n_split_high), tuple(sorted([5000 + d * 5, 5000 + d * 6]))
            )
            result = study(frame, [DAY])["normal"]["all"]["retest"]
            self.assertEqual(result["paired"]["follow_gross"], -3.75)
            self.assertEqual(result["paired"]["wait_rule_gross"], -1.25)
            self.assertEqual(result["hindsight"]["visit_to_trigger"], 6.25)

    def test_gaps_unknown_and_early_settlement(self):
        gap = tape(TOUCH + [4, 4.25, 4, 2.5])
        gap[-1, 0] += 8
        row = self.events(gap).iloc[0]
        self.assertEqual((row.status, row.n_reason, row.z_reason), ("pending", "gap", "cancel"))
        self.assertEqual(row.n_split, row.n_exit)
        self.assertTrue(np.isnan(row.z_entry))
        # A clean early exit survives loss of the tape before the common deadline.
        frame = self.events(tape(TOUCH + [4, 4.25, 2.5, 2, 2.25]))
        row = frame.iloc[0]
        self.assertEqual((row.n_split_reason, row.n_reason), ("time", "unresolved"))
        self.assertEqual((row.n_split, row.n_exit_s), (5002.25, 82800))
        result = study(frame, [DAY])["normal"]["all"]["both"]
        self.assertEqual((result["unresolved"], result["paired"]["n"]), (1, 0))
        self.assertIsNone(result["paired"]["wait_rule_net"])

    def test_paired_denominator_includes_timeout_cancel_and_fixed_sign_change(self):
        rejected = self.events(tape(TOUCH + [3.5, 4, 2.5, 2.25, 2] + [2.25, 2] * 110))
        pending = self.events(tape(TOUCH + [4, 4.25] * 110)).assign(date="2025-01-02")
        canceled = self.events(tape(TOUCH)).assign(date="2025-03-03")
        frame = pd.concat([rejected, pending, canceled], ignore_index=True)
        out = study(frame, [*frame.date, "2025-02-03"])["normal"]
        full = out["all"]["both"]
        self.assertEqual((full["pending"], full["cancel"], full["wait"]), (2, 1, 1))
        self.assertEqual(full["hindsight"]["n"], 1)
        self.assertEqual(full["hindsight"]["visit_to_trigger"], 6.25)
        self.assertEqual(full["hindsight"]["trigger_to_fill"], 2.5)
        p = full["paired"]
        self.assertEqual((p["n"], p["months"]), (3, 3))
        self.assertAlmostEqual(p["follow_net"], (-8.75 - 2 * 3.72) / 3)
        self.assertAlmostEqual(p["wait_rule_net"], (-1.25 - 3.72) / 3)
        self.assertAlmostEqual(p["wait_rule_vs_follow"], p["wait_rule_net"] - p["follow_net"])
        self.assertAlmostEqual(p["wait_rule_vs_wait_follow"], -2.5 / 3)
        self.assertAlmostEqual(p["wait_fee_saving"], 3.72 / 3)
        self.assertEqual(out["recent"]["both"]["paired"]["wait_rule_net"], 0)
        self.assertEqual(out["recent"]["both"]["paired"]["wait_rule_net_ci"], [0, 0])

    def test_reference_starts_at_confirmation_and_handles_both_signs(self):
        data = dict(date=[DAY, DAY], rule=[1, -1], visit=[100, 100], mark=[102, 98])
        for prefix in ("n", "z"):
            data[prefix + "_fixed_reason"] = ["time", "gap"]
            data[prefix + "_entry"] = [103, 97]
            data[prefix + "_fixed_exit"] = [102, 98]
            data[prefix + "_fixed_gross"] = [-5, 5]
        out = _supplement(pd.DataFrame(data), [DAY])["all"]
        self.assertEqual(out["normal"]["priced"]["visit_to_trigger"], 10)
        self.assertEqual(out["normal"]["priced"]["trigger_to_fill"], 5)
        self.assertEqual(out["normal"]["priced"]["fill_to_exit"], -5)
        self.assertAlmostEqual(out["stress"]["priced"]["actual_net"], -11.22)

    def test_invalid_clocks_and_ambiguous_records(self):
        frame = self.events(tape(TOUCH + [4, 4.25] * 110))
        for invalid in (
            pd.concat([frame, frame], ignore_index=True),
            frame.assign(n_wait=1),
            frame.assign(z_entry_s=1275),
            frame.assign(n_split_s=1276),
            frame.assign(status="confirmed"),
            frame.assign(n_exit=5010),
        ):
            with self.assertRaises(ValueError):
                _check(invalid)
        self.assertTrue(self.events(np.empty((0, 5))).empty)
        raw = tape(TOUCH)
        raw[-1, 0] = 82800
        with self.assertRaises(ValueError):
            self.events(raw)
