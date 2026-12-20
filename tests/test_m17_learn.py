"""V17 mirrored labels, fold boundaries, public scoring and exact fallback."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m17_learn as m


def example():
    samples = []
    for year in [2020, 2021, 2025]:
        for i, s in enumerate([3600, 59400, 61200, 63000, 64800, 66600, 68400]):
            x = (i - 1.5) / 2
            samples.append(
                dict(
                    date=f"{year}-01-04",
                    s=s,
                    cash=int(i > 0),
                    pts=8.0,
                    **{k: x / (j + 1) for j, k in enumerate(m.ES)},
                )
            )
    clock = pd.DataFrame(samples)
    breadth = clock.loc[clock.cash.eq(1), m.ID].copy()
    breadth["c_ok"] = breadth.s.ne(61200).astype(int)
    for key in m.ETF:
        breadth[key] = breadth.c_ok * 2.0
    paths = clock[m.ID].assign(
        n_long_gross=50.0, n_short_gross=-10.0, n_long_reason="time", n_short_reason="stop"
    )
    paths.loc[paths.s.eq(63000), ["n_long_reason", "n_long_gross"]] = ["unresolved", np.nan]
    paths.loc[
        paths.s.eq(64800), ["n_long_reason", "n_short_reason", "n_long_gross", "n_short_gross"]
    ] = ["cancel", "cancel", 0.0, 0.0]
    return clock, breadth, paths


@unittest.skipUnless(RESEARCH, "research dependencies")
class FixedClock(unittest.TestCase):
    def test_priced_subset_and_augmented_regression(self):
        clock, breadth, paths = example()
        scores, fits = m.forecasts(clock, breadth, paths)
        self.assertEqual(len(scores), 14)
        json.dumps(fits, allow_nan=False)
        first = fits["2021"]
        self.assertEqual((first["all"]["n"], first["es"]["n"], first["breadth"]["n"]), (5, 4, 4))
        model = first["breadth"]
        x = m.inputs(clock, breadth).loc[[1, 2, 5, 6], model["terms"]].to_numpy(float)
        mean = abs(x).mean(axis=0)
        np.testing.assert_allclose(model["common_center"], mean)
        for name, design, response in [
            ("common", np.column_stack((np.ones(len(x)), abs(x) - mean)), 0.5),
            ("direction", x, 0.75),
        ]:
            n = design.shape[1]
            beta = np.linalg.lstsq(
                np.vstack((design, 40 * np.eye(n))),
                np.r_[np.full(len(x), response), np.zeros(n)],
                rcond=None,
            )[0]
            np.testing.assert_allclose(model[name + "_coef"], beta, atol=1e-12)
        self.assertEqual(fits["2025"]["es"]["n"], 8)

    def test_fallback_and_cash_scope(self):
        clock, breadth, paths = example()
        scores, fits = m.forecasts(clock, breadth, paths)
        noncash = scores.s.eq(3600)
        self.assertTrue(scores.loc[noncash, "breadth_common"].isna().all())
        self.assertTrue(scores.loc[noncash, "es_side"].eq(0).all())
        self.assertTrue(scores.all_direction.notna().all())
        for k in ["direction", "common", "side"]:
            same = scores.s.eq(61200)
            self.assertTrue(scores.loc[same, "es_" + k].equals(scores.loc[same, "breadth_" + k]))
        self.assertFalse(
            scores.loc[~noncash, "es_direction"].equals(scores.loc[~noncash, "breadth_direction"])
        )
        held = m.predict(clock[clock.date.ge("2025")], breadth, fits["2025"])
        pd.testing.assert_frame_equal(held, scores.tail(7).reset_index(drop=True))

    def test_price_sign_reflection(self):
        clock, breadth, paths = example()
        _, fits = m.forecasts(clock, breadth, paths)
        clock = clock.loc[clock.date.ge("2025")].copy()
        fit = json.loads(json.dumps(fits["2025"]))
        for f in fit.values():
            f["direction_coef"] = [c * 500 for c in f["direction_coef"]]
        first = m.predict(clock, breadth, fit)
        clock[list(m.ES)] *= -1
        breadth[list(m.ETF)] *= -1
        reflected = m.predict(clock, breadth, fit)
        self.assertTrue(first.all_side.ne(0).any())
        for name in m.DESIGNS:
            for k, sign in [("common", 1), ("direction", -1), ("side", -1)]:
                field = name + "_" + k
                np.testing.assert_allclose(first[field], sign * reflected[field], equal_nan=True)

    def test_no_live_labels_or_stress_inputs(self):
        clock, breadth, paths = example()
        _, original = m.forecasts(clock, breadth, paths)
        paths.loc[
            paths.date.str.startswith("2021") & paths.n_long_reason.eq("time"), "n_long_gross"
        ] = -500.0
        paths["z_long_gross"] = 1e6
        _, changed = m.forecasts(clock, breadth, paths)
        self.assertEqual(original["2021"], changed["2021"])
        self.assertNotEqual(original["2025"], changed["2025"])
        with self.assertRaises(ValueError):
            m.predict(clock, breadth, original["2025"])

    def test_threshold_ties_and_corrupt_input(self):
        np.testing.assert_array_equal(m.decision([0, 5, 1, -1], [3.72, 0, -3, 4]), [0, 0, -1, 0])
        clock, breadth, paths = example()
        with self.assertRaises(ValueError):
            m.inputs(clock, breadth.iloc[:-1])
        with self.assertRaises(ValueError):
            m.inputs(clock, breadth.assign(c_ok=0))
        with self.assertRaises(ValueError):
            m.forecasts(clock, breadth, paths.iloc[:-1])
        with self.assertRaises(ValueError):
            m.inputs(clock.assign(pts=4.1), breadth)
