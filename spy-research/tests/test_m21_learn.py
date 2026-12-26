"""Synthetic annual training, time ordering and deployment checks for V21."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m21_learn as m


def sample():
    """Memory predicts the entry side. Time to +R predicts the management delta."""
    events, paths = [], []
    for year, n in [(2020, 480), (2021, 4), (2022, 4)]:
        for i in range(n):
            repeat = int(i % 4 >= 2)
            d = 1 if i % 2 == 0 else -1
            clock = dict(date=f"{year}-01-06", s=1200 + 120 * i)
            signals = dict.fromkeys(m.DESIGNS["full"], 0.0)
            signals["e_repeat"] = repeat
            events.append(dict(**clock, d=d, r=12, **signals))
            for _, side, delay in m.ROUTES:
                # Deliberately reverse the preferred management action on the stress clock.
                elapsed = 30 if (d == 1) == (delay == 6) else 90
                touch = side == d
                state = dict.fromkeys(m.MANAGEMENT, 0.0 if touch else np.nan)
                if touch:
                    state["m_elapsed"] = elapsed
                    state["m_gain"] = 2
                gross = 125 * (6 + side * d * (2 * repeat - 1) * 12)
                net = gross - (372 if delay == 6 else 622)
                delta = (750 if elapsed == 30 else -750) if touch else 0
                paths.append(
                    dict(
                        **clock,
                        side=side,
                        delay=delay,
                        touch_s=(clock["s"] + delay + elapsed if touch else np.nan),
                        **state,
                        static_gross=gross,
                        static_net=net,
                        trail_net=net + delta,
                    )
                )
    return pd.DataFrame(events), pd.DataFrame(paths)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events, cls.paths = sample()
        cls.scores, fits = m.fit(cls.events, cls.paths)
        cls.fits = json.loads(json.dumps(fits, allow_nan=False))

    def test_same_clocks_entry_and_management_use_different_information(self):
        first = self.scores.iloc[:4]
        np.testing.assert_allclose(first.base_common, 7.5)
        np.testing.assert_allclose(first.full_common, 7.5)
        np.testing.assert_allclose(first.base_direction, 0)
        np.testing.assert_array_equal(first.base_side, 0)
        np.testing.assert_array_equal(first.full_side, [-1, 1, 1, -1])
        np.testing.assert_array_equal(first.n_long_trail, [1, 0, 1, 0])
        np.testing.assert_array_equal(first.n_short_trail, 0)
        np.testing.assert_array_equal(first.z_long_trail, 0)
        np.testing.assert_array_equal(first.z_short_trail, [0, 1, 0, 1])
        self.assertTrue(first.loc[[1, 3], "n_long_uplift"].isna().all())
        self.assertTrue(first.loc[[1, 3], "n_short_uplift"].lt(0).all())
        self.assertTrue(first.loc[[0, 2], "z_long_uplift"].lt(0).all())
        for year, n in [("2021", 480), ("2022", 484)]:
            spec = self.fits[year]
            for record in [spec["manager"], spec["full"]["direction"], spec["base"]["common"]]:
                self.assertEqual(record["n"], n)
                self.assertEqual(record["omitted"], 0)
                self.assertLess(record["latest"], year)
                self.assertEqual(len(record["trees"]), 32)
            self.assertTrue(set(spec["manager"]["features"]).isdisjoint(m.MEMORY))
            self.assertEqual(spec["manager"]["features"], [*m.BASE, "approach_side", *m.MANAGEMENT])

    def test_portable_replay_without_any_outcome_or_seed(self):
        live = self.events.loc[self.events.date.ge("2021"), m.INPUTS]
        prefix = self.paths.loc[self.paths.date.ge("2021"), m.PREFIX]
        scores = m.predict(live[::-1], prefix.sample(frac=1, random_state=4), self.fits)
        pd.testing.assert_frame_equal(self.scores, scores)
        entry = m.predict_entry(live, self.fits)
        pd.testing.assert_frame_equal(entry, scores[entry.columns])
        wider = m.predict(live.assign(r=24), prefix, self.fits)
        for key in ["base_common", "full_direction", "n_long_uplift", "z_short_uplift"]:
            np.testing.assert_allclose(wider[key], 2 * scores[key])

    def test_year_boundary_and_stress_outcomes_do_not_leak(self):
        changed = self.paths.copy()
        labels = ["static_gross", "static_net", "trail_net"]
        changed.loc[changed.delay.eq(12), labels] = [99875, 99253, -99999]
        scores, fits = m.fit(self.events, changed)
        self.assertEqual(fits, self.fits)
        pd.testing.assert_frame_equal(scores, self.scores)
        changed.loc[changed.date.ge("2021"), labels] = [99875, 99503, -99999]
        scores, fits = m.fit(self.events, changed)
        self.assertEqual(fits["2021"], self.fits["2021"])
        pd.testing.assert_frame_equal(scores.iloc[:4], self.scores.iloc[:4])
        self.assertNotEqual(fits["2022"], self.fits["2022"])

    def test_pairwise_censoring_and_no_management_history(self):
        changed = self.paths.copy()
        seed = changed.date.lt("2021") & changed.delay.eq(6)
        changed.loc[
            seed & changed.s.eq(1200) & changed.side.eq(-1), ["static_gross", "static_net"]
        ] = np.nan
        changed.loc[seed & changed.touch_s.notna(), "trail_net"] = np.nan
        scores, fits = m.fit(self.events, changed)
        self.assertEqual(fits["2021"]["base"]["common"]["n"], 479)
        self.assertEqual(fits["2021"]["full"]["direction"]["omitted"], 1)
        self.assertEqual(fits["2021"]["manager"]["n"], 0)
        self.assertEqual(fits["2021"]["manager"]["omitted"], 480)
        self.assertEqual(fits["2022"]["manager"]["n"], 4)
        self.assertEqual(len(scores), len(self.scores))
        self.assertTrue(scores.iloc[:4].filter(regex="_uplift$").isna().all().all())
        self.assertTrue(scores.iloc[:4].filter(regex="_trail$").eq(0).all().all())

    def test_keys_dates_inputs_prefixes_and_fit_provenance(self):
        for field, value in [
            ("d", 0),
            ("r", 11),
            ("s", 1.5),
            ("date", "2021-1-06"),
            (m.BASE[0], np.nan),
            (m.MEMORY[0], 5),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                row = self.events.iloc[[-1]].assign(**{field: value})
                m.predict_entry(row, self.fits)
        with self.assertRaises(ValueError):
            m.predict(self.events, self.paths.iloc[:-1], self.fits)
        p = self.paths.copy()
        p.loc[0, "touch_s"] = p.loc[0, "s"] + 600 - p.loc[0, "delay"]
        with self.assertRaises(ValueError):
            m.predict(self.events, p, self.fits)
        p.loc[0, "touch_s"] = np.nan
        with self.assertRaises(ValueError):
            m.predict(self.events, p, self.fits)
        p.loc[0, "side"] = -1
        with self.assertRaises(ValueError):
            m.predict(self.events, p, self.fits)
        fits = json.loads(json.dumps(self.fits))
        fits["2021"]["manager"]["latest"] = "2021-01-01"
        with self.assertRaises(ValueError):
            m.predict(self.events, self.paths, fits)
