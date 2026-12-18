"""Checks for the paired directional learner. Synthetic decisions only."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m5_structure as m


def sample(n):
    frame = pd.DataFrame(0.0, index=3 + 7 * np.arange(n), columns=["x_" + k for k in m.FEATURES])
    return frame.assign(
        date="2021-03-01",
        s=60000 + 1800 * np.arange(n),
        family="break",
        minutes=10,
        pts=4.0,
        side=1,
        x_atr=2.0,
        x_strength=5.0,
        x_approach_age=60,
        x_approach_speed=2.0,
        x_touch_age=60,
        x_extension=0.75,
        x_band=0.5,
    )


def pair(x, difference, common=0):
    d = np.asarray(difference)
    return pd.DataFrame(dict(long=common + d, short=common - d), index=x.index)


@unittest.skipUnless(RESEARCH, "requires research extra")
class DirectionalDifference(unittest.TestCase):
    def test_dollar_weighted_odds_can_overturn_a_majority(self):
        x = sample(3)
        y = pair(x, [2.0, 2.0, -12.0])
        model = m.fit(x, y)
        scores = m.predict(model, x)
        self.assertTrue((scores[:, 0] < 0).all())
        np.testing.assert_array_equal(scores[:, 1], 0)
        # Constant features reduce both optimizations to one intercept.
        logit, log_size = (model[k]["coef"][0] for k in ("sign", "size"))
        p = 1 / (1 + np.exp(-logit))
        movement = 0.75 * np.exp(log_size)
        self.assertAlmostEqual((16 * p - 4) / 20 + 400 * logit, 0)
        self.assertAlmostEqual(3 * movement - 16 / 20 + 64 * log_size, 0)
        np.testing.assert_allclose(scores[:, 0], 20 * movement * (2 * p - 1))

    def test_shared_half_hour_and_time_decay(self):
        x = sample(5).assign(
            date=["2020-03-01"] * 4 + ["2021-03-01"],
            s=[60000, 60000, 60200, 62000, 60000],
            minutes=[10, 30, 10, 10, 10],
        )
        np.testing.assert_allclose(m._weights(x), [0.125, 0.125, 0.25, 0.5, 1])

    def test_optional_weights_replace_all_base_weights(self):
        x = sample(3).assign(date=["2020-03-01", "2021-03-01", "2021-03-01"])
        y = pair(x, [20, -20, -20], -5)
        default = m.fit(x, y)
        self.assertEqual(default, m.fit(x, y, weights=None))
        self.assertEqual(default, m.fit(x, y, weights=m._weights(x)))
        model = m.fit(x, y, weights=np.array([3, 1, 1]))
        self.assertTrue((m.predict(model, x)[:, 0] > 0).all())
        self.assertAlmostEqual(model["common"]["10"], -25 / 2505)
        for bad in ([1, 1, 1], np.ones((3, 1)), np.ones(2), np.ones(3, dtype=complex)):
            with self.assertRaises(ValueError):
                m.fit(x, y, weights=bad)
        for value in (0, -1, np.inf, np.nan):
            with self.assertRaises(ValueError):
                m.fit(x, y, weights=np.array([1, value, 1]))

    def test_horizons_and_common_component(self):
        x = sample(4).assign(s=[60000, 60000, 62000, 62000], minutes=[10, 30, 10, 30])
        y = pair(x, [20, -20, 20, -20], [-10, 15, -10, 15])
        model = m.fit(x, y)
        scores = m.predict(model, x)
        self.assertTrue(model["joint"])
        np.testing.assert_array_equal(np.sign(scores[:, 0]), [1, -1, 1, -1])
        np.testing.assert_allclose(scores[:, 1], [-10 / 2501, 0, -10 / 2501, 0])
        # A common gain cannot create a directional entry. Ties carry zero sign weight.
        tied = pair(x, 0, 20)
        np.testing.assert_array_equal(m.predict(m.fit(x, tied), x), 0)

    def test_pre_approach_geometry_and_past_probe_orientation(self):
        x = sample(4).assign(
            family=["break", "reject", "retest", "reject"],
            x_mem_count=[1, 1, 1, 0],
            x_mem_latest_same=[1, 1, 0, 0],
            x_mem_final=2,
            x_touch_age=[60, 60, 60, 810],
            # The first three rows all moved one ATR in the confirmed direction
            # before the approach. A rejection reverses the approach sign.
            x_ctx_es_move_900=[4.25, -0.25, 4.25, 3.0],
        )
        direction = m._inputs(x)[3]
        trend = np.tanh(1 / np.sqrt(13))
        np.testing.assert_allclose(direction["trend"], [trend, trend, trend, 0])
        np.testing.assert_allclose(direction["previous"], np.array([1, -1, -1, 0]) * np.tanh(1))
        np.testing.assert_allclose(direction["acceptance_trend"], [trend, -trend, trend, 0])

    def test_reflection_replay_and_isolation(self):
        x = sample(4).assign(side=[-1, 1, -1, 1], x_reaction_eff=[0.85, 0.5, 0.9, 0.3])
        y = pair(x, [-20, 20, -18, 14], -5)
        model = m.fit(x, y)
        self.assertFalse(model["joint"])
        self.assertEqual(model["trained_through"], "2021-03-01")
        restored = json.loads(json.dumps(model, allow_nan=False))
        scores = m.predict(restored, x)
        np.testing.assert_array_equal(np.sign(scores[:, 0]), x.side)
        mirror = m.predict(restored, x.assign(side=-x.side))
        np.testing.assert_allclose(mirror, scores * [-1, 1])
        for i in range(len(x)):
            np.testing.assert_allclose(m.predict(restored, x.iloc[[i]]), scores[[i]])
        self.assertEqual(m.predict(restored, x.iloc[:0]).shape, (0, 2))
        self.assertTrue(np.isfinite(m.predict(restored, x.assign(minutes=30))).all())

        # Neither outcomes nor a stale opening session anchor are predictors.
        dirty = x.assign(
            long=np.nan, short=np.inf, x_market_session_net=np.inf, x_market_overnight=9
        )
        self.assertEqual(m.fit(dirty, y), model)
        np.testing.assert_allclose(m.predict(model, dirty), scores)

    def test_invalid_inputs(self):
        x = sample(3)
        y = pair(x, 10)
        for bad in (x.assign(x_atr=0), x.assign(minutes=60), x.assign(side=0), x.assign(pts=-1)):
            with self.assertRaises(ValueError):
                m.fit(bad, y)
        for bad in (y.iloc[::-1], y.assign(long=np.nan), y.assign(short=np.inf)):
            with self.assertRaises(ValueError):
                m.fit(x, bad)
        with self.assertRaises(ValueError):
            m.predict(dict(version="other"), x)


if __name__ == "__main__":
    unittest.main()
