"""Independent score equations and calendar checks for the direction-only prior."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m13_prior as m
    from tools.m13_prior import annual


def sample():
    grid = pd.DataFrame(0.0, index=range(4), columns=m.FEATURES).assign(
        date=["2020-01-02", "2020-05-04", "2020-09-30", "2020-09-30"],
        trigger=[1800, 3600, 7200, 9000],
        pts=[10, 8, 20, 10],
        n_long_net=[50, -10, 0, np.nan],
        n_short_net=[-50, 30, 0, 15],
        p_local=[1, -0.5, 2, -1],
    )
    events = pd.DataFrame(0.0, index=[15, 16, 17], columns=m.FEATURES).assign(
        date="2021-04-05",
        trigger=[2701, 2701, 5000],
        p_local=[0.5, 0.5, 0.0],
        d=[1, -1, 1],
        s=[2201, 2301, 4200],
        stage=1,
        p_follow=[0.6, 0.6, 0.5],
        best_side=[1, -1, -1],
    )
    return grid, events


@unittest.skipUnless(RESEARCH, "research dependencies")
class DirectionPrior(unittest.TestCase):
    def test_ridge_equations_and_overlap_discount(self):
        grid, events = sample()
        record = m.fit(grid, year=2021)
        self.assertEqual((record["n"], record["ties"], record["unresolved"]), (2, 1, 1))
        self.assertAlmostEqual(record["weight"], 0.25 + 0.125)
        self.assertEqual((record["overlap"], record["penalty"]), (4, 625))
        self.assertEqual(len(record["features"]), 12)
        coef = dict(zip(record["features"], record["coef"], strict=True))
        b, slope = coef.pop("intercept"), coef.pop("p_local")
        self.assertTrue(all(value == 0 for value in coef.values()))
        e1 = 0.25 * (1 / (1 + np.exp(-b - slope)) - 1)
        e2 = 0.125 / (1 + np.exp(-b + slope / 2))
        self.assertAlmostEqual(e1 + e2 + 625 * b, 0, places=9)
        self.assertAlmostEqual(e1 - e2 / 2 + 625 * slope, 0, places=9)
        q = m.predict(events, json.loads(json.dumps(record, allow_nan=False)))
        self.assertTrue(q.index.equals(events.index))
        expected = 1 / (1 + np.exp(-b - slope * events.p_local))
        np.testing.assert_allclose(q.prior_long, expected)
        np.testing.assert_allclose(q.blend_long, (expected + [0.6, 0.4, 0.5]) / 2)
        np.testing.assert_array_equal(q.prior_side, [1, -1, 1])

    def test_tie_fallback_and_feature_whitelist(self):
        grid, events = sample()
        record = m.fit(grid.assign(n_long_net=0, n_short_net=0), year=2021)
        self.assertEqual(record["weight"], 0)
        q = m.predict(events, record)
        np.testing.assert_allclose(q.prior_long, 0.5)
        np.testing.assert_allclose(q.blend_long, [0.55, 0.45, 0.5])
        np.testing.assert_array_equal(q.prior_side, [1, -1, -1])
        changed = events.assign(n_long_net=1e6, v13_side=1, edge_r=np.nan, cutoff=np.inf)
        pd.testing.assert_frame_equal(q, m.predict(changed, record), check_exact=True)

    def test_annual_fit_uses_only_earlier_grid_and_preserves_shared_trigger_order(self):
        grid, events = sample()
        later = events.assign(date="2022-04-05")
        offers = pd.concat([events, later], ignore_index=True)
        inputs = offers[["date", "trigger", *m.FEATURES]].drop_duplicates().iloc[::-1]
        extra = grid.iloc[:1].assign(date="2020-10-01", n_long_net=50_000)
        result, records = annual(offers, pd.concat([grid, extra]), inputs)
        self.assertEqual(records["2021"]["input_n"], 4)
        self.assertEqual(records["2022"]["input_n"], 5)
        self.assertEqual(result.prior_long[0], result.prior_long[1])
        self.assertGreater(result.prior_long[3], result.prior_long[0])
        expected = m.predict(events, m.fit(grid, year=2021)).reset_index(drop=True)
        pd.testing.assert_frame_equal(result[expected.columns].iloc[:3], expected, check_exact=True)
        with self.assertRaises(ValueError):
            annual(offers, grid, inputs.iloc[:-1])

    def test_dates_schema_and_invalid_values(self):
        grid, events = sample()
        record = m.fit(grid, year=2021)
        for bad in (
            grid.assign(date="2020-10-01"),
            grid.assign(pts=0),
            grid.assign(n_long_net=np.inf),
            pd.concat([grid, grid]),
            grid.assign(p_local=np.nan),
        ):
            with self.assertRaises(ValueError):
                m.fit(bad, year=2021)
        for bad in (
            events.assign(date="2020-12-31"),
            events.assign(date="2022-01-01"),
            events.assign(p_follow=1.01),
            events.assign(best_side=0),
        ):
            with self.assertRaises(ValueError):
                m.predict(bad, record)
        with self.assertRaises(ValueError):
            m.predict(events, dict(record, latest=record["cutoff"]))
