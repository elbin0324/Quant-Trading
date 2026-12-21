"""Market state is shared across range contacts, delayed decisions and reviews."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m27_context import FEATURES, INPUT, _rejections, context
    from tests.test_m23_events import DAY, tape


def request(s, kind="open", d=1):
    return (s, d, 20000, 2, 12, kind, 57600 if kind == "open" else 55800)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SharedContext(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def test_both_ranges_at_publication_duplicate_clocks_and_arbitrary_order(self):
        outputs = []
        for d in (1, -1):
            raw = tape({57600: 2, 57606: 14}, d=d)
            rows = pd.DataFrame(
                [
                    request(57600, d=d),
                    request(55800, "pre", d),
                    request(57600, "pre", d),
                    request(57606, d=d),
                ],
                index=[7, 7, 2, 7],
                columns=INPUT,
            )
            x = context(DAY, raw, rows, self.data)
            outputs.append(x)
            self.assertEqual(tuple(x.columns), FEATURES)
            self.assertEqual(x.index.tolist(), rows.index.tolist())
            self.assertEqual(x.x_open.tolist(), [1, 0, 0, 1])
            self.assertEqual(x.x_both_ranges.tolist(), [1, 0, 1, 1])
            self.assertEqual(x.x_confluence.tolist(), [2, 1, 2, 2])
            self.assertEqual(x.x_depth.tolist(), [1, 0, 1, 4])
            self.assertTrue(x.abs().le(4).all().all())
            self.assertTrue(x.loc[:, "x_volume_ok":].eq(0).all().all())
            for i, s in enumerate(rows.s):
                y = context(DAY, raw[raw[:, 0] <= s], rows.iloc[[i]], self.data)
                pd.testing.assert_frame_equal(y, x.iloc[[i]], check_exact=True)
        pd.testing.assert_frame_equal(outputs[0], outputs[1], check_exact=True)

    def test_room_relative_to_mark_and_trailing_means_use_complete_closes(self):
        path = {54000: 12, 54003: -15, 57600: 2}
        path.update({57597 - 60 * k: -5 for k in range(5)})
        rows = pd.DataFrame([request(57600)], columns=INPUT)
        x = context(DAY, tape(path), rows, self.data).iloc[0]
        self.assertAlmostEqual(x.x_room_behind, 7 / 12)
        self.assertAlmostEqual(x.x_room_ahead, 10 / 12)
        # Last five sampled minute closes are -5 ticks, last twenty average -2.
        self.assertAlmostEqual(x.x_ma_spread, -3 / 2)
        self.assertEqual(x.x_confluence, 1)

    def test_completed_visits_only_and_elapsed_time_in_band(self):
        path = {55800: -4, 55803: -2, 55806: -3, 55809: -2, 55812: -4, 55815: 2}
        rows = pd.DataFrame([request(s, "pre") for s in (55809, 55812, 55815)], columns=INPUT)
        x = context(DAY, tape(path), rows, self.data)
        self.assertEqual(x.x_rejections.tolist(), [0, 1, 1])
        np.testing.assert_allclose(x.x_dwell, [1 / 3, 1 / 2, 2 / 5])
        # A full breach and return does not count as a rejected approach.
        sequence = np.array([-4, -3, -2, -3, -2, -4, 0, -4, 0, 2, -4])
        self.assertEqual(_rejections(sequence, 2), 2)

    def test_lagged_market_inputs_change_the_same_candle_interactions(self):
        raw = tape({57549: -5, 57603: 2})
        t = raw[:, 0]
        alternating = np.arange(len(t)) % 2
        raw = np.column_stack(
            (raw, 15000 + alternating / 4, 2000 + alternating / 10, 20 + alternating / 100)
        )
        raw[t == 57597, 2:] += [3, 0.5, -0.1]
        rows = pd.DataFrame([request(s) for s in (57600, 57603)], columns=INPUT)
        bars = np.array([[m, 5000, 5000.25, 4999.75, 5000, 100] for m in range(900, 961)])
        bars[bars[:, 0] == 959] = [959, 4999, 5000, 4999, 5000, 400]
        file = self.data / "m3bars" / (DAY + ".npy")
        file.parent.mkdir()
        np.save(file, bars)
        x = context(DAY, raw, rows, self.data)
        self.assertTrue(x[["x_volume_ok", "x_peers_ok", "x_vix_ok"]].eq(1).all().all())
        self.assertEqual(x.x_surge.tolist(), [0, 2])
        self.assertEqual(x.x_pressure.tolist(), [0, 0.5])
        v = x.iloc[1]
        self.assertGreater(v.x_peer_gap, 0)
        self.assertGreater(v.x_vix_easing, 0)
        self.assertAlmostEqual(v.x_body, 3 / 2)
        self.assertAlmostEqual(v.x_wick, 4 / 7)
        self.assertAlmostEqual(v.x_wick_activity, v.x_wick)
        self.assertAlmostEqual(v.x_pressure_progress, v.x_efficiency / 2)
        self.assertAlmostEqual(v.x_pressure_peer, v.x_peer_gap / 2)
        for i, s in enumerate(rows.s):
            prefix = raw[t <= s].copy()
            prefix[prefix[:, 0] > s - 6, 2:] = np.nan
            np.save(file, bars[bars[:, 0] < (s - 2) // 60])
            y = context(DAY, prefix, rows.iloc[[i]], self.data)
            pd.testing.assert_frame_equal(y, x.iloc[[i]], check_exact=True)

        # Identical ES history, but RTY goes missing and the last minute fails its price check.
        raw[t == 57597, 3] = np.nan
        bars[bars[:, 0] == 959, 1:5] += 10
        np.save(file, bars)
        z = context(DAY, raw, rows, self.data).iloc[1]
        self.assertEqual(z.x_wick, v.x_wick)
        self.assertEqual(z.x_vix_easing, v.x_vix_easing)
        self.assertFalse(z.x_peers_ok or z.x_volume_ok or z.x_peer_gap or z.x_surge)
        self.assertFalse(z.x_wick_activity or z.x_pressure_progress or z.x_pressure_peer)

    def test_unknown_or_interrupted_geometry_is_rejected(self):
        raw = tape({57600: 2})
        rows = pd.DataFrame([request(57660)], columns=INPUT)
        self.assertEqual(tuple(context(DAY, raw, rows.iloc[:0]).columns), FEATURES)
        for changed in (
            rows.assign(s=57601),
            rows.assign(freeze_s=57603),
            rows.assign(s=57597),
            rows.assign(d=0),
            rows.assign(kind="bad"),
            rows.assign(level_tick=19999),
            rows.assign(band=3),
            rows.assign(r=0),
            rows.assign(s=np.nan),
            rows.drop(columns="d"),
        ):
            with self.assertRaises(ValueError):
                context(DAY, raw, changed, self.data)
        gap = raw[(raw[:, 0] <= 57600) | (raw[:, 0] >= 57612)]
        with self.assertRaises(ValueError):
            context(DAY, gap, rows, self.data)
