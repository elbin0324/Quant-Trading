"""Regression checks on the training sample, chronology, action rule and account."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "scipy", "sklearn"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m5_account as account
    from quant import m5_revision, m5_study, m5_train


def inputs():
    return pd.DataFrame(
        dict(
            date="2022-06-01",
            s=[55801, 55801, 55820, 56706, 56707],
            minutes=[10, 30, 10, 10, 10],
            side=1,
            pts=5.0,
            mark=4000.0,
            family="break",
            level="test",
            price=3999.0,
            lo=3998.0,
            hi=4000.0,
            quality="aligned",
            x_atr=1.0,
            g_atr=1.0,
            structure=1.0,
            market=1.0,
            trees=1.0,
            common=0.0,
            stack=4.0,
            rev_stack=[5.0, -5.0, 20.0, 12.0, 8.0],
            rev_common=0.0,
        )
    )


def with_paths(x):
    d = {}
    for delay in ("", "slow_"):
        for side, offset in (("long", 1), ("short", -1)):
            base = delay + side + "_"
            entry = x.s + (12 if delay else 6)
            values = dict(
                entry_s=entry,
                entry=x.mark,
                exit_s=entry + 60 * x.minutes,
                exit=x.mark + 1,
                stop=x.mark - offset * x.pts,
                stop_trigger_s=np.nan,
                reason="time",
                gross=offset * 5.0,
            )
            d.update({base + k: v for k, v in values.items()})
    return x.assign(**d)


@unittest.skipUnless(RESEARCH, "requires research extra")
class TrainingTests(unittest.TestCase):
    def test_weight_does_not_learn_later_arrivals_or_resolution(self):
        x = inputs()
        np.testing.assert_allclose(m5_revision.weights(x, 730), [0.25] * 5)
        # Removing the companion horizon and all later rows does not double its vote.
        np.testing.assert_allclose(m5_revision.weights(x.iloc[:1], 730), [0.25])
        np.testing.assert_allclose(m5_revision.weights(x.iloc[:1].assign(x_atr=6.0), 730), [0.5])

    def test_regular_grid_weight_and_historical_break(self):
        x = inputs().iloc[:1]
        np.testing.assert_allclose(m5_revision.weights(x, 730, grid=True), [1 / 12])
        np.testing.assert_allclose(m5_revision.weights(x.assign(s=55000), 730, grid=True), [0.25])
        old = x.assign(date="2021-06-25", s=79000)
        np.testing.assert_allclose(m5_revision.weights(old, 730), [0.5])
        np.testing.assert_allclose(m5_revision.weights(old.assign(date="2021-06-28"), 730), [0.25])
        for bad in [old.assign(minutes=30), old.assign(s=80500), x.assign(x_atr=np.nan)]:
            with self.assertRaises(ValueError):
                m5_revision.weights(bad, 730)

    def test_no_path_or_outcome_fields_reach_predictors(self):
        x = inputs()
        pd.testing.assert_frame_equal(
            m5_train.predictors(with_paths(x)), x[[*account.META, "x_atr", "g_atr"]]
        )

    def test_same_day_is_never_a_prior(self):
        x = inputs()
        self.assertTrue(m5_train.before(x, x.date[0]).empty)
        with self.assertRaises(ValueError):
            m5_train.combine(dict(asof=x.date[0], calibration=dict(through=x.date[0])), x)
        with self.assertRaises(ValueError):
            m5_train.fit_window(x.date[0], x, x, x)


@unittest.skipUnless(RESEARCH, "requires research extra")
class DecisionTests(unittest.TestCase):
    def test_cost_gate_and_corrected_baseline(self):
        x = inputs().assign(rev_stack=-account.COST, common=-10.0)
        self.assertTrue((account.decision(x, "revision")[1] == 0).all())
        self.assertTrue(account.simulate(with_paths(x), account.decision(x, "revision")).empty)
        x = x.assign(rev_stack=-4.0, rev_common=-0.1)
        signs, priority, _, _ = account.decision(x, "revision")
        np.testing.assert_allclose(priority, 0.18)
        np.testing.assert_array_equal(signs, -1)
        for bad in (x.assign(rev_stack=np.nan), x.assign(rev_common=0.01)):
            with self.assertRaises(ValueError):
                account.decision(bad, "revision")

    def test_shorter_wins_tie_and_cooldown_includes_exit_plus_300(self):
        x = with_paths(inputs())
        account.checks(x)
        signal = account.decision(x, "revision")
        # First order entered at 55807 and exited at 56407. The 56706 order is early.
        z = account.simulate(x, signal)
        self.assertEqual(z.s.tolist(), [55801, 56707])
        self.assertEqual(z.balance.tolist(), [30001.28, 30002.56])
        self.assertEqual(account.simulate(x, signal, "delay").s.tolist(), [55801])
        self.assertEqual(account.simulate(x, signal, "fees").balance.tolist(), [29998.78, 29997.56])

    def test_higher_forecast_can_select_opposite_side_and_longer_hold(self):
        x = with_paths(inputs())
        x.loc[1, "rev_stack"] = -6.0
        y = account.simulate(x, account.decision(x, "revision"))
        self.assertEqual(y.minutes.tolist(), [30])
        self.assertEqual(y.side.tolist(), [-1])
        self.assertEqual(y.balance.tolist(), [29991.28])

    def test_gaps_lock_remaining_session_and_duplicates_fail(self):
        x = with_paths(inputs())
        x.loc[0, "long_reason"] = "gap"
        self.assertEqual(len(account.simulate(x, account.decision(x, "revision"))), 1)
        with self.assertRaises(ValueError):
            account.checks(pd.concat([x, x]))
        with self.assertRaises(ValueError):
            account.checks(x.iloc[::-1])

    def test_activity_does_not_qualify_a_losing_policy(self):
        stats = dict(net=1.0, n=200, unresolved=0, ci=[0.1, 0.5])
        table = {k: {case: stats.copy() for case in account.STRESS} for k in account.NAMES}
        for k in account.CANDIDATES:
            table[k]["both"]["net"] = -1.0
        choice = m5_study.choose(table, table, table)
        self.assertEqual(choice, dict(chosen="stack", qualified=False, eligible={}))
        table["revision"]["both"]["net"] = 1.0
        self.assertEqual(m5_study.choose(table, table, table)["chosen"], "revision")
