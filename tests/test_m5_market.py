"""Causal market features, paired grid labels and gross dollar predictions."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m5_exits
    from quant import m5_market as m

DAY = "2022-01-03"


def tape(start=0, end=5400):
    """One point per minute, sampled every three seconds, two seconds off the clock."""
    t = np.arange(start + 2, end, 3)
    p = 4000 + (t - start) // 15 / 4
    return np.column_stack((t, p, 3 * p, p / 2, np.full(len(t), np.nan), np.ones(len(t))))


@unittest.skipUnless(RESEARCH, "requires research extra")
class GridMarket(unittest.TestCase):
    def test_prefixes_include_only_known_opening_prices_and_completed_ranges(self):
        a = tape(53400, 60000)
        indices = a[:, 0].searchsorted([55799, 55800, 57599, 57600, 58000, 59900])
        all_rows = m.features(DAY, a, indices)
        for k, i in enumerate(indices):
            prefix = m.features(DAY, a[: i + 1], [i])
            np.testing.assert_allclose(prefix.to_numpy()[0], all_rows.iloc[k], atol=1e-12)
        self.assertFalse(all_rows.g_stale.any())
        np.testing.assert_allclose(all_rows.g_atr, 1)
        np.testing.assert_allclose(all_rows.g_position_900, 1)
        np.testing.assert_allclose(all_rows.g_flow_300, 0.2)
        np.testing.assert_allclose(all_rows.g_nq_60, 0, atol=1e-12)
        self.assertEqual(all_rows.g_opening.iloc[2], 0)
        self.assertAlmostEqual(all_rows.g_opening.iloc[3], np.sqrt(30))
        self.assertAlmostEqual(all_rows.g_cash.iloc[4], np.sqrt((58001 - 55802) / 60), places=1)
        self.assertFalse(all_rows.g_session.any())  # No 18:01 observation.
        # Include later rows in the same call to catch accidental use of a forming bar.
        a[indices[3] + 1 :, 1:] += 100
        shocked = m.features(DAY, a, indices)
        pd.testing.assert_frame_equal(shocked.iloc[:4], all_rows.iloc[:4])

    def test_missing_peers_and_feed_resets(self):
        a = tape()
        a[:, 2:4] = np.nan
        a[:, 5] = np.nan
        i = a[:, 0].searchsorted([300, 1800, 3600])
        x = m.features(DAY, a, i)
        self.assertTrue(np.isfinite(x.to_numpy()).all())
        self.assertEqual(x.g_stale.tolist(), [1, 0, 0])
        self.assertFalse(x.filter(regex="flow|nq|rty").to_numpy().any())
        self.assertGreater(x.g_session.iloc[1], 0)
        a[:20, 1] = 3000
        pd.testing.assert_frame_equal(x, m.features(DAY, a, i))
        for cause in ("gap", "jump", "flat"):
            b = a.copy()
            if cause == "gap":
                b = b[(b[:, 0] < 1200) | (b[:, 0] >= 1260)]
            if cause == "jump":
                b[b[:, 0] >= 1200, 1] += 100
            if cause == "flat":
                b[(b[:, 0] >= 1200) & (b[:, 0] < 1440), 1] = 4020
            j = b[:, 0].searchsorted([1800, 3600])
            rows = m.features(DAY, b, j)
            self.assertEqual(rows.g_stale.tolist(), [1, 0], cause)
            self.assertEqual(rows.g_session.iloc[1], 0, cause)
        a[:, 1] = 4000
        self.assertTrue(m.grid(DAY, a).empty)

    def test_pause_changed_on_june_28(self):
        a = tape(77700, 82800)
        idx = a[:, 0].searchsorted([80100, 81000, 82200])
        old = m.features("2021-06-25", a, idx)
        new = m.features("2021-06-28", a, idx)
        self.assertEqual(old.g_stale.tolist(), [1, 1, 0])
        self.assertFalse(new.g_stale.any())
        self.assertEqual(old.g_es_3600.iloc[2], 0)
        self.assertGreater(new.g_es_3600.iloc[2], 0)

    def test_grid_observed_clock_and_both_delayed_exits(self):
        a = tape(53100, 59400)
        g = m.grid(DAY, a)
        t, p = a[:, 0].astype(int), a[:, 1]
        self.assertEqual(g.s.unique()[:4].tolist(), [54902, 55802, 56102, 56402])
        self.assertEqual(g.minutes.iloc[:2].tolist(), [10, 30])
        self.assertEqual(g.pts.iloc[:2].tolist(), [3, 5])
        for r in g.itertuples():
            self.assertIn(r.s, t)
            i = t.searchsorted(r.s)
            for side, actual in ((1, r.long), (-1, r.short)):
                ref = m5_exits.single(DAY, t, p, i, r.minutes, r.pts, side)
                self.assertEqual(actual, ref["gross"])
                self.assertEqual(ref["entry_s"], r.s + 6)
        # An unresolved long cannot be paired with a completed short.
        self.assertFalse((g.s >= 58800).any())
        self.assertTrue(m.features(DAY, a, []).empty)
        with self.assertRaises(ValueError):
            m.features(DAY, a, [50, 49])

    def test_direction_symmetry_json_replay_and_abstention(self):
        rows = m.grid(DAY, tape())
        rows.index = np.arange(len(rows)) // 2
        x, y = rows.drop(columns=["long", "short"]), rows[["long", "short"]]
        model = m.fit(x, y)
        self.assertEqual(model["trained_through"], DAY)
        self.assertEqual(model["n_train"], len(x))
        saved = json.loads(json.dumps(model, allow_nan=False))
        forecasts = m.predict(saved, x)
        self.assertTrue((forecasts[:, 0] > 0).all())
        self.assertFalse(forecasts[:, 1].any())
        np.testing.assert_allclose(m.predict(saved, x.iloc[:1]), forecasts[:1])
        np.testing.assert_allclose(m.predict(saved, rows.assign(long=-1e5)), forecasts)
        inverse = m.fit(x, y.assign(long=y.short, short=y.long))
        np.testing.assert_allclose(m.predict(inverse, x), -forecasts)
        self.assertFalse(m.predict(model, x.assign(g_stale=1)).any())
        self.assertEqual(m.predict(model, x.iloc[:0]).shape, (0, 2))
        with self.assertRaises(ValueError):
            m.fit(x, y.assign(long=np.nan))
        with self.assertRaises(ValueError):
            m.fit(x, y.iloc[::-1])

    def test_temporal_weight_and_shared_half_hour(self):
        batch = m.grid(DAY, tape()).iloc[:1]
        old = batch.assign(date="2021-01-03", long=20.0, short=-20.0)
        new = batch.assign(long=-10.0, short=10.0)
        history = pd.concat([old, old, old, new])
        model = m.fit(history, history)
        self.assertEqual(model["n_half_hours"], 2)
        # One year discounts the older half-hour by half, regardless of duplicates.
        np.testing.assert_allclose(m.predict(model, new), 0, atol=1e-12)

    def test_revision_weight_override_and_validation(self):
        history = m.grid(DAY, tape()).iloc[:2]
        # These rows share the same decision and half-hour.
        pilot = m.fit(history, history)
        same = m.fit(history, history, weights=np.array([0.5, 0.5]))
        self.assertEqual(pilot, same)
        revised = m.fit(history, history, weights=np.array([0.25, 0.25]))
        self.assertNotEqual(revised["variance_coef"], pilot["variance_coef"])
        self.assertNotEqual(revised["coef"], pilot["coef"])
        for bad in (
            [1, 1],
            np.ones(1),
            np.ones((2, 1)),
            np.array([1, 0]),
            np.array([-1, 1]),
            np.array([1, np.nan]),
            np.array([np.inf, 1]),
            np.array(["1", "1"]),
        ):
            with self.assertRaises(ValueError):
                m.fit(history, history, weights=bad)
