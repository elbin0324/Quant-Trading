"""Controlled same-entry timing, adverse exits and the distinct paths of both sides."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m16_paths import COLUMNS, paths
    from tools.m16_paths import _arms, validate

DAY = "2024-04-01"
S = 3600


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class FixedPaths(unittest.TestCase):
    def sample(self, offsets, *, d=1, h=4.0, s=S):
        times = s + 3 * np.arange(len(offsets))
        raw = np.column_stack((times, 5000 + d * np.asarray(offsets)))
        visits = pd.DataFrame([dict(date=DAY, s=s, d=d, level=5000, visit=raw[0, 1], excursion=h)])
        return raw, visits

    def row(self, offsets, **kwargs):
        return paths(DAY, *self.sample(offsets, **kwargs)).iloc[0]

    def test_bridge_exits_together_wide_exits_separately_and_mirror(self):
        for d in (-1, 1):
            a = self.row([-1, 0, 1, 2, 2.5, 3, 4, 5, 6, 5, 4], d=d)
            self.assertEqual((a.bridge_n_follow_reason, a.bridge_n_fade_reason), ("target", "stop"))
            self.assertEqual((a.bridge_n_follow_exit_s, a.bridge_n_fade_exit_s), (S + 15, S + 15))
            self.assertEqual((a.bridge_n_follow_gross, a.bridge_n_fade_gross), (10, -10))
            self.assertEqual((a.wide_n_follow_exit_s, a.wide_n_fade_exit_s), (S + 24, S + 15))
            self.assertEqual((a.wide_n_follow_gross, a.wide_n_fade_gross), (25, -10))
            self.assertEqual(a.wide_z_follow_exit_s, S + 30)

    def test_both_stops_can_lose_even_when_the_first_breaks(self):
        row = self.row([0, 0, 0, 2, 2, 2, -2, -2, -2, -2, -2])
        self.assertEqual((row.wide_n_follow_reason, row.wide_n_fade_reason), ("stop", "stop"))
        self.assertEqual((row.wide_n_follow_gross, row.wide_n_fade_gross), (-10, -10))

    def test_fractional_rounding_and_preentry_hit_keeps_order(self):
        row = self.row([0, -1.5, -1.75, -1.25, -2, -3, -4, -5, -6, -7], h=3.25)
        self.assertEqual((row.n_entry_s, row.wide_n_follow_trigger), (S + 6, S + 6))
        self.assertEqual(row.wide_n_follow_exit_s, S + 12)
        self.assertEqual(row.wide_z_follow_trigger, S + 6)
        self.assertLess(row.wide_z_follow_trigger, row.z_entry_s)
        self.assertEqual(row.wide_z_follow_exit_s, S + 18)
        self.assertEqual(row.wide_n_fade_trigger, S + 18)

    def test_unfinished_longer_path_cannot_erase_a_priced_short(self):
        row = self.row([0, 0, 0, 2, 2, 2])
        self.assertEqual((row.wide_n_follow_reason, row.wide_n_fade_reason), ("unresolved", "stop"))
        self.assertTrue(pd.isna(row.wide_n_follow_gross))
        self.assertEqual(row.wide_n_fade_gross, -10)
        self.assertEqual(row.bridge_n_follow_gross, 10)

    def test_gap_before_entry_or_after_trigger(self):
        raw, visits = self.sample([0, 0, 0, 4, 4, 4])
        raw[-1, 0] += 20
        a = paths(DAY, raw, visits).iloc[0]
        self.assertEqual((a.wide_n_follow_reason, a.wide_n_follow_trigger), ("gap", S + 9))
        self.assertEqual(a.wide_n_follow_exit_s, S + 35)
        raw[1:, 0] += 20
        b = paths(DAY, raw, visits).iloc[0]
        self.assertEqual((b.wide_n_follow_reason, b.wide_n_follow_gross), ("cancel", 0))
        self.assertTrue(pd.isna(b.n_entry))

    def test_deadline_tie_preserves_scheduled_exit(self):
        row = self.row([0, 0.25] * 299 + [4, 3.5, 3])
        self.assertEqual(row.wide_n_follow_trigger, S + 1794)
        self.assertEqual((row.wide_n_follow_reason, row.wide_n_follow_exit_s), ("time", S + 1800))
        self.assertEqual((row.wide_z_follow_reason, row.wide_z_follow_exit_s), ("time", S + 1800))

    def test_reconciliation_and_stop_overrun(self):
        raw, x = self.sample([0, 0, 0.5, -2.25, -2.5, -3, -3.5, -4, -4.5, -5, -5.5])
        out = paths(DAY, raw, x)
        x["trigger"] = S + 9
        x["mark"] = 4997.75
        for pre in ("n", "z"):
            x[f"{pre}_entry"] = out[f"{pre}_entry"]
            x[f"{pre}_entry_s"] = out[f"{pre}_entry_s"]
            x[f"{pre}_split_reason"] = "time"
            for old, k in (
                ("split_s", "exit_s"),
                ("split", "exit"),
                ("split_low", "low"),
                ("split_high", "high"),
            ):
                x[f"{pre}_{old}"] = out[f"bridge_{pre}_follow_{k}"]
        validate(x, out[COLUMNS])
        panel = pd.concat([x, out[COLUMNS[3:]]], axis=1)
        a = _arms(panel, "n", "follow")["wide"].iloc[0]
        self.assertEqual((a.entry_move, a.through, a.exit_move, a.over), (2.5, 1.25, 3.75, 7.5))
        with self.assertRaises(ValueError):
            validate(x, out.assign(bridge_n_follow_gross=0))

    def test_invalid_input_and_untrusted_future_columns(self):
        raw, rows = self.sample([0, 0, 0, 2, 3, 3])
        pd.testing.assert_frame_equal(
            paths(DAY, raw, rows), paths(DAY, raw, rows.assign(mark=5100, trigger=10))
        )
        for x in (
            rows.assign(visit=5001),
            rows.assign(level=5002),
            rows.assign(d=0),
            pd.concat([rows, rows]),
        ):
            with self.assertRaises(ValueError):
                paths(DAY, raw, x)
        with self.assertRaises(ValueError):
            paths(DAY, *self.sample([0, 0, 0], s=82800 - 1844))
