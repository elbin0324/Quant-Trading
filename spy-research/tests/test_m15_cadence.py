"""Controlled sub-sampling with a known between-sample crossing."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m15_cadence import FORECAST, locked_paths, observe, scored
    from quant.m15_learn import TERMS
    from tests.test_m12_swing import tape
    from tests.test_m13_signal import TOUCH
    from tools.m15_cadence import summary

DAY = "2026-04-01"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Cadence(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))
        base = tape(TOUCH + [4, 4.25, 2.5, 2.25] + [2, 2.25] * 105)
        raw = self.raw = np.repeat(base, 3, axis=0)
        raw[:, 0] += np.tile([0, 1, 2], len(base))
        raw[raw[:, 0] == 1270, 1] = 5005.5
        self.mes = raw[:, 1] + 0.25
        self.mes[raw[:, 0] == 1276] = np.nan
        self.fit = dict(
            year=2026,
            latest="2025-12-31",
            terms=TERMS,
            coef=dict(hit=[0] * len(TERMS), direct=[5] + [0] * (len(TERMS) - 1)),
        )

    def test_between_sample_hit_preserves_visit_and_missing_mes(self):
        panel, counts = observe(DAY, self.raw, self.mes, data=self.data)
        result = scored(panel, self.fit)
        visits = result.loc[result.s.eq(1269)].set_index("arm")
        self.assertEqual(set(visits.index), {"one", "three", "locked"})
        three, locked = visits.loc["three"], visits.loc["locked"]
        pd.testing.assert_series_equal(three[FORECAST], locked[FORECAST], check_names=False)
        self.assertEqual((three.trigger, three.q_result), (1278, "reject"))
        self.assertEqual((locked.trigger, locked.q_result), (1270, "break"))
        self.assertEqual((three.n_entry_s, locked.n_entry_s), (1275, 1275))
        self.assertEqual((three.n_split_s, locked.n_split_s), (1284, 1276))
        self.assertTrue(np.isnan(locked.mes_split))
        self.assertTrue(np.isfinite(three.mes_split))
        self.assertEqual(counts["one"]["marks"], 3 * counts["three"]["marks"])
        output = summary(result, {DAY: counts})
        self.assertEqual(output["locked"]["by_entry"], 1)
        self.assertEqual(output["locked"]["direct"]["n"]["priced"], 1)
        self.assertEqual(output["locked"]["direct"]["mes"]["priced"], 0)
        self.assertEqual(output["three"]["direct"]["mes"]["priced"], 1)

    def test_gap_and_quality_warmup_are_recomputed(self):
        # Remove only clock multiples of three, leaving the denser tape continuous.
        t = self.raw[:, 0]
        keep = ~np.isin(t, [1212, 1215, 1218])
        panel, counts = observe(DAY, self.raw[keep], self.mes[keep], data=self.data)
        self.assertEqual(counts["one"]["gaps"], 0)
        self.assertEqual(counts["three"]["gaps"], 1)
        self.assertGreater(counts["one"]["available"], counts["three"]["available"])
        self.assertEqual(set(panel.arm), {"one"})

    def test_locked_replay_ignores_coarse_outcomes(self):
        panel, _ = observe(DAY, self.raw, self.mes, data=self.data)
        coarse = panel.loc[panel.arm.eq("three")]
        a = locked_paths(DAY, self.raw, coarse)
        b = locked_paths(DAY, self.raw, coarse.assign(trigger=1272, n_split=5500, rule=1))
        pd.testing.assert_frame_equal(a, b, check_exact=True)
        with self.assertRaises(ValueError):
            locked_paths(DAY, self.raw, coarse.assign(visit=5100))

    def test_future_fit_misalignment_and_unmatched_data_are_rejected(self):
        panel, _ = observe(DAY, self.raw, self.mes, data=self.data)
        with self.assertRaises(ValueError):
            scored(panel, dict(self.fit, latest=DAY))
        with self.assertRaises(ValueError):
            observe(DAY, self.raw, self.mes[:-1], data=self.data)
        with self.assertRaises(ValueError):
            scored(panel[panel.arm.ne("locked")], self.fit)
        bad = panel.copy()
        bad.loc[panel.arm.eq("locked"), "current_atr"] *= 2
        with self.assertRaises(AssertionError):
            scored(bad, self.fit)
