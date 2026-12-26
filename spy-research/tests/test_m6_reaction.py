"""Hand-calculated Model 6B trigger windows on synthetic ES and peer observations."""

import unittest
from importlib.util import find_spec
from math import isfinite, log1p, sqrt

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m6_reaction import FEATURES, features


def sample(path, d=1, elapsed=None, volume=None, start=57600):
    a = np.tile([0.0, 5000, 10000, 2000, 17, 10], (len(path), 1))
    a[:, 0] = start + (3 * np.arange(len(a)) if elapsed is None else np.array(elapsed))
    a[:, 1] += d * np.array(path)
    if volume is not None:
        a[:, 5] = volume
    return a


def reaction(a, d=1):
    return features(a, 4999.5, 5000.5, 5000, d, 2)


@unittest.skipUnless(RESEARCH, "requires research extra")
class ReactionTests(unittest.TestCase):
    def test_immediate_contact_and_finite_schema(self):
        a = sample([-0.25, 0, 1, -2])
        a[:, 2:] = np.nan
        self.assertLessEqual(len(FEATURES), 35)
        for n in range(1, len(a) + 1):
            x = reaction(a[:n])
            self.assertEqual(tuple(x), FEATURES)
            self.assertTrue(all(k.startswith("r_") for k in x))
            self.assertTrue(all(type(v) is float and isfinite(v) for v in x.values()))
        touch = reaction(a[:1])
        self.assertEqual(touch.pop("r_extension"), -0.125)
        self.assertFalse(any(touch.values()))

    def test_reflected_paths_and_elapsed_time_weighting(self):
        mirrored = []
        for d in (1, -1):
            a = sample(
                [0, 0.5, 1, 1, 0.25, -0.75, -1],
                d,
                elapsed=[0, 2, 5, 8, 11, 15, 18],
                volume=[np.nan, 10, 20, 30, 40, 50, 60],
            )
            a[-1, 2:5] += d * np.array([5, -1, -2])
            mirrored.append(reaction(a, d))
        self.assertEqual(*mirrored)
        x = mirrored[0]
        expected = dict(
            seconds=18,
            extension=-0.5,
            move=-0.5,
            efficiency=-1 / 3,
            rv=sqrt(2.125) / 2,
            move_15=-0.75,
            change_rate=5 / 6,
            reversals=0.25,
            peak_age=10,
            candle_body=-0.5,
            candle_range=1,
            candle_close=-1,
            candle_wick=0.5,
            band_time=2 / 18,
            far_time=3 / 18,
            returns=1,
            through=0.25,
            recoil=0.25,
            hold_seconds=-3,
            volume_known=1,
            volume_coverage=1,
            activity_log=log1p(210 / 18),
            pressure=-120 / 210,
            pressure_15=-130 / 200,
            flat_volume=30 / 210,
            band_volume=50 / 210,
            absorption=30 / 210,
            nq_known=1,
            nq_move=5,
            rty_known=1,
            rty_move=-5,
            vix_known=1,
            vix_move=2,
        )
        self.assertEqual(len(expected), len(x))
        for key, value in expected.items():
            self.assertAlmostEqual(x["r_" + key], value, msg=key)

    def test_partial_candle_restarts_at_clock_boundary(self):
        a = sample([0.5, 1, 1.5, 1.25, 1.25], start=57654)
        at = reaction(a[:3])
        self.assertEqual(at["r_hold_seconds"], 3)
        self.assertEqual(at["r_candle_body"], 0)
        self.assertEqual(at["r_candle_range"], 0)
        after = reaction(a)
        self.assertEqual(after["r_candle_range"], 0.125)
        self.assertEqual(after["r_candle_body"], -0.125)
        self.assertEqual(after["r_candle_close"], -1)
        self.assertEqual(after["r_candle_wick"], 0)
        a[3:] = np.nan
        self.assertEqual(at, reaction(a[:3]))

    def test_activity_requires_complete_post_contact_increments(self):
        a = sample([0, -0.75, 0.25], volume=[50000, 4, 6])
        x = reaction(a)
        self.assertEqual(x["r_pressure"], 0.2)
        self.assertEqual(x["r_absorption"], -0.4)
        for invalid in (np.nan, np.inf, -1, 50000):
            a[1, 5] = invalid
            bad = reaction(a)
            self.assertEqual(bad["r_volume_coverage"], 0.5)
            self.assertEqual(bad["r_volume_known"], 0)
            self.assertEqual(bad["r_pressure"], 0)
            self.assertEqual(bad["r_absorption"], 0)
            self.assertEqual(bad["r_move"], x["r_move"])
        a[1:, 5] = 0
        flat = reaction(a)
        self.assertEqual(flat["r_volume_coverage"], 1)
        self.assertEqual(flat["r_volume_known"], 0)

    def test_unavailable_peer_endpoints_and_unchanged_es(self):
        a = sample([0, 0, 0])
        a[0, 2] = np.nan
        a[-1, 3] = np.inf
        a[1, 4] = np.nan
        x = reaction(a)
        self.assertEqual(x["r_nq_known"], 0)
        self.assertEqual(x["r_rty_known"], 0)
        self.assertEqual(x["r_vix_known"], 1)
        self.assertEqual(x["r_vix_move"], 0)
        self.assertEqual(x["r_band_time"], 1)
        self.assertEqual(x["r_flat_volume"], 1)
        self.assertEqual(x["r_efficiency"], 0)
        self.assertEqual(x["r_reversals"], 0)
        self.assertTrue(all(isfinite(v) for v in x.values()))

    def test_invalid_contact_or_clock(self):
        a = sample([0, 0.25])
        for bad in (a[:0], a[:, :-1], a[::-1], sample([1, 0]), sample([0, np.nan])):
            with self.assertRaises(ValueError):
                reaction(bad)
        with self.assertRaises(ValueError):
            reaction(a, 0)
        with self.assertRaises(ValueError):
            features(a, 4999.5, 5000.5, 5000, 1, 0)
