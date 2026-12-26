"""Auxiliary magnitude estimates and the protected, fee-adjusted hurdle."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m12_magnitude as mag


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Magnitude(unittest.TestCase):
    def setUp(self):
        # Each test year contains two larger contrasts, a small move and a cancellation.
        day = ["2020-01-02", "2021-02-01", "2022-05-03"]
        self.x = pd.DataFrame(
            dict(
                date=np.repeat(day, 4),
                stage=0,
                s=np.tile(np.arange(4), 3),
                d=1,
                atr=1.5,
                pts=3,
                g_att=1.5,
                x_clock_cash=[1, 1, 0, 0] * 3,
                x_peer_test=0,
                placebo_level_near=1,
            )
        )
        self.x["trigger"] = self.x.s
        for p, cost in (("n_", 3.72), ("z_", 6.22)):
            for side, gross in (("long", [20, -10, 2, 0]), ("short", [-10, 20, -2, 0])):
                self.x[p + side + "_gross"] = gross * 3
                self.x[p + side + "_net"] = np.tile(np.asarray(gross) - [cost, cost, cost, 0], 3)

    def test_weighting_common_component_and_actual_cancellations(self):
        out = mag.study(self.x, sides={"test": np.tile([1, -1, -1, 1], 2)})
        self.assertEqual(out["audit"]["fits"][0]["large"], 2)
        self.assertEqual(out["calibration"]["all"]["observed"], 0.5)
        self.assertEqual(out["calibration"]["all"]["vs_clock"], 0.25)
        self.assertEqual(out["calibration"]["all"]["vs_half_hour"], 0.0)
        for scenario, cost in (("normal", 3.72), ("both", 6.22)):
            s = out[scenario]["all"]
            self.assertEqual(s["n"], 8)
            self.assertEqual(s["magnitude"], 8)
            self.assertEqual(s["common"], 2.5)
            self.assertAlmostEqual(s["required"], 0.5 + (3 * cost - 10) / 64)
            self.assertAlmostEqual(s["test"]["weighted_accuracy"], 0.9375)
            self.assertAlmostEqual(s["test"]["net"], (38 - 3 * cost) / 4)

    def test_forecasts_ignore_same_year_labels_and_placebos(self):
        base, audit = mag._forecast(self.x)
        self.assertEqual([f["n"] for f in audit["fits"]], [4, 8])
        self.assertEqual(audit["features"], ["d", "atr", "g_att", "x_clock_cash", "x_peer_test"])
        self.assertEqual(base.quintile.nunique(), 1)
        self.x["placebo_level_near"] = np.arange(len(self.x))
        self.x.loc[4:7, ["n_long_gross", "n_short_gross"]] = np.nan
        changed, audit = mag._forecast(self.x)
        np.testing.assert_array_equal(changed.prob[:4], base.prob[:4])
        self.assertEqual([f["n"] for f in audit["fits"]], [4, 4])
        self.assertEqual(len(changed), 8)

    def test_half_hour_rate_uses_only_training_rows(self):
        self.x["s"] = np.tile([1800, 3600, 3601, 3602], 3)
        self.x.loc[4, "s"] = 5400
        self.x.loc[4:7, "n_long_gross"] = 100
        scored, _ = mag._forecast(self.x)
        # 5400 uses the cash-rate fallback. 3600 has one large pair in three.
        np.testing.assert_allclose(scored.half_hour[:4], [1.0, 1 / 3, 1 / 3, 1 / 3])

    def test_missing_history_and_wrong_side_rejected(self):
        with self.assertRaisesRegex(ValueError, "historical outcomes"):
            mag._forecast(self.x.iloc[4:])
        with self.assertRaisesRegex(ValueError, "Unmatched forced sides"):
            mag.study(self.x, sides={"test": np.zeros(8)})
