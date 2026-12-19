"""Known-answer tests for annual direction and contingent recheck learning."""

import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m12_learn as m


def sample(n=1):
    """One represented session per month. Flat now, favorable long later."""
    dates = pd.date_range("2020-01-01", periods=24, freq="MS").strftime("%Y-%m-%d")
    stage = np.tile([0, 1], 24 * n)
    return pd.DataFrame(
        dict(
            date=dates.repeat(2 * n),
            s=np.tile(np.arange(n).repeat(2), 24),
            stage=stage,
            d=1,
            atr=2.5,
            pts=5.0,
            g_rule=0.0,
            x_clock_cash=1,
            x_peer_gap=1.0,
            n_long_net=50.0 * stage - m.COST,
            n_short_net=-20.0 * stage - m.COST,
        ),
        index=19 + np.arange(len(stage)) * 3,
    )


def shrink(days):
    # One session per month, even number of months, constant features.
    return (days / (days + 30) + (days / 2) / (days / 2 + 10)) / 2


@unittest.skipUnless(RESEARCH, "research dependencies")
class SwingEntry(unittest.TestCase):
    def test_known_annual_and_seed_payoffs(self):
        p = sample()
        q, audit = m.fit_predict(p)
        self.assertTrue(q.index.equals(p.index))
        self.assertFalse(q.iloc[:12].train_n.any())
        self.assertTrue(q.iloc[:12].p_long.isna().all())
        self.assertFalse(q.iloc[:24].v12_side.any())
        seed = q.iloc[13:24:2]
        self.assertTrue((seed.train_n == 6).all())
        np.testing.assert_allclose(seed.p_long, 50 * shrink(6) - m.COST)
        self.assertTrue((seed.trade_side == 1).all())
        now, later = q.iloc[24::2], q.iloc[25::2]
        self.assertTrue((now.train_n == 12).all() and (now.wait_n == 6).all())
        self.assertTrue(now.wait.all())
        self.assertFalse(now.trade_side.any() or now.v12_side.any())
        np.testing.assert_allclose(now.p_long, -m.COST)
        np.testing.assert_allclose(now.p_wait, (50 - m.COST) * shrink(6))
        self.assertTrue((later.v12_side == 1).all())
        np.testing.assert_allclose(later.p_long, 50 * shrink(12) - m.COST)
        self.assertTrue(later.p_wait.isna().all())
        self.assertFalse(later.wait_n.any())
        for fit in json.loads(json.dumps(audit, allow_nan=False))["fits"]:
            self.assertLess(fit["latest"], fit["cutoff"])
            self.assertEqual(fit["months"], fit["days"])

    def test_historical_wait_is_frozen_action_not_hindsight(self):
        p = sample()
        second = (p.date >= "2020-07") & (p.date < "2021") & (p.stage == 1)
        # Earlier forecasts choose long, even though short pays much more.
        p.loc[second, m.OUTCOMES] = [-20 - m.COST, 100 - m.COST]
        q, _ = m.fit_predict(p)
        self.assertTrue(q.loc[second, "trade_side"].eq(1).all())
        self.assertTrue(q.iloc[25::2].trade_side.eq(-1).all())
        np.testing.assert_allclose(q.iloc[24::2].p_wait, (-20 - m.COST) * shrink(6))
        self.assertFalse(q.wait.any() or q.v12_side.any())

    def test_prediction_never_requires_a_later_row_or_test_outcome(self):
        p = sample()
        live = p.date >= "2021"
        a, _ = m.fit_predict(p)
        p.loc[live, m.OUTCOMES] = np.nan
        p = p.loc[~(live & (p.stage == 1))]
        b, _ = m.fit_predict(p)
        pd.testing.assert_frame_equal(a.loc[p.index], b, check_exact=True)
        self.assertTrue(b.iloc[24:].wait.all())
        self.assertFalse(b.v12_side.any())

    def test_cancellation_expiry_and_selected_unresolved(self):
        p = sample(4)
        second = (p.date >= "2020-07") & (p.date < "2021") & (p.stage == 1)
        p.loc[second & (p.s == 0), m.OUTCOMES] = 0.0
        p.loc[second & (p.s == 1), "n_long_net"] = np.nan
        p.loc[second & (p.s == 2), "n_short_net"] = np.nan
        p = p.loc[~(second & (p.s == 3))]
        q, _ = m.fit_predict(p)
        now = q.loc[(p.date >= "2021") & (p.stage == 0)]
        later = q.loc[(p.date >= "2021") & (p.stage == 1)]
        # All parents contribute now. Rechecks need a complete pair. Waiting
        # excludes just the unknown selected outcome and includes expired checks.
        self.assertTrue(now.train_n.eq(48).all())
        self.assertTrue(later.train_n.eq(30).all())
        self.assertTrue(now.wait_n.eq(18).all())
        np.testing.assert_allclose(now.p_wait, (50 - m.COST) * shrink(6) / 3)

    def test_cap_applies_in_training_to_actions_and_continuation(self):
        p = sample()
        p.loc[p.stage == 1, m.OUTCOMES] = [1e5, -1e6]
        q, _ = m.fit_predict(p)
        np.testing.assert_allclose(q.iloc[25::2].p_long, 100 * shrink(12) - m.COST)
        np.testing.assert_allclose(q.iloc[25::2].p_short, -100 * shrink(12) - m.COST)
        np.testing.assert_allclose(q.iloc[24::2].p_wait, (100 - m.COST) * shrink(6))
        self.assertEqual(p.iloc[1].n_long_net, 1e5)

    def test_extra_tape_cannot_change_any_training_label(self):
        p = sample()
        p["placebo_level_near"] = np.nan
        p["z_long_net"] = 1e20
        a, _ = m.fit_predict(p)
        # Repeated keys and indices across tapes must not cross-link decisions.
        extra = p.drop(columns=m.OUTCOMES)
        q, audit = m.fit_predict(p, extra=extra)
        for result in (q.iloc[: len(p)], q.iloc[len(p) :]):
            pd.testing.assert_frame_equal(a, result, check_exact=True)
        for fit in audit["fits"]:
            self.assertEqual(fit["scored"], fit["extra_scored"] * 2)
        self.assertEqual(
            audit["features"]["full"], ["d", "atr", "g_rule", "x_clock_cash", "x_peer_gap"]
        )

    def test_oriented_sides_and_geometry_control(self):
        p = sample(8)
        p["d"] = np.where(p.s % 2 == 0, -1, 1)
        p["x_peer_gap"] = np.where(p.s < 4, 1, -1)
        side = p.d * p.x_peer_gap
        p["n_long_net"] = 50 * side - m.COST
        p["n_short_net"] = -50 * side - m.COST
        q, _ = m.fit_predict(p)
        live = p.date >= "2021"
        np.testing.assert_array_equal(q.loc[live, "trade_side"], side[live])
        self.assertFalse(q.geom_trade.any())
        expected = np.array([1, -1, -1, 0])
        best, trade = m._sides(
            np.array([[0.0, 0.0], [1.0, 1.0], [-1.0, 0.0], [np.nan, np.nan]]),
            np.array([1, -1, 1, -1]),
        )
        np.testing.assert_array_equal(best, expected)
        np.testing.assert_array_equal(trade, [0, -1, 0, 0])

    def test_month_separation_and_equal_weight_per_pair(self):
        p = sample(3)
        p = p.loc[(p.s == 0) | (p.date < "2020-04")]
        checks = []

        def split(x, y, w, grow, seed, test):
            checks.append(len(x))
            self.assertEqual(np.ptp(w), 0)
            # First three months each have three examples. Others have one.
            if len(x) > 6:
                self.assertEqual(w.sum().round(8), len(x) - 6)
                for i in (0, 3, 6):
                    self.assertTrue((grow[i : i + 3] == grow[i]).all())
            return np.zeros((len(test), y.shape[1]))

        with patch.object(m, "_tree", side_effect=split):
            m.fit_predict(p)
        self.assertEqual(len(checks), 5 * m.TREES)

    def test_invalid_keys_and_inputs(self):
        p = sample()
        for invalid in (
            p.iloc[1:],
            pd.concat([p, p.iloc[:1]]),
            p.assign(g_rule=np.nan),
            p.assign(pts=0),
            p.assign(d=0),
            p.assign(n_short_net=np.inf),
            p.assign(stage=2),
        ):
            with self.assertRaises(ValueError):
                m.fit_predict(invalid)

    def test_threaded_trees_equal_sequential_predictions(self):
        rng = np.random.default_rng(190)
        x = rng.normal(size=(1200, 10))
        y = rng.normal(size=(1200, 2))
        args = (x, y, np.full(len(x), 0.1), np.arange(len(x)) // 100, x[:120])
        np.testing.assert_array_equal(m._forest(*args, workers=1), m._forest(*args, workers=3))
