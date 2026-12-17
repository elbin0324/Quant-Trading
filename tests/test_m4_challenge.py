"""Synthetic walk-forward and accounting checks for the conditional payoff model."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m4_challenge as m


def action(day, gross=25.0, *, s=55800, cost=3.72, **fields):
    return (
        dict(
            date=day,
            s=s,
            plan="clock",
            family="reject",
            mark=4000.0,
            target=None,
            risk_pts=5.0,
            horizon=3600,
            x_side=1,
            x_atr=1.5,
            x_move_15=1.0,
            x_vol_relative=1.0,
            x_mem_count=2,
            x_penetration=0.75,
            cost=cost,
            gross=gross,
            net=None if gross is None else gross - cost,
        )
        | fields
    )


JAN = "2021-01-01"
JUL = "2021-07-01"


@unittest.skipUnless(RESEARCH, "requires research extra")
class ConditionalPayoffs(unittest.TestCase):
    def test_chronology_unresolved_and_json_replay_without_labels(self):
        panel = pd.DataFrame(
            [
                action("2020-11-01"),
                action("2020-12-01", None, cost=None),
                action(JAN, -25),
                action("2021-05-01", None, cost=None),
                action(JUL, None, cost=None),
            ],
            index=[20, 15, 40, 40, 5],
        )
        models = {}
        batch = m.predict(panel, [JAN, JUL], models)
        self.assertTrue(batch.index.equals(panel.index))
        self.assertTrue(batch.score.iloc[:2].isna().all())
        self.assertTrue(np.isfinite(batch.score.iloc[2:]).all())
        self.assertEqual(models[JAN]["trained_through"], "2020-11-01")
        self.assertEqual(models[JAN]["n_train"], 1)
        self.assertEqual(models[JUL]["n_train"], 2)
        saved = json.loads(json.dumps(models[JAN], allow_nan=False))
        unlabeled = panel.iloc[2:4].drop(columns=["date", "gross", "cost", "net"])
        pd.testing.assert_frame_equal(m.score_many(saved, unlabeled), batch.iloc[2:4])
        pd.testing.assert_frame_equal(m.score_many(saved, unlabeled.iloc[:1]), batch.iloc[2:3])

        poisoned = panel.copy()
        poisoned.loc[panel.date >= JAN, ["gross", "net"]] = [250, 246.28]
        later = {}
        changed = m.predict(poisoned, [JAN, JUL], later)
        self.assertEqual(models[JAN], later[JAN])
        pd.testing.assert_frame_equal(batch.iloc[:4], changed.iloc[:4])
        self.assertGreater(changed.score.iloc[-1], batch.score.iloc[-1])

    def test_one_observation_enters_each_path_only_once_and_at_half_life(self):
        models = {}
        sample = pd.DataFrame([action("2020-01-02"), action(JAN)])
        m.predict(sample, [JAN], models)
        result = m.components(models[JAN], sample.iloc[1:]).iloc[0]
        self.assertAlmostEqual(result.p_gain, (32 + 0.5) / (64 + 0.5))
        self.assertAlmostEqual(result.gain_usd, 25)
        self.assertAlmostEqual(result.score, 25 * 0.5 / 64.5 - m.COST)
        new = sample.iloc[1:].assign(plan="unseen")
        self.assertEqual(m.score_many(models[JAN], new).score.iloc[0], -m.COST)

    def test_simultaneous_dense_and_repeated_labels(self):
        rows = [action("2020-01-02", s=t) for t in [30, 30, 120, *range(1800, 36000, 1800)]]
        rows.insert(2, action("2020-01-02", s=30, plan="structure", target=4010))
        weights = m._weights(pd.DataFrame(rows), JAN)
        self.assertAlmostEqual(sum(weights), (12 + 1) * 0.5)
        np.testing.assert_allclose(weights[:5], [0.075, 0.075, 0.5, 0.15, 0.3])

    def test_frequent_small_gains_can_still_lose_and_gap_loss_survives(self):
        # Ten equal-time windows per day. Seven wins, a large loss, a flat
        # fill and a canceled entry. The score must include the full loss.
        rows = []
        for day in pd.date_range("2020-08-01", periods=100).strftime("%Y-%m-%d"):
            for i, gross in enumerate([1.25] * 7 + [-250.0, 0.0, 0.0]):
                rows.append(action(day, gross, s=1800 * i, cost=0 if i == 9 else 3.72))
        history = pd.DataFrame(rows)
        models = {}
        m.predict(history, [JAN], models)
        future = pd.DataFrame([action(JAN, s=1000), action(JAN, s=3000)])
        forecast = m.components(models[JAN], future)
        np.testing.assert_allclose(forecast.iloc[:, :4].sum(axis=1), 1.0)
        self.assertTrue((forecast.p_gain > 0.5).all())
        self.assertTrue((forecast.p_cancel > 0).all())
        self.assertTrue((forecast.p_flat > 0).all())
        self.assertTrue((forecast.loss_usd > 125).all())
        self.assertTrue((forecast.score < 0).all())
        actual = forecast.p_gain * forecast.gain_usd - forecast.p_loss * forecast.loss_usd
        np.testing.assert_allclose(forecast.score, actual - (1 - forecast.p_cancel) * m.COST)

    def test_opposite_open_and_midday_signs_do_not_average_away(self):
        rows = []
        for day in pd.date_range("2020-01-01", "2020-12-31").strftime("%Y-%m-%d"):
            rows.extend([action(day), action(day, -25, s=68400)])
        rows.extend([action(JAN), action(JAN, s=68400)])
        scores = m.predict(pd.DataFrame(rows), [JAN]).score
        self.assertGreater(scores.iloc[-2], 0)
        self.assertLess(scores.iloc[-1], -m.COST)

    def test_exit_geometry_and_missing_measurements(self):
        rows = [
            action(JAN, x_atr=2.0),
            action(JAN, s=80000, x_atr=2.0, x_vol_relative=0, x_mem_count=0),
            action(JAN, plan="structure", target=4010),
            action(JAN, plan="structure", target=3990, x_side=-1),
        ]
        bins = m._bins(pd.DataFrame(rows))
        self.assertEqual(bins.geometry.tolist(), [2, 0, 6, 6])
        self.assertEqual(bins.volume.tolist()[:2], [1, 0])
        self.assertEqual(bins.visits.tolist()[:2], [2, 0])

    def test_empty_history_and_validation(self):
        panel = pd.DataFrame([action("2020-02-01", None), action(JAN)])
        self.assertEqual(m.predict(panel, [JAN]).score.iloc[-1], -m.COST)
        with self.assertRaises(ValueError):
            m.predict(panel.iloc[::-1], [JAN])
        with self.assertRaises(ValueError):
            m.predict(panel, [JUL, JAN])
        with self.assertRaises(ValueError):
            m.predict(panel.assign(x_atr=0), [JAN])
        with self.assertRaises(ValueError):
            m.predict(panel.assign(cost=0), [JUL])


if __name__ == "__main__":
    unittest.main()
