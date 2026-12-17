"""Synthetic account decisions, stress execution and realized USD accounting."""

import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m4_account as account

JAN, NEXT, FEB = "2021-01-04", "2021-01-05", "2021-02-01"


def action(s, gross=25.0, *, date=JAN, reason="time", **changes):
    entered = reason != "cancel"
    settled = entered and reason != "unresolved"
    return (
        dict(
            date=date,
            s=s,
            family="reject",
            level="prior_day_low",
            price=4999,
            side=1,
            mark=5000,
            lo=4998,
            hi=4999,
            plan="clock",
            target=None,
            stop=4995,
            horizon=3600,
            risk=28.72,
            x_atr=1,
            x_strength=5,
            entry_s=s + 6 if entered else np.nan,
            entry=5000 if entered else np.nan,
            exit_s=s + 60.0,
            exit=5000 + gross / 5 if settled else np.nan,
            reason=reason,
            gross=gross if settled else (np.nan if entered else 0.0),
        )
        | changes
    )


@unittest.skipUnless(RESEARCH, "requires research extra")
class AccountTests(unittest.TestCase):
    def test_best_eligible_plan_and_alphabetical_tie_break(self):
        panel = pd.DataFrame(
            [
                action(100, plan="runner", risk=120.01),
                action(100, 500, plan="structure"),
                action(100, -25, plan="scalp", risk=120),
                action(100, 100, plan="clock"),
            ]
        )
        rows = account.simulate(panel, [9, 5, 5, 4])
        self.assertEqual(rows.plan.tolist(), ["scalp"])
        self.assertEqual(rows.net.tolist(), [-28.72])
        self.assertEqual(rows.score.tolist(), [5])

    def test_nonpositive_scores_can_leave_whole_calendar_idle(self):
        rows = account.simulate(pd.DataFrame([action(100), action(600)]), [0, -1])
        stats = account.stats(rows, [JAN, NEXT, FEB])
        self.assertEqual(stats["attempts"], 0)
        self.assertEqual(stats["ending"], 30_000)
        self.assertEqual(stats["ci"], [0, 0])
        self.assertIsNone(stats["per_fill"])

    def test_cancel_release_cooldown_and_independent_daily_caps(self):
        offers = [
            action(100, reason="cancel"),
            action(130),  # pending
            action(160),  # cancellation mark
            action(161, reason="cancel"),
            action(222, reason="cancel"),
            action(283),  # exits at 343
            action(642),
            action(643),
            action(1003),  # sixth attempt
            *[action(t, date=NEXT) for t in (100, 460, 820, 1180)],
        ]
        rows = account.simulate(pd.DataFrame(offers), np.ones(len(offers)))
        self.assertEqual(rows.s.tolist(), [100, 161, 222, 283, 643, 100, 460, 820])
        self.assertEqual(rows.net.tolist(), [0] * 3 + [21.28] * 5)
        self.assertEqual(rows.balance.iloc[-1], 30_106.40)
        self.assertEqual(len(account.fills(rows)), 5)

    def test_losses_reduce_eligible_risk_and_can_exceed_daily_limit(self):
        panel = pd.DataFrame(
            [
                action(100, -220, reason="stop"),
                action(500, plan="clock", risk=76.29),
                action(500, -80, plan="runner", risk=76.28, reason="stop"),
                action(900),
                action(100, date=NEXT),
            ]
        )
        rows = account.simulate(panel, [1, 10, 2, 4, 1])
        self.assertEqual(rows.plan.tolist(), ["clock", "runner", "clock"])
        self.assertEqual(rows.balance.tolist(), [29_776.28, 29_692.56, 29_713.84])
        self.assertEqual(account.stats(rows, [JAN, NEXT])["drawdown"], 307.44)

    def test_balance_floor_survives_session_reset(self):
        budget = account.Budget(balance=20_000)
        self.assertTrue(budget.allows(JAN, 100))
        budget.record("stop", 160, -0.01)
        self.assertFalse(budget.allows(JAN, 460))
        self.assertFalse(budget.allows(NEXT, 100))

    def test_risk_allowance_is_exact_to_the_cent(self):
        budget = account.Budget()
        budget.record("stop", 160, -224.99)
        # Binary subtraction can put the available room just below $75.01.
        self.assertEqual(budget.risk_limit(), 75.01)

    def test_gap_books_full_loss_but_unresolved_has_no_payoff(self):
        for reason in ("gap", "unresolved"):
            with self.subTest(reason=reason):
                panel = pd.DataFrame([action(100, -150, reason=reason), action(500)])
                rows = account.simulate(panel, [1, 10])
                stats = account.stats(rows, [JAN])
                self.assertEqual(stats["attempts"], 1)
                self.assertEqual(stats["gaps"], int(reason == "gap"))
                self.assertEqual(stats["unresolved"], int(reason == "unresolved"))
                if reason == "gap":
                    self.assertEqual(stats["ending"], 29_846.28)
                    self.assertEqual(stats["n"], 1)
                else:
                    self.assertTrue(np.isnan(rows.net.iloc[0]))
                    self.assertEqual(stats["cost"], 0)
                    self.assertEqual(stats["ending"], 30_000)
                    self.assertEqual(stats["n"], 0)

    def test_latency_changes_next_eligibility_and_cost_applies_once(self):
        panel = pd.DataFrame([action(100), action(460), action(520)])
        panel["slow_entry_s"] = panel.s + 12
        panel["slow_entry"] = 5001
        panel["slow_exit_s"] = panel.s + 120
        panel["slow_exit"] = 4996
        panel["slow_gross"] = -25
        panel["slow_reason"] = "stop"
        for extra, cost in ((False, 3.72), (True, 6.22)):
            normal = account.simulate(panel, [1, 3, 2], extra=extra)
            delayed = account.simulate(panel, [1, 3, 2], extra=extra, slow=True)
            self.assertEqual(normal.s.tolist(), [100, 460])
            self.assertEqual(delayed.s.tolist(), [100, 520])
            self.assertEqual(delayed.entry_s.tolist(), [112, 532])
            self.assertEqual(delayed.reason.tolist(), ["stop", "stop"])
            np.testing.assert_allclose(normal.net, 25 - cost)
            np.testing.assert_allclose(delayed.net, -25 - cost)

    def test_intraday_drawdown_and_month_blocks_include_idle_sessions(self):
        panel = pd.DataFrame(
            [
                action(100, 50),
                action(500, -80),
                action(900, 50),
                action(100, -10, date=FEB),
            ]
        )
        rows = account.simulate(panel, [1] * 4)
        days = [JAN, NEXT, FEB]
        np.testing.assert_allclose(account.daily_pnl(rows, days), [8.84, 0, -13.72])
        stats = account.stats(rows, days)
        self.assertEqual(stats["sessions"], 3)
        self.assertEqual(stats["active"], 2)
        self.assertEqual(stats["drawdown"], 83.72)
        self.assertEqual(stats["net"], -4.88)
        self.assertEqual(stats["net_without_best_day"], -13.72)
        self.assertAlmostEqual(stats["per_day"], -4.88 / 3)
        # The extreme draws repeat February twice or January twice.
        np.testing.assert_allclose(stats["ci"], [-13.72, 4.42])

    def test_invalid_inputs(self):
        panel = pd.DataFrame([action(100), action(500)])
        for scores in ([1], [1, np.nan], [1, np.inf], [[1], [2]]):
            with self.assertRaises(ValueError):
                account.simulate(panel, scores)
        for broken in (
            panel.iloc[::-1],
            panel.iloc[::-1].reset_index(drop=True),
            panel.assign(date=[FEB, JAN]),
            panel.assign(s=[100.5, 500]),
            panel.assign(gross=np.nan),
            panel.assign(exit_s=np.nan),
            panel.assign(exit_s=[99, 560]),
            panel.assign(reason="cancel"),
            panel.assign(reason="unresolved"),
            panel.assign(reason="unknown"),
        ):
            with self.assertRaises(ValueError):
                account.simulate(broken, [1, 1])

    def test_only_chosen_outcomes_are_consulted(self):
        panel = pd.DataFrame(
            [
                action(100, plan="scalp"),
                action(100),
                action(130),
                action(460),
            ]
        )
        scores = [1, 2, 9, 3]
        expected = account.simulate(panel, scores)
        panel.loc[[0, 2], ["gross", "exit_s"]] = np.nan
        pd.testing.assert_frame_equal(account.simulate(panel, scores), expected)
