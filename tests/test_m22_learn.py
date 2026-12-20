"""Causal raw-dollar targets and coordinate conversions at either horizon."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m22_learn as m
    from tests.test_m21_learn import sample as clocks


def sample():
    """Absolute market drift with equally many up and down approaches."""
    events, paths = clocks()
    events["e_repeat"] = 0.0
    events = events.assign(**dict.fromkeys(m.FEATURES, 0.0))
    events["a_d"] = events["a_level_d"] = events["d"]
    paths["trail_gross"] = np.where(paths.side.eq(1), 1250, -750)
    return events, paths


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events, cls.paths = sample()
        cls.scores, fits = m.fit(cls.events, cls.paths)
        cls.fits = json.loads(json.dumps(fits, allow_nan=False))

    def test_market_direction_and_raw_dollar_scale(self):
        scores = self.scores
        d = self.events.loc[self.events.date.ge("2021"), "d"].to_numpy()
        np.testing.assert_allclose(scores.base_common, 2.5)
        np.testing.assert_allclose(scores.base_direction, 0)
        np.testing.assert_array_equal(scores.base_side, 0)
        np.testing.assert_allclose(scores.full_common, 2.5)
        np.testing.assert_allclose(scores.full_direction, 10 * d)
        np.testing.assert_array_equal(scores.full_side, 1)
        self.assertTrue(scores.filter(regex="_trail$").eq(1).all().all())
        live = self.events.loc[self.events.date.ge("2021"), m.INPUTS]
        # No ex-post multiplication by the stop. Keep all actual predictors fixed.
        pd.testing.assert_frame_equal(scores, m.predict(live[::-1].assign(r=64), self.fits))
        annual = self.fits["2021"]
        self.assertEqual(annual["full"]["long"]["features"], [*m.CORE, *m.FEATURES])
        self.assertEqual(annual["base"]["fade"]["features"], m.CORE)
        self.assertEqual(annual["full"]["long"]["latest"], "2020-01-06")
        self.assertEqual(len(annual["base"]["follow"]["trees"]), 32)

    def test_follow_and_fade_orientation(self):
        paths = self.paths.merge(self.events[[*m.ID, "d"]], on=m.ID, validate="m:1")
        paths["trail_gross"] = np.where(paths.side.eq(paths.d), -750, 1250)
        scores, _ = m.fit(self.events, paths[::-1])
        d = self.events.loc[self.events.date.ge("2021"), "d"].to_numpy()
        np.testing.assert_allclose(scores.base_direction, -10)
        np.testing.assert_array_equal(scores.base_side, -d)
        np.testing.assert_array_equal(scores.full_side, -d)

    def test_balanced_sign_interaction_can_be_invisible_to_market_trees(self):
        # Given a repeat, following earns $12.50. Otherwise fading does.
        # Each raw market side averages zero conditional on either sign or
        # repeat alone. There are 360 training observations in every cell.
        e = self.events[self.events.date.lt("2022")].copy()
        e["e_repeat"] = (e.index % 4 >= 2).astype(int)
        p = self.paths[m.KEY].merge(e[[*m.ID, "d", "e_repeat"]], on=m.ID)
        p["trail_gross"] = 1250 * p.side * p.d * (2 * p.e_repeat - 1)

        def triple_seed(x):
            h = x[x.date.lt("2021")]
            return pd.concat(
                [h, h.assign(s=h.s + 1), h.assign(s=h.s + 2), x[x.date.ge("2021")]],
                ignore_index=True,
            )

        scores, fits = m.fit(triple_seed(e), triple_seed(p))
        np.testing.assert_array_equal(scores.base_side, [-1, 1, 1, -1])
        np.testing.assert_array_equal(scores.full_side, 0)
        for record in fits["2021"]["full"].values():
            self.assertEqual(record["n"], 1440)
            self.assertTrue(all(len(tree) == 1 for tree in record["trees"]))

    def test_no_stress_static_timing_or_current_year_leakage(self):
        p = self.paths[[*m.KEY, "trail_gross"]].copy()
        p.loc[p.delay.eq(12), "trail_gross"] = 1000000
        scores, fits = m.fit(self.events[::-1], p)
        self.assertEqual(fits, self.fits)
        pd.testing.assert_frame_equal(self.scores, scores)
        p.loc[p.date.ge("2021"), "trail_gross"] = -10000
        scores, fits = m.fit(self.events, p)
        self.assertEqual(fits["2021"], self.fits["2021"])
        pd.testing.assert_frame_equal(scores.iloc[:4], self.scores.iloc[:4])
        self.assertNotEqual(fits["2022"], self.fits["2022"])

    def test_missing_side_removes_both_training_targets_only(self):
        p = self.paths.copy()
        p.loc[(p.s == 1200) & (p.delay == 6) & (p.side == 1), "trail_gross"] = np.nan
        scores, fits = m.fit(self.events, p)
        self.assertEqual(len(scores), len(self.scores))
        for name, keys in m.TARGETS.items():
            for key in keys:
                self.assertEqual(fits["2021"][name][key]["n"], 479)
                self.assertEqual(fits["2022"][name][key]["omitted"], 2)

    def test_reject_misaligned_or_noncausal_inputs(self):
        e, p = self.events, self.paths
        for change in (
            dict(a_d=-e.d),
            dict(level_d=-e.a_level_d),
            dict(a_level_d=0),
            dict(a_value=np.nan),
        ):
            with self.assertRaises(ValueError):
                m.predict(e.assign(**change), self.fits)
        with self.assertRaises(ValueError):
            m.fit(e, p.iloc[1:])
        with self.assertRaises(ValueError):
            m.fit(e, p.assign(trail_gross=126))
        copied = json.loads(json.dumps(self.fits))
        copied["2021"]["full"]["short"]["latest"] = "2021-03-05"
        with self.assertRaises(ValueError):
            m.predict(e, copied)
