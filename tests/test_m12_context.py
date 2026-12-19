"""Tests for swing context that need no price archive."""

import unittest
from datetime import date
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m12_context as ctx

DAY = "2023-11-21"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class TestContext(unittest.TestCase):
    def setUp(self):
        t = np.arange(3000)
        p = 5006 + (t // 3 % 2) * 0.25
        p[[1980, 2040, 2220, 2401, 2420]] = [5005, 5008, 5005, 5007.75, 5009]
        self.raw = np.column_stack(
            (t, p, 16000 + t % 3 * 0.25, 2000 + t % 2 * 0.1, 18 + t % 5 * 0.01)
        )
        self.bars = np.array(
            [
                (m, x[0], x.max(), x.min(), x[-1], 400 if m == 39 else 100)
                for m, x in enumerate(p.reshape(-1, 60))
            ]
        )
        self.events = pd.DataFrame(
            dict(
                date=DAY,
                d=1,
                level=5008,
                band=0.25,
                atr=1,
                origin_s=1980,
                pivot_s=2040,
                turn_s=2220,
                s=2401,
                trigger=[2401, 2420],
                stage=[0, 1],
                mark=[5007.75, 5009],
            ),
            index=[9, 4],
        )

    def context(self, previous=(), **opts):
        return ctx.features(DAY, self.raw, self.events, self.bars, previous, **opts)

    def test_prefix_and_publication_lag(self):
        full = self.context()
        self.assertTrue(full.index.equals(self.events.index))
        self.assertEqual(tuple(full), ctx.FEATURES + ctx.PLACEBO)
        self.assertTrue(np.isfinite(full.to_numpy()).all())
        # Minute 39 closes at 2400. A decision at 2401 can only see minute 38.
        self.assertEqual(full.x_volume_surge.tolist(), [0, 2])
        self.assertEqual(full.x_volume_change.tolist(), [0, 2])
        self.events = self.events.iloc[:1]
        self.bars = self.bars[:39]
        self.raw = self.raw[:2402]
        pd.testing.assert_frame_equal(self.context(), full.iloc[:1], check_exact=True)

    def test_exact_second_boundary(self):
        self.raw[2400, 1] = 5009
        self.bars[39, [2, 4]] = 5009
        self.assertEqual(self.context().x_volume_ok.tolist(), [1, 0])
        self.assertEqual(self.context(seconds=True).x_volume_ok.tolist(), [1, 1])
        self.bars[39, 5] = -3
        self.assertEqual(self.context(seconds=True).x_volume_ok.tolist(), [1, 0])

    def test_missing_inputs_are_local(self):
        self.raw[:, 3:] = np.nan
        self.bars = None
        out = self.context()
        self.assertEqual(len(out), 2)
        self.assertFalse(out[list(ctx.VOLUME)].to_numpy().any())
        self.assertFalse(out.x_level_vwap_ok.any())
        self.assertFalse(out.x_level_prior_ok.any())
        self.assertFalse(out.x_peer_rty_ok.any())
        self.assertFalse(out.x_peer_vix_ok.any())
        self.assertTrue(out.x_peer_nq_ok.all())
        self.assertTrue((out.x_level_sma_count == 1).all())

    def test_prior_separations_and_crosses(self):
        self.raw[500:506, 1] = [5007.75, 5007.5, 5008, 5008.25, 5007, 5007.75]
        self.raw[800, 1] = 5008.5
        out = self.context()
        np.testing.assert_allclose(out.x_history_tests, np.log1p(2))
        np.testing.assert_allclose(out.x_history_crosses, np.log1p(1))
        np.testing.assert_allclose(out.x_history_beyond, 1 / (1980 - 60))
        # Reflect ES around the pivot. The context is expressed in attack units.
        self.raw[:, 1] = 10016 - self.raw[:, 1]
        self.events["mark"] = 10016 - self.events.mark
        self.events["d"] = -1
        keys = list(ctx.HISTORY + ctx.PRICE)
        pd.testing.assert_frame_equal(self.context()[keys], out[keys])

    def test_reference_families_and_shifted_map(self):
        previous = (
            ("prior_day_high", 5008.25, 5),
            ("prior_week_high", 5008, 5),
            ("sma_20_day", 5008.1, 2),
            ("ema_20_day", 5007.9, 2),
            ("prior_day_close", 5009, 5),
        )
        out = self.context(previous)
        self.assertTrue((out.x_level_count == 2).all())
        self.assertTrue(out.x_level_near.all())
        self.assertTrue((out.x_level_break_room == 1).all())
        self.assertFalse(out.placebo_level_near.any())
        shift = 3 if date.fromisoformat(DAY).toordinal() % 2 == 0 else -3
        placebo = self.context((("prior_day_high", 5008 - shift, 5),))
        self.assertFalse(placebo.x_level_near.any())
        self.assertTrue(placebo.placebo_level_near.all())
        self.assertFalse(any(k.startswith("placebo_") for k in ctx.FEATURES))

    def test_overnight_and_opening_publication(self):
        t = np.arange(0, 57000, 3)
        p = 5006 + (t // 3 % 2) * 0.25
        p[t == 55140] = 5008
        self.raw = np.column_stack((t, p, 3 * p, 0.5 * p, np.full(len(t), 20.0)))
        self.events = pd.concat([self.events, self.events], ignore_index=True)
        self.events["s"] = [55800, 55800, 56700, 56700]
        self.events["trigger"] = [55800, 55803, 56700, 56703]
        self.events["mark"] = p[self.events.trigger // 3]
        self.events["origin_s"] = 54900
        self.events["pivot_s"] = 55140
        self.events["turn_s"] = 55320
        self.bars = None
        out = self.context()
        self.assertEqual(out.x_level_overnight_ok.tolist(), [0, 1, 1, 1])
        self.assertEqual(out.x_level_opening_ok.tolist(), [0, 0, 0, 1])
        self.raw = self.raw[(t < 3600) | (t > 3615)]
        self.assertFalse(self.context().x_level_overnight_ok.any())

    def test_peer_gap_and_transition(self):
        self.raw[[1980, 2040, 2220, 2401], 2] = [16000, 16008, 15996, 16005]
        row = self.context().iloc[0]
        gap = (5008 * (16005 / 16008 - 1) + 0.25) / np.sqrt(361 / 60)
        attack = 5005 * (16008 / 16000 - 1) - 3
        now = (5005 * (16005 / 15996 - 1) - 2.75) / np.sqrt(181 / 60)
        self.assertEqual(row.x_peer_nq_ok, 1)
        self.assertEqual(row.x_peer_nq_change_ok, 1)
        self.assertAlmostEqual(row.x_peer_nq_gap, gap)
        self.assertAlmostEqual(row.x_peer_nq_change, now - attack)

    def test_stale_missing_and_discontinuous_peers(self):
        self.raw[2370:, 2] = 16000
        self.raw[2100, 3] = np.nan
        self.raw[2100, 4] = 49
        self.assertFalse(self.context()[list(ctx.PEER)].to_numpy().any())

    def test_empty_interrupted_and_misaligned(self):
        blank = ctx.features(DAY, self.raw, self.events.iloc[:0], None, ())
        self.assertEqual(tuple(blank), ctx.FEATURES + ctx.PLACEBO)
        self.events.loc[9, "mark"] += 1
        with self.assertRaisesRegex(ValueError, "alignment"):
            self.context()
        self.events.loc[9, "mark"] -= 1
        self.raw = np.delete(self.raw, np.arange(2100, 2111), axis=0)
        with self.assertRaisesRegex(ValueError, "Interrupted"):
            self.context()
