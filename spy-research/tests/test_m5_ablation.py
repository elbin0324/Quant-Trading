"""Diagnostic fit and exclusion tests with generated rows."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "scipy", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m5_ablation as m


@unittest.skipUnless(RESEARCH, "requires research extra")
class Ablation(unittest.TestCase):
    def test_disjoint_block_inputs(self):
        x = dict(
            x_side=1,
            x_body=1,
            x_ctx_es_move_15=2,
            x_mem_count=2,
            x_ctx_vix_active=1,
            x_ctx_opt_call_dist=1,
            x_close=1,
            x_ctx_opt_expiry=1,
            long_gross=1,
            g_atr=2,
            date=2,
        )
        blocks = m.groups(x)
        self.assertEqual(len(set(sum(blocks.values(), []))), 11)
        self.assertEqual(blocks["encounter"], ["x_close", "x_ctx_opt_call_dist"])
        self.assertEqual(blocks["history"], ["x_mem_count"])
        self.assertNotIn("long_gross", sum(blocks.values(), []))

    def test_scaling_uses_training_only(self):
        x = np.array([[1.0], [3.0], [2.0], [5.0]])
        z = m.split_features(x, np.array([0.5, 0.5]))
        np.testing.assert_allclose(z[:, 0], [-1.0, 1.0, 0.0, 3.0])

    def test_paired_bootstrap_reference_and_sign(self):
        errors = np.ones((3, 12))
        errors[:, m.NAMES.index("ridge_full")] = 0.25
        d = m.effects(errors, ["January", "January", "March"])
        self.assertEqual(len(d), 16)
        self.assertEqual(d["ridge_full minus trees_full"]["delta"], -0.75)
        self.assertEqual(d["ridge_core minus ridge_full"]["simultaneous"], [0.75, 0.75])

    def test_no_target_from_current_or_later_fold(self):
        a = pd.DataFrame(
            dict(
                date=["2020-11-20", "2020-12-15", "2021-02-04", "2021-08-02"],
                minutes=10,
                s=60000,
                x_atr=1.0,
                x_side=[1, -1, -1, 1],
                pts=4.0,
                long_gross=[1000.0, -10.0, 9.0, 6.0],
                short_gross=[-1000.0, 10.0, -9.0, -6.0],
            )
        )

        def check(train, pred, y, w):
            np.testing.assert_allclose(y, [3.0, 0.5])
            self.assertEqual((len(train), len(pred), len(w)), (2, 1, 2))
            return np.ones(1), -np.ones(1)

        with patch.object(m, "forecast", check):
            z = m.fold(a, "2021-01-01", "2021-07-01", m.groups(a))
            np.testing.assert_allclose(z, [[-20.0] * 6 + [20.0] * 6])
            with self.assertRaises(ValueError):
                m.fold(a, "2021-01-01", "2024-07-01", m.groups(a))
