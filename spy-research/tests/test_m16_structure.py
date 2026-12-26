"""First-visit ES measurements on synthetic paths, with no private inputs."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m15_learn import initial_visits
    from quant.m15_timing import visits
    from quant.m16_structure import (
        FEATURES,
        INPUT,
        KEY,
        _candles,
        _references,
        _tests,
        features,
    )
    from tests.test_m12_swing import DAY, tape
    from tests.test_m13_signal import TOUCH
    from tools.m16_structure import validate


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Structure(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY}))

    def sample(self, raw):
        return initial_visits(visits(DAY, raw, data=self.data))

    def test_candles_overlap_flat_and_signed_wicks(self):
        edges = np.arange(60, -1, -4)
        p = np.full(61, 5000.0)
        flat = _candles(p, edges, 1, 1.0)
        self.assertEqual((*flat[:6], *flat[7:]), (0,) * 6 + (1, 0))
        p[-4:] = [4998, 5002, 5001, 5001]
        up = _candles(p, edges, 1, 1.0)
        down = _candles(p, edges, -1, 1.0)
        self.assertEqual(up[0], 1.0)
        self.assertEqual(up[3], 1 / 4)
        self.assertEqual(up[7], 3 / 4)
        self.assertAlmostEqual(up[8], 4 / np.sqrt(5))
        np.testing.assert_allclose(up[:6], -np.array(down[:6]))
        self.assertEqual(up[6:], down[6:])

    def test_same_orientation_and_clipped_values(self):
        result = []
        for d in (1, -1):
            raw = tape(TOUCH, d=d)
            rows = self.sample(raw)
            x = features(DAY, raw, rows)
            self.assertEqual(len(FEATURES), 18)
            self.assertEqual(x.h_body_1m.iat[0], 4)
            self.assertEqual(x.h_history_tests.iat[0], 0)
            self.assertEqual(x.h_history_coverage.iat[0], 1200 / 5400)
            self.assertEqual(x.h_room_ahead.iat[0], 4)
            self.assertEqual(x.h_room_behind.iat[0], 1.25)
            result.append(x)
        pd.testing.assert_frame_equal(*result, check_exact=True)

    def test_noisy_reentries_jumps_and_unresolved_attempt(self):
        x = np.array([0, -1.25, -0.25, -1.5, -1, -0.25, -1, 0, -1.5, 2, -1.5, -0.25])
        self.assertEqual(_tests(x, 0.25, 1.5), (3, 2, 0, 1))
        self.assertEqual(_tests(x[:3], 0.25, 1.5), (0, 0, 0, 0))
        # The final pre-origin quote touches, then origin itself would reject.
        # At the strict prior cutoff no rejection has been observed.
        raw = tape(TOUCH)
        raw[-5, 1] = 5003.75
        row = features(DAY, raw, self.sample(raw)).iloc[0]
        self.assertEqual((row.h_history_tests, row.h_history_known, row.h_history_last), (1, 0, 0))
        raw[-6, 1] = 5005.50
        row = features(DAY, raw, self.sample(raw)).iloc[0]
        self.assertEqual((row.h_history_tests, row.h_history_known, row.h_history_last), (1, 1, 1))

    def test_reference_families_and_room_from_contact(self):
        self.assertEqual(
            _references(np.array([4999.75, 5000.25]), 5000.0, 5000, 0.25, 4, 4999.75, 1),
            (3, 4, 4, 1),
        )
        for d in (1, -1):
            count, ahead, behind, rounded = _references(
                np.array([4998, 5005]), 5002, 5000, 0.25, 4, 5001, d
            )
            self.assertEqual((count, rounded), (1, 1))
            self.assertEqual((ahead, behind), (0.25, 0.75) if d == 1 else (0.75, 0.25))

    def test_prefix_only_and_index_alignment(self):
        raw = tape(np.cumsum(np.random.default_rng(16016).integers(-4, 5, 10800)) / 4)
        rows = self.sample(raw).iloc[::-1]
        full = features(DAY, raw, rows)
        self.assertGreater(len(rows), 5)
        self.assertTrue(full.index.equals(rows.index))
        for s in rows.s.unique():
            observed = raw[raw[:, 0] <= s]
            same = rows.loc[rows.s.eq(s), list(INPUT)]
            prefix = features(DAY, observed, same)
            pd.testing.assert_frame_equal(prefix, full.loc[same.index], check_exact=True)
        raw[:, 2:] = 1234
        poison = rows.assign(trigger=-1, n_entry=99999.0, rule=0)
        pd.testing.assert_frame_equal(full, features(DAY, raw, poison), check_exact=True)

    def test_empty_bad_provenance_and_interruption(self):
        raw = tape(TOUCH)
        rows = self.sample(raw)
        empty = features(DAY, raw[:0], rows.iloc[:0])
        self.assertEqual(empty.shape, (0, len(FEATURES)))
        for changed in (
            rows.assign(stage=2),
            rows.assign(visit_s=111),
            rows.assign(current_atr=3),
            rows.assign(level=5000),
            rows.assign(visit=5010),
            rows.assign(origin_s=1263),
            rows.assign(band=1),
            rows.assign(excursion=4),
            pd.concat([rows, rows]),
        ):
            with self.assertRaises(ValueError):
                features(DAY, raw, changed)
        with self.assertRaises(ValueError):
            features(DAY, raw[:-1], rows)
        broken = np.delete(raw, slice(-8, -5), axis=0)
        with self.assertRaises(ValueError):
            features(DAY, broken, rows)
        table = rows[list(KEY)].join(features(DAY, raw, rows))
        validate(rows, table)
        for changed in (
            table.assign(h_history_known=1),
            table.assign(h_round_near=1),
            table.assign(h_overlap=np.nan),
            table.assign(h_body_1m=4.1),
            table.assign(h_history_last=1),
        ):
            with self.assertRaises(ValueError):
                validate(rows, changed)
