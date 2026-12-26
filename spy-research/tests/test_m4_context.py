import json
import math
import unittest

import numpy as np

from quant.m4_context import features


def tape(step=5, end=900):
    t = np.arange(0, end + 1, step)
    a = np.empty((len(t), 6))
    a[:] = (0, 5000, 18000, 2000, 20, 10)
    a[:, 0] = t
    return a


def read(a, side=1, wall=None, previous=None, start=0, i=None):
    return features(a, len(a) - 1 if i is None else i, side, 5000, 2, wall, previous, start)


class ClockTests(unittest.TestCase):
    def test_only_the_post_reset_prefix_counts_and_input_is_unchanged(self):
        a = tape(step=3, end=1440)
        rng = np.random.default_rng(42)
        a[:, 1:5] += np.cumsum(rng.integers(-2, 3, (len(a), 4)), 0) * [0.25, 0.5, 0.1, 0.01]
        a.setflags(write=False)
        for start in (0, 100, 380, 420):
            expected = read(a[start:421].copy())
            self.assertEqual(read(a, start=start, i=420), expected)
            changed = a.copy()
            changed[:start] = changed[421:] = np.nan
            self.assertEqual(read(changed, start=start, i=420), expected)
            self.assertTrue(all(k.startswith("ctx_") and k.isascii() for k in expected))
            self.assertTrue(all(type(v) is float for v in expected.values()))
            json.dumps(expected, allow_nan=False)

    def test_no_interpolation_at_irregular_lookbacks(self):
        a = tape(step=4)
        a[:, 1] += a[:, 0] / 16
        a[:, 2] += a[:, 0]
        x = read(a)
        # At 900s the last mark at or before 885s is at 884s.
        self.assertEqual(x["ctx_es_move_15"], 0.5)
        self.assertAlmostEqual(x["ctx_nq_move_15"], 1e4 * 16 / 18884)
        self.assertAlmostEqual(x["ctx_es_compression_15"], 4 / 15)
        self.assertEqual(x["ctx_vol_pace_15"], 1)

    def test_missing_constant_and_single_row_inputs(self):
        a = tape()
        flat = read(a)
        for group in ("nq", "rty", "vix", "opt"):
            self.assertFalse(any(v for k, v in flat.items() if k.startswith(f"ctx_{group}_")))
        self.assertEqual(flat["ctx_es_rv_ratio"], 1)
        self.assertEqual(flat["ctx_vol_unchanged_60"], 1)
        for value in (0, -1, np.nan, np.inf, -np.inf):
            a[:, 2:] = value
            with np.errstate(all="raise"):
                for sample in (a, a[-1:]):
                    x = read(sample)
                    self.assertEqual(x.keys(), flat.keys())
                    self.assertTrue(all(math.isfinite(v) for v in x.values()))
                    self.assertFalse(any(v for k, v in x.items() if not k.startswith("ctx_es_")))

    def test_reject_invalid_arguments(self):
        a = tape()
        for i, start, side in ((180, -1, 1), (180, 181, 1), (181, 0, 1), (180, 0, 0)):
            with self.assertRaises(ValueError):
                read(a, i=i, start=start, side=side)
        for atr in (0, -1, np.inf, np.nan):
            with self.assertRaises(ValueError):
                features(a, 180, 1, 5000, atr, None, None, 0)


class PathTests(unittest.TestCase):
    def test_directional_efficient_move_and_nested_ranges(self):
        for side in (1, -1):
            a = tape()
            a[:, 1] += side * a[:, 0] / 20
            x = read(a, side)
            for seconds in (15, 60, 300, 900):
                self.assertEqual(x[f"ctx_es_move_{seconds}"], seconds / 40)
            for short, long in ((15, 60), (60, 300), (300, 900)):
                self.assertEqual(x[f"ctx_es_eff_{short}"], 1)
                self.assertEqual(x[f"ctx_es_compression_{short}"], short / long)
            self.assertEqual(x["ctx_es_position_300"], 1)
            self.assertEqual(x["ctx_es_break_300"], 0.375)
            self.assertEqual(x["ctx_es_structure_300"], 7.5)
            self.assertEqual(x["ctx_es_rv_60"], math.sqrt(12) / 8)
            self.assertEqual(x["ctx_es_rv_300"], math.sqrt(60) / 8)
            self.assertEqual(x["ctx_es_rv_ratio"], 1)
            self.assertEqual(x["ctx_es_turn_60"], 0)
            self.assertEqual(x["ctx_es_move_rate"], 1)
            self.assertEqual(x["ctx_vol_signed_60"], 1)
            self.assertEqual(read(a, -side)["ctx_vol_signed_60"], -1)

    def test_one_second_round_trip_survives_in_raw_path(self):
        a = tape(step=1)
        a[-2, 1] += 1
        x = read(a)
        self.assertEqual(x["ctx_es_rv_60"], 0)
        self.assertEqual(x["ctx_es_compression_15"], 1)
        self.assertEqual(x["ctx_es_position_300"], -1)
        self.assertEqual(x["ctx_es_eff_15"], 0)
        self.assertEqual(x["ctx_es_turn_60"], 1)
        self.assertEqual(x["ctx_es_jump_share"], 0.5)
        self.assertEqual(x["ctx_es_move_rate"], 2 / 60)

    def test_volume_increments_belong_to_changes_ending_at_the_sample(self):
        a = tape()
        a[-3:, 1] += (1, 1, 0.75)
        a[-3:, 5] = (8, 20, 2)
        x = read(a)
        self.assertEqual(x["ctx_vol_signed_15"], 6 / 30)
        self.assertEqual(x["ctx_vol_signed_60"], 6 / 120)
        self.assertEqual(x["ctx_vol_burst_60"], 20 / 120)
        self.assertEqual(x["ctx_vol_unchanged_60"], 110 / 120)
        self.assertEqual(x["ctx_vol_impact_60"], math.log1p(1000 * 1.25 / 2 / 120))
        self.assertEqual(x["ctx_vol_pace_15"], 1)
        self.assertEqual(x["ctx_vol_pace_60"], 1)
        a[-3:, 5] *= 2
        self.assertEqual(read(a)["ctx_vol_pace_15"], 2)

    def test_bad_volume_disables_only_affected_windows(self):
        a = tape()
        for value in (np.nan, np.inf, -1, 50000):
            a[-7, 5] = value
            x = read(a)
            self.assertEqual(x["ctx_vol_known_15"], 1)
            self.assertEqual(x["ctx_vol_known"], 0)
            self.assertEqual(x["ctx_vol_known_300"], 0)
            self.assertEqual(x["ctx_vol_pace_15"], 0)
            self.assertEqual(x["ctx_vol_pace_60"], 0)
            self.assertEqual(x["ctx_vol_log_60"], 0)


class IntermarketTests(unittest.TestCase):
    def test_known_lead_and_lag_and_frozen_calibration(self):
        a = tape()
        steps = np.random.default_rng(100).integers(-4, 5, len(a) + 2)
        a[:, 1] += steps[1:-1].cumsum() / 4
        a[:, 2] += steps[2:].cumsum()
        a[:, 3] += steps[:-2].cumsum() / 10
        x = read(a)
        self.assertGreater(x["ctx_nq_lead"], 0.8)
        self.assertLess(x["ctx_rty_lead"], -0.8)
        a[-12:, 1:4] += np.arange(1, 13)[:, None]
        changed = read(a)
        for name in ("nq", "rty"):
            for metric in ("sync", "lead"):
                key = f"ctx_{name}_{metric}"
                self.assertEqual(changed[key], x[key])
            self.assertNotEqual(changed[f"ctx_{name}_move_60"], x[f"ctx_{name}_move_60"])

    def test_known_beta_omits_links_touching_missing_quotes(self):
        a = tape()
        movement = np.random.default_rng(12).integers(-3, 4, len(a)).cumsum() / 4
        a[:, 1] += movement
        a[:, 2] += 2 * movement
        a[10, 2] = np.nan
        a[-1, 1] += 2
        for side in (1, -1):
            x = read(a, side)
            self.assertEqual(x["ctx_nq_fit"], 1)
            self.assertAlmostEqual(x["ctx_nq_sync"], 1)
            self.assertAlmostEqual(x["ctx_nq_lead"], 0)
            self.assertAlmostEqual(x["ctx_nq_residual_60"], side)
        a[-13, 2] = np.nan
        self.assertEqual(read(a)["ctx_nq_move_60"], 0)
        self.assertEqual(read(a)["ctx_nq_residual_60"], 0)
        self.assertEqual(read(a, start=150)["ctx_nq_fit"], 0)

    def test_vix_requires_updates_at_both_endpoints(self):
        a = tape()
        a[-1, 4] = 19
        x = read(a)
        self.assertEqual(x["ctx_vix_active"], 1)
        self.assertEqual(x["ctx_vix_move_60"], 0)
        a[:, 4] -= a[:, 0] / 500
        for side in (1, -1):
            x = read(a, side)
            self.assertAlmostEqual(x["ctx_vix_level"], 17.2)
            self.assertAlmostEqual(x["ctx_vix_move_60"], 1.12 * side)
            self.assertAlmostEqual(x["ctx_vix_move_300"], 1.6 * side)
        a[-37:, 4] = 18
        self.assertEqual(read(a)["ctx_vix_active"], 0)

    def test_option_basis_changes_do_not_create_strike_moves(self):
        a = tape()
        prev = (5025, 4965, 0.2, 0.4, 0.1, -0.2, 8.0, 502, 496)
        wall = (5026, 4976, 0.3, 0.3, 0.2, 0.1, 8.2, 502, 497)
        x = read(a, -1, wall, prev)
        self.assertEqual(x["ctx_opt_call_dist"], -13)
        self.assertEqual(x["ctx_opt_put_dist"], 12)
        self.assertEqual(x["ctx_opt_call_shift"], 0)
        self.assertEqual(x["ctx_opt_put_shift"], -5)
        self.assertAlmostEqual(x["ctx_opt_dlog_gamma"], 0.2)
        self.assertAlmostEqual(x["ctx_opt_dimbalance"], 0.3)
        for missing in (None, (np.nan,) * 9, (1, 2)):
            absent = read(a, wall=missing, previous=prev)
            self.assertFalse(any(v for k, v in absent.items() if k.startswith("ctx_opt_")))
            first = read(a, wall=wall, previous=missing)
            self.assertEqual(first["ctx_opt_present"], 1)
            self.assertEqual(first["ctx_opt_prev"], 0)
            self.assertEqual(first["ctx_opt_put_shift"], 0)
            self.assertEqual(first["ctx_opt_dlog_gamma"], 0)
