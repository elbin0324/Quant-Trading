"""Isolated, executable checks for the central selector and freeze rules."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("sklearn", "numpy", "pandas", "scipy"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m6_account as m
    from quant.m6_panel import extra_put
    from quant.m6_study import final_gates, qualify
    from quant.m6_train import inputs, outcomes


def synthetic(times):
    repeated = dict(
        date="2025-05-01",
        s=times,
        mark=5000.0,
        price=5000.0,
        level="prior_cash_high",
        quality="aligned",
        pts=4.0,
        d=1,
        lo=4999.75,
        hi=5000.25,
        atr=2.0,
        x_side=1,
        x_hold_age=8000,
    )
    a = pd.DataFrame(repeated)
    columns = {}
    for plan in m.PLANS:
        for prefix in ("ev_", "ridge_", "trees_"):
            columns[prefix + plan] = -1.0
        for delay, lag in (("", 6), ("slow_", 12)):
            row = dict(
                side=-1,
                trigger_s=a.s,
                entry_s=a.s + lag,
                entry=5000.0,
                exit_s=a.s + 100 + lag,
                exit=4999.0,
                stop=5004.0,
                target=np.nan,
                stop_trigger_s=np.nan,
                target_trigger_s=np.nan,
                reason="time",
                gross=5.0,
            )
            columns.update({delay + plan + "_" + k: v for k, v in row.items()})
    return pd.concat([a, pd.DataFrame(columns, index=a.index)], axis=1)


@unittest.skipUnless(RESEARCH, "requires research extra")
class Engine(unittest.TestCase):
    def test_abstain_tie_and_alternatives(self):
        a = synthetic([2102, 2202, 2302])
        a["ev_touch"] = [0.0, 1.0, -1.0]
        a["ev_break"] = [-2.0, 1.0, 0.1]
        np.testing.assert_array_equal(m.choose(a, "engine")[0], [-1, 0, 4])
        np.testing.assert_array_equal(m.choose(a, "fast")[0], [0, 0, 0])
        np.testing.assert_array_equal(m.choose(a, "rank")[0], [0, 0, 4])
        self.assertTrue(m.account(a, "trees", "normal", m.choose(a, "trees")).empty)
        a["ev_retest"] = np.nan
        with self.assertRaises(ValueError):
            m.choose(a, "engine")

    def test_outcomes_never_change_choice_or_predictors(self):
        a = synthetic([2102, 2202])
        b = a.assign(touch_gross=10**6, slow_delay_exit_s=75000, ev_dummy=1.0, x_hold_age=0)
        pd.testing.assert_frame_equal(inputs(a), inputs(b))
        self.assertEqual(list(inputs(a)), ["date", "s", "x_side"])
        np.testing.assert_equal(m.choose(a, "engine")[0], m.choose(b, "engine")[0])
        with self.assertRaises(ValueError):
            inputs(pd.concat([a, a]))
        with self.assertRaises(ValueError):
            inputs(a.iloc[::-1])

    def test_pending_release_and_zero_label(self):
        a = synthetic([2002, 2110, 2111, 2517])
        a.loc[0, ["reject_reason", "reject_exit_s", "reject_gross"]] = ["skip", 2110, 0.0]
        rows = m.account(a, "reject", "normal", m.choose(a, "reject"))
        self.assertEqual(rows.s.tolist(), [2002, 2111, 2517])
        self.assertEqual(rows.balance.tolist(), [30000.0, 30001.28, 30002.56])
        self.assertEqual(outcomes(a).reject.tolist(), [0, 1.28, 1.28, 1.28])
        a.loc[0, ["reject_reason", "reject_gross"]] = ["unresolved", np.nan]
        self.assertTrue(np.isnan(outcomes(a).reject[0]))
        self.assertEqual(len(m.account(a, "reject", "normal", m.choose(a, "reject"))), 1)

    def test_stress_cooldown_gap_and_cap(self):
        a = synthetic([2002, 2408, 2908, 3808, 4202])
        choice = m.choose(a, "touch")
        self.assertEqual(m.account(a, "touch", "normal", choice).s.tolist(), [2002, 2408, 2908])
        self.assertEqual(m.account(a, "touch", "both", choice).s.tolist(), [2002, 2908, 3808])
        self.assertEqual(m.account(a, "touch", "fees", choice).net.tolist(), [-1.22] * 3)
        a.loc[0, "touch_reason"] = "gap"
        a.loc[4, "date"] = "2025-05-02"
        self.assertEqual(m.account(a, "touch", "normal", choice).s.tolist(), [2002, 4202])

    def test_stop_budget_before_fill(self):
        a = synthetic([2002, 2602, 3202])
        a["touch_gross"] = -100.0
        a["pts"] = 20.0
        self.assertEqual(len(m.account(a, "touch", "normal", m.choose(a, "touch"))), 2)

    def test_fixed_strike_and_mechanical_rotation(self):
        w = dict(
            strikes=np.array([500.0, 501.0]),
            puts=np.array([[2.0, 1.0], [1.0, 3.0], [200.0, 100.0]]),
        )
        wall = [0] * 8 + [501.0]
        x = extra_put(w, wall, 56102)
        self.assertAlmostEqual(x["fixed_put_growth"], np.log(3.0))
        self.assertEqual(extra_put(w, None, 56102)["fixed_put_seen"], 0)

    def test_validation_gate(self):
        stats = dict(n=167, net=500, drawdown=250, ci=[0.1, 1], unresolved=0)
        stage = dict(
            table=dict(engine={k: stats.copy() for k in m.SCENARIOS}),
            annual=dict(engine={"2025": stats.copy(), "2026": stats.copy()}),
            paired={"engine-touch": dict(ci=[0.1, 1])},
        )
        self.assertTrue(qualify(stage, stage))
        self.assertTrue(final_gates(dict(qualified=True), stage)["passed"])
        stage["annual"]["engine"]["2026"]["net"] = 0
        self.assertFalse(final_gates(dict(qualified=True), stage)["passed"])
        stage["table"]["engine"]["fees"]["unresolved"] = 1
        self.assertFalse(qualify(stage, stage))
