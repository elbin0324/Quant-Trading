"""Exercise the Model 9 probability, magnitude and paired exit calculations."""

import json
import unittest
from importlib.util import find_spec
from statistics import NormalDist

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m9_learn as m


def panel(n):
    a = pd.DataFrame(
        dict(
            date=pd.date_range("2024-01-01", periods=n).strftime("%Y-%m-%d"),
            trigger=56000,
            family="break",
            plan="break",
            side=1,
            d=1,
            z_pts=10,
            z_minutes=90,
            z_recent=1,
            atr=1.65,
            struct_pts=6,
            struct_capped=False,
        ),
        index=np.arange(n) + 100,
    )
    for k in (
        "m_es300 m_es1800 m_gap1800 m_flow300 x_market_clock_vol x_strength x_mem_count "
        "x_mem_recovery_rate x_approach_eff r_move r_move_15 r_efficiency r_candle_close "
        "r_pressure r_hold_seconds r_recoil r_through r_seconds r_band_time r_returns "
        "r_parent_age r_parent_excursion"
    ).split():
        a[k] = 0.0
    return a


def paths(a, gross=0.0):
    b = pd.DataFrame(dict(gross=gross, reason="time", entry_s=56006), index=a.index)
    return {k: b.copy() for k in m.EXITS}


@unittest.skipUnless(RESEARCH, "research dependencies")
class Payoffs(unittest.TestCase):
    def test_constant_features_match_weighted_dollars_including_flat_and_gap(self):
        a = panel(7).assign(z_recent=[1, 4, 9, 1, 4, 1, 1])
        y = np.array([50.0, -25, 0, -200, 30, 0, 900])
        outcomes = paths(a, y)
        for b in outcomes.values():
            b.loc[103, "reason"] = "gap"
            b.loc[105, ["reason", "entry_s"]] = ["cancel", np.nan]
        outcomes["trail"].loc[106, ["gross", "reason"]] = [np.nan, "unresolved"]
        model = m.fit(a, outcomes)
        self.assertEqual(
            [model[k] for k in ("input_n", "n", "cancelled", "unresolved")], [7, 5, 1, 1]
        )
        self.assertEqual(model["models"]["base"]["loss"]["n"], 3)
        b = m.predict(model, panel(1).assign(date="2024-10-01")).iloc[0]
        y = y[:5]
        w = np.exp2(np.arange(5) / 730) / np.array([1, 2, 3, 1, 2])
        good = y > 0
        self.assertAlmostEqual(b.p_base, w[good].sum() / w.sum())
        self.assertAlmostEqual(b.win_base, np.average(y[good], weights=w[good]))
        self.assertAlmostEqual(b.loss_base, np.average(-y[~good], weights=w[~good]))
        self.assertAlmostEqual(b.ev_base, np.average(y, weights=w))
        self.assertAlmostEqual(b.score_simple, b.ev_base)
        self.assertEqual((b.gain_base, b.gain_simple), (0, 0))

    def test_orientation_and_family_slopes_on_original_and_failed_watches(self):
        a = panel(6).assign(
            plan=["sweep", "reject", "fail_reject", "break", "reject", "retest"],
            family=["rejection", "rejection", "fail_reject", "break", "fail_break", "retest"],
            d=[1, -1, 1, -1, 1, 1],
            side=[-1, 1, 1, -1, -1, 1],
            r_move=1,
            r_recoil=2,
            r_through=3,
            r_parent_excursion=[0, 0, 2, 0, 1, 3],
            m_es1800=1,
        )
        m._check(a)
        raw = m._fields(a, True)
        np.testing.assert_array_equal(raw.trend30, a.side)
        np.testing.assert_array_equal(raw.move, a.side * a.d)
        np.testing.assert_array_equal(raw.adverse, [3, 3, 2, 2, 3, 2])
        np.testing.assert_array_equal(raw.parent_move, [0, 0, -2, 0, -1, 3])
        spec, x = m._design(a, True, weights=np.ones(6))
        z = pd.DataFrame(x, columns=spec["terms"], index=a.index)
        for family in m.FAMILIES:
            np.testing.assert_array_equal(z[family + "_trend30"], z.trend30 * a.family.eq(family))
        self.assertNotIn("move", m._fields(a, False))

    def test_ridge_first_order_conditions_and_free_intercept(self):
        x = np.column_stack([np.ones(6), [-1, 0, 1, 2, -3, 0]])
        w = np.arange(1, 7, dtype=float)
        w /= w.sum()
        for binary in (True, False):
            y = np.array([0, 1, 1, 1, 0, 0] if binary else [0.5, 0, 1, 6, 0, 0.2])
            spec = m._estimate(x, y, w, binary)
            eta = x @ spec["coef"]
            mu = 1 / (1 + np.exp(-eta)) if binary else np.exp(eta)
            slope = spec["coef"][1]
            self.assertGreater(slope, 0)
            penalty = 0.5 * (w @ y) * (1 - w @ y if binary else 1)
            expected = [0, -penalty * slope]
            np.testing.assert_allclose(x.T @ (w * (mu - y)), expected, atol=1e-10)

    def test_paired_error_clusters_by_session_even_with_repeated_rows(self):
        d = np.arange(20) / 20
        weights = np.arange(1, 21)
        dates = np.arange(20)
        a = m._paired(d, weights, dates)
        b = m._paired(d.repeat(15), weights.repeat(15), dates.repeat(15))
        mean = np.average(d, weights=weights)
        se = np.sqrt(20 / 19 * np.sum((weights * (d - mean)) ** 2)) / weights.sum()
        effective = weights.sum() ** 2 / np.sum(weights**2)
        z = NormalDist().inv_cdf(1 - 0.05 / 35)
        for result in (a, b):
            self.assertAlmostEqual(result["se"], se)
            self.assertAlmostEqual(result["effective_days"], effective)
            self.assertAlmostEqual(result["gain"], effective / (effective + 60) * (mean - z * se))
        for n in (0, 1, 19):
            self.assertEqual(m._paired(d[:n], weights[:n], dates[:n])["gain"], 0)

    def test_exit_needs_conditional_and_paired_improvement(self):
        a = panel(60).assign(m_es1800=[1] * 48 + [-1] * 12)
        outcomes = paths(a)
        outcomes["runner"]["gross"] = 25.0
        outcomes["uncap"]["gross"] = a.m_es1800 * 60
        outcomes["stop"].loc[100, "gross"] = 100
        model = m.fit(a, outcomes)
        self.assertEqual(model["paired"]["runner"]["rejection"]["gain"], 0)
        test = a.iloc[[0, -1]].assign(date="2025-01-02")
        q = m.predict(model, test)
        self.assertTrue((q.ev_base == 0).all())
        self.assertTrue(((q.p_runner == 1) & (q.loss_runner == 0)).all())
        self.assertTrue(((q.ev_stop > 0) & (q.score_stop < 0)).all())
        self.assertTrue(((q.gain_runner > 0) & (q.ev_runner > q.score_runner)).all())
        np.testing.assert_allclose(q.score_runner, q.gain_runner)
        self.assertTrue((q.gain_uncap > 0).all())
        self.assertGreater(q.score_uncap.iloc[0], 0)
        self.assertLess(q.score_uncap.iloc[1], 0)
        # No use of execution fields, unknown columns or future rows.
        replay = json.loads(json.dumps(model, allow_nan=False))
        prefix = test.iloc[:1].assign(gross=-1e9, reason="stop", m_future=np.nan, exit_s=60000)
        pd.testing.assert_frame_equal(m.predict(replay, prefix), q.iloc[:1], atol=1e-10)

    def test_reject_misalignment_and_invalid_dates_or_direction(self):
        a = panel(5)
        good = paths(a)
        for bad in (
            a.iloc[::-1],
            a.assign(date="2024-10-01"),
            a.assign(trigger=[1, 2, np.nan, 4, 5]),
            a.assign(side=-1),
            a.assign(family="retest"),
            a.assign(m_es300=np.nan),
        ):
            with self.assertRaises(ValueError):
                m.fit(bad, good)
        for bad in (
            good["quick"].iloc[::-1],
            good["quick"].assign(entry_s=60000),
            good["quick"].assign(reason="cancel"),
            good["quick"].assign(reason="unknown"),
            good["quick"].assign(gross=np.nan),
        ):
            with self.assertRaises(ValueError):
                m.fit(a, dict(good, quick=bad))
        model = m.fit(a, good)
        for day in ("2024-09-30", "2026-01-01"):
            with self.assertRaises(ValueError):
                m.predict(model, a.assign(date=day))

    @unittest.skipUnless(find_spec("threadpoolctl"), "research dependencies")
    def test_sparsity_solver_matches_frozen_penalty_and_redundant_unpenalized_fit(self):
        from tools.m9_sparsity import coefficients

        # Redundant group indicators duplicate the intercept after summation.
        group = np.repeat([0, 1], 4)
        x = np.column_stack([np.ones(8), group, 1 - group])
        y = np.array([-1.0, 0.2, 0.3, 0.4, 1, 0, -0.5, -0.1])
        w = np.ones(8)
        reference = m._payoff(x, y, w)
        expected = np.column_stack([reference[k]["coef"] for k in ("p", "win", "loss")])
        np.testing.assert_allclose(coefficients(x, y, w, m.RIDGE), expected, atol=1e-10)
        eta, win, loss = (x @ coefficients(x, y, w, 0)).T
        p = 1 / (1 + np.exp(-eta))
        gross = p * np.exp(win) - (1 - p) * np.exp(loss)
        np.testing.assert_allclose(gross, np.repeat([y[:4].mean(), y[4:].mean()], 4), atol=1e-9)
