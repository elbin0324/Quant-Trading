"""Synthetic continuous-prefix and reaction tests. No market archive needed."""

import json
import unittest

import numpy as np

from . import DIRECTIONAL, UNSIGNED, build, episodes, trace


def fixture():
    dates = np.array([20190102, 20190103])
    bars = np.empty((2, 390, 5))
    bars[:] = [101.0, 101.025, 100.975, 101.0, 100]
    # Keep all three previous-day anchors distinct on the reflected path.
    bars[0, :2, 1:3] = [101.15, 100.85]
    bars[0, 2:12, 1:3] = [101.0, 101.0]
    rows = [
        [99.82, 99.85, 99.82, 99.84, 100],  # separate
        [99.84, 100.01, 99.83, 99.99, 200],  # first visit
        [99.99, 100.02, 99.97, 100.01, 100],
        [100.01, 100.01, 99.90, 99.91, 150],  # rejection
        [99.91, 99.92, 99.76, 99.79, 300],  # subsequent departure
        [99.79, 100.02, 99.78, 99.91, 50],  # second rejection
        [99.91, 100.12, 99.91, 100.10, 100],  # break
        [100.10, 100.10, 99.99, 100.09, 100],  # hold
        [100.09, 100.10, 100.0, 100.09, 100],  # further rejection
        [100.09, 100.10, 99.88, 99.90, 100],  # downward break
        [99.90, 100.18, 99.90, 100.09, 100],  # failed retest
        [99.80, 99.81, 99.79, 99.80, 100],  # gap through the level
    ]
    bars[1, : len(rows)] = rows
    good = np.ones((2, 390), bool)
    good[1, len(rows) :] = False
    levels = {"sma20": np.array([np.nan, 100.0]), "premarket_high": np.array([np.nan, 100.01])}
    return dates, bars, good, levels


class StructureTests(unittest.TestCase):
    def test_repeated_visits_roles_and_gap(self):
        dates, bars, good, levels = fixture()
        log = trace(dates, bars, good, levels=levels)
        x = log[(log["source"] == 8) & (log["day"] == 1)]
        arrival = x[x["action"] == 3]
        dep = x[x["action"] == 4]
        np.testing.assert_array_equal(arrival["t"], [1, 5, 6, 7, 8, 9, 10])
        np.testing.assert_array_equal(arrival["resolved"], np.arange(7))
        np.testing.assert_array_equal(dep["t"], [3, 5, 6, 7, 8, 9, 10])
        np.testing.assert_array_equal(dep["status"], [2, 2, 3, 4, 2, 3, 5])
        np.testing.assert_array_equal(dep["direction"], [-1, -1, 1, 1, 1, -1, 1])
        self.assertEqual(len(x[x["action"] == 5]), 1)
        self.assertEqual(x[-1]["t"], 11)
        self.assertFalse(np.any((log["action"] == 1) & (log["source"] == 11)))
        self.assertEqual(dep[0]["volume"], 450.0)
        self.assertAlmostEqual(dep[0]["low"], 99.83)
        self.assertAlmostEqual(dep[0]["high"], 100.02)
        self.assertAlmostEqual(dep[0]["adverse"], 0.02 / 0.075)
        self.assertAlmostEqual(arrival[1]["prior_move"], 0.21 / 0.075)
        self.assertTrue(0 < arrival[1]["prior_quality"] <= 1)
        self.assertEqual(len(set(x["pivot"])), 1)
        self.assertTrue(np.all(x["pivot"] == 100.0))
        f = build(dates, bars, good, levels=levels)
        self.assertEqual(f["duration"][1, 2], 2.0)
        self.assertEqual(f["prior_duration"][1, 5], 3.0)
        self.assertLess(f["memory"][1, 5], 0.0)
        self.assertGreater(f["retest"][1, 7], 0.0)
        self.assertTrue(all(np.count_nonzero(y[1, 12:]) == 0 for y in f.values()))

    def test_mirror_and_limited_signals(self):
        dates, bars, good, levels = fixture()
        f = build(dates, bars, good, levels=levels)
        bars[:, :, :4] = 200 - bars[:, :, [0, 2, 1, 3]]
        mirror = build(dates, bars, good, levels={k: 200 - v for k, v in levels.items()})
        for key in DIRECTIONAL:
            np.testing.assert_allclose(f[key][1], -mirror[key][1], atol=1e-5, err_msg=key)
        for key in UNSIGNED:
            np.testing.assert_allclose(f[key][1], mirror[key][1], atol=1e-5, err_msg=key)

    def test_no_future_access_and_interruption(self):
        dates, bars, good, levels = fixture()
        initial = build(dates, bars, good, levels=levels)
        log = trace(dates, bars, good, levels=levels)
        for t in (0, 1, 2, 3, 4, 5, 7, 10):
            random = bars.copy()
            random[1, t + 1 :, :4] += 20.0
            random[1, t + 1 :, 4] *= 300.0
            altered = build(dates, random, good, levels=levels)
            truncated = good.copy()
            truncated[1, t + 1] = False
            replay = build(dates, bars, truncated, levels=levels)
            for key in initial:
                for other in (altered, replay):
                    np.testing.assert_array_equal(initial[key][1, : t + 1], other[key][1, : t + 1])
                self.assertEqual(np.count_nonzero(replay[key][1, t + 1 :]), 0)
            events = trace(dates, bars, truncated, levels=levels)
            np.testing.assert_array_equal(events, log[(log["day"] == 0) | (log["t"] <= t)])

    def test_previous_session_is_enough(self):
        dates, bars, good, levels = fixture()
        x = build(dates, bars, good, levels=levels)
        extra = bars[0] + np.array([2, 3, 1, 2, 0])
        y = build(
            np.r_[20181231, dates],
            np.concatenate([extra[None], bars]),
            np.vstack([good[0], good]),
            levels={k: np.r_[np.nan, v] for k, v in levels.items()},
        )
        for key in x:
            np.testing.assert_array_equal(x[key][-1], y[key][-1], err_msg=key)
        corrupt = bars.copy()
        corrupt[0, 123, 2] = 85.0
        clean = build(dates, corrupt, good, levels=levels)
        corrupt[0, 123, 2] = 101.0  # Replace by the body edge, exactly the map's rule.
        expected = build(dates, corrupt, good, levels=levels)
        for key in expected:
            np.testing.assert_array_equal(expected[key][-1], clean[key][-1], err_msg=key)

    def test_validation_and_dynamic_swing(self):
        dates, bars, good, levels = fixture()
        with self.assertRaises(ValueError):
            build(dates[::-1], bars, good)
        with self.assertRaises(ValueError):
            build(dates, bars, good, levels={"sma20": [1.0, 0.0]})
        with self.assertRaises(ValueError):
            build(dates, bars, good[:, :200])
        log = trace(dates, bars, good)
        swings = log[(log["source"] == 6) & (log["day"] == 1)]
        self.assertTrue(len(swings))
        self.assertEqual(swings[0]["action"], 1)
        self.assertEqual(swings[0]["resolved"], 0)
        self.assertFalse(np.any(swings[swings["t"] == swings[0]["t"]]["action"] == 3))

    def test_historical_strength_volume_and_widths(self):
        dates, bars, good, levels = fixture()
        x = build(dates, bars, good, levels=levels)
        neutral = build(dates, bars, good, levels=levels, equal_quality=True)
        bars[1, 1:4, 4] = 2
        y = build(dates, bars, good, levels=levels)
        low = build(dates, bars, good, levels=levels, equal_quality=True)
        np.testing.assert_array_equal(x["tests"], y["tests"])
        np.testing.assert_array_equal(neutral["memory"], low["memory"])
        self.assertGreater(x["prior_quality"][1, 5], y["prior_quality"][1, 5])
        self.assertLess(x["memory"][1, 5], y["memory"][1, 5])
        self.assertEqual(neutral["fatigue"][1, 6], 0.0)
        for boundary in ("support", "resistance"):
            np.testing.assert_array_equal(x[boundary] != 0, x[boundary + "_width"] != 0)
        self.assertAlmostEqual(x["resistance_width"][1, 0], 0.0175)

    def test_interactive_history_stops_at_each_decision(self):
        dates, bars, good, levels = fixture()
        data = dict(dates=dates, bars=bars, valid=good, **levels)
        z = build(dates, bars, good, levels=levels)
        rows = {"day": [1, 1, 1, 1], "t": [5, 2, 7, 2]}
        histories = episodes(data, z, rows)
        json.dumps(histories, allow_nan=False)
        with_more, pending, late, again = histories
        self.assertEqual(pending, again)
        self.assertEqual(pending["current"]["status"], "pending")
        self.assertEqual(pending["current"]["volume"], 300)
        self.assertEqual(pending["current"]["end"], 2)
        self.assertEqual(pending["current"]["outcome"], 0)
        self.assertIsNone(pending["current"]["evidence"])
        self.assertIsNone(pending["current"]["peak_price"])
        self.assertEqual(pending["previous"], [])
        self.assertTrue(all(m["t"] <= 2 for m in pending["members"]))
        self.assertEqual(with_more["previous_count"], 1)
        self.assertEqual(with_more["previous"][0]["peak_price"], 99.79)
        self.assertAlmostEqual(
            with_more["previous"][0]["evidence"], z["prior_quality"][1, 5], places=5
        )
        self.assertEqual(late["previous_count"], 3)
        self.assertEqual(late["current"]["status"], "hold")
        self.assertEqual(len(episodes(data, z, rows, limit=1)[2]["previous"]), 1)
        bars[1, 3:, :4] += 30.0
        bars[1, 3:, 4] *= 10.0
        shocked = build(dates, bars, good, levels=levels)
        self.assertEqual(episodes(data, shocked, {"day": [1], "t": [2]})[0], pending)


if __name__ == "__main__":
    unittest.main()
