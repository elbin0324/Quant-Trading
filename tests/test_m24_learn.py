"""Review-state chronology and the sign of continuation minus delayed sale."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "threadpoolctl"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m24_learn as m


def sample():
    data = []
    for year, n in [(2020, 200), (2021, 4), (2022, 4)]:
        for i, day in enumerate(pd.bdate_range(f"{year}-01-06", periods=n)):
            for delay in (6, 12):
                eligible = year == 2020 or (i != 2 and not (i == 3 and delay == 12))
                row = dict(
                    date=day.date().isoformat(),
                    s=57000,
                    delay=delay,
                    eligible=eligible,
                    **dict.fromkeys(m.FEATURES, np.nan),
                )
                row["gain"] = np.nan
                if eligible:
                    state = 1 if (i % 2 == 0) == (delay == 6) else -1
                    row.update(dict.fromkeys(m.FEATURES, 0.0))
                    row.update(direction=1, move=0.5 * state, gain=10 * state)
                data.append(row)
    return pd.DataFrame(data)


@unittest.skipUnless(RESEARCH, "research dependencies")
class Learn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = sample()
        cls.actions, fits = m.fit(cls.rows)
        cls.fits = json.loads(json.dumps(fits, allow_nan=False))

    def test_paired_sign_and_actual_delay_states(self):
        a = self.actions.iloc[:8]
        np.testing.assert_allclose(a.predicted_gain, [5, -5, -5, 5, np.nan, np.nan, -5, np.nan])
        np.testing.assert_array_equal(a.flatten, [0, 1, 1, 0, 0, 0, 1, 0])
        self.assertTrue(a.loc[~a.eligible, "prior_gain"].isna().all())
        self.assertTrue(a.loc[a.eligible, "prior_gain"].eq(0).all())
        self.assertEqual(self.fits["2021"]["n"], 200)
        self.assertEqual(self.fits["2022"]["n"], 203)
        self.assertEqual(self.fits["2021"]["coef"][m.FEATURES.index("move")], 5)

    def test_outcomes_can_change_only_later_ordinary_fits(self):
        rows = self.rows.copy()
        rows.loc[rows.delay.eq(12), "gain"] = 1e5
        actions, fits = m.fit(rows[::-1])
        pd.testing.assert_frame_equal(self.actions, actions)
        self.assertEqual(fits, self.fits)
        rows.loc[rows.date.ge("2021"), "gain"] = np.nan
        actions, fits = m.fit(rows)
        pd.testing.assert_frame_equal(actions.iloc[:8], self.actions.iloc[:8])
        self.assertEqual(fits["2021"], self.fits["2021"])
        self.assertEqual(fits["2022"]["omitted"], 3)
        self.assertEqual(len(actions), len(self.actions))

    def test_zero_value_sells_and_no_fit_holds(self):
        actions, _ = m.fit(self.rows.assign(gain=0.0))
        self.assertTrue(actions.flatten.eq(actions.eligible).all())
        actions, fits = m.fit(self.rows.assign(gain=np.nan))
        self.assertTrue(actions.flatten.eq(0).all())
        self.assertTrue(actions.predicted_gain.isna().all())
        self.assertTrue(actions.prior_gain.isna().all())
        self.assertEqual(fits["2021"]["n"], 0)
        self.assertEqual(fits["2021"]["omitted"], 200)
        self.assertTrue(m.verify(self.rows, actions, fits))

    def test_portable_without_any_exit_information(self):
        visible = self.rows.loc[self.rows.date.ge("2021"), m.INPUTS]
        self.assertTrue(m.verify(visible, self.actions[::-1], self.fits))
        with self.assertRaises(ValueError):
            m.verify(visible, self.actions.assign(flatten=0), self.fits)
        with self.assertRaises(ValueError):
            m.predict(visible.iloc[:-1], self.fits)
        with self.assertRaises(ValueError):
            m.predict(visible.assign(move=np.nan), self.fits)
        with self.assertRaises(ValueError):
            m.predict(visible.assign(eligible=False), self.fits)
        changed = json.loads(json.dumps(self.fits))
        changed["2021"]["latest"] = "2021-01-06"
        with self.assertRaises(ValueError):
            m.predict(visible, changed)

    def test_outside_age_range_and_refit_on_all_opportunities(self):
        rows = self.rows.copy()
        ok = rows.eligible
        # Only elapsed time varies in ordinary training. All stress reviews
        # occur below the entire earlier range, so omission changes decisions.
        rows.loc[ok, "move"] = 0
        rows.loc[ok, "age"] = (54 + np.sign(rows.gain[ok])) / 60
        rows.loc[ok & rows.delay.eq(12), "age"] = 48 / 60
        rows["gain"] += 3.75
        rows["flat_net"] = np.where(rows.delay.eq(6), -372, -622)
        rows["hold_net"] = rows.flat_net + 100 * rows.gain.fillna(0)
        actions, fits = m.fit(rows)
        before = actions.copy()
        report = m.support(rows[::-1], actions, fits)
        pd.testing.assert_frame_equal(before, actions)
        json.dumps(report, allow_nan=False)
        ordinary, stress = (report["overall"][k] for k in ("6", "12"))
        self.assertEqual(ordinary["features"]["age"], 0)
        self.assertEqual(stress["age_below"], 4)
        self.assertEqual(stress["age_sign_changes"], 4)
        self.assertEqual(stress["without_age"]["changed"], 4)
        self.assertEqual(stress["without_age"]["flatten"], 0)
        self.assertEqual(stress["n"], 4)
        self.assertEqual(stress["opportunities"], 8)
        self.assertAlmostEqual(stress["frozen"]["net_per_opportunity"], -6.22)
        self.assertAlmostEqual(stress["without_age"]["net_per_opportunity"], -6.22 + 3.75 / 2)
        self.assertAlmostEqual(report["annual"]["2021"]["training"]["age_sd_seconds"], 1)
        with self.assertRaises(ValueError):
            m.support(rows[rows.date.ge("2021")], actions, fits)

    def test_unknowns_suppress_full_list_monetary_claim(self):
        rows = self.rows.assign(gain=np.nan, hold_net=np.nan, flat_net=np.nan)
        actions, fits = m.fit(rows)
        report = m.support(rows, actions, fits)
        json.dumps(report, allow_nan=False)
        ordinary = report["overall"]["6"]
        self.assertEqual(ordinary["fitted"], 0)
        self.assertEqual(ordinary["missing"], 8)
        self.assertIsNone(ordinary["age_z"])
        self.assertIsNone(ordinary["frozen"]["net_per_opportunity"])
        self.assertIsNone(ordinary["without_age"]["gain_vs_hold"])
