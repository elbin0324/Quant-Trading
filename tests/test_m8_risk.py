"""Synthetic delayed paths and account tests for the Model 8 risk comparison."""

from importlib.util import find_spec
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m8_risk as risk

DAY = "2025-01-02"


def setup(**changes):
    fields = dict(date=DAY, trigger=0, pts=6.25, target_pts=6.25, side=1, max_minutes=90)
    fields.update(changes)
    return SimpleNamespace(**fields)


@skipUnless(RESEARCH, "research dependencies")
class RiskPaths(TestCase):
    def test_screen_tie_order_and_exit_rules(self):
        a = pd.DataFrame(
            dict(
                date=DAY,
                s=1000,
                trigger=[2020, 2000, 2000, 2000],
                window=0,
                plan=["sweep", "reject", "break", "retest"],
                pts=6.25,
                linear=[3.72, 8, 8, 9],
                adaptive=[3.72, -6, -6, 5],
                reaction=[-5, -6, 8, -4],
                linear_limit=0,
                adaptive_limit=0,
                reaction_limit=1,
            )
        )
        original = risk.signals(a, "original_refit")
        self.assertEqual(original.plan.tolist(), ["retest", "reject", "break"])
        self.assertEqual(original.target_pts.tolist(), [6.25] * 3)
        adapted = risk.signals(a, "adaptive_refit")
        self.assertEqual(adapted.plan.tolist(), ["reject", "break", "retest"])
        self.assertEqual(adapted.side.tolist(), [-1, -1, 1])
        self.assertEqual(adapted.max_minutes.tolist(), [10, 90, 90])
        self.assertEqual(adapted.pts.tolist(), [3.25, 6.25, 6.25])
        self.assertEqual(adapted.target_pts.tolist(), [3.25, np.inf, np.inf])
        primary = risk.signals(a, "reaction")
        self.assertEqual(primary.plan.tolist(), ["break", "reject", "sweep"])
        self.assertEqual(primary.side.tolist(), [1, -1, -1])
        self.assertEqual(primary.max_minutes.tolist(), [90] * 3)
        self.assertEqual(primary.target_pts.tolist(), [6.25] * 3)

    def test_outward_stop_and_unchanged_target_in_both_directions(self):
        t = np.arange(0, 21, 3)
        for side in (1, -1):
            p = 5000 + side * np.array([0, 1, 2, -4.25, -5, 8.25, 8])
            b, w = risk.paths(t, p, setup(side=side), 6)
            self.assertEqual(b["entry"], w["entry"])
            self.assertEqual((b["entry_s"], b["barrier_s"], b["exit_s"]), (6, 9, 12))
            self.assertEqual((b["reason"], b["gross"]), ("stop", -35.0))
            self.assertEqual(w["target"], b["target"])
            self.assertEqual((w["entry"] - w["stop"]) * side, 9.5)
            self.assertEqual((w["reason"], w["barrier_s"], w["exit_s"]), ("target", 15, 18))
            self.assertEqual((w["gross"], w["low"], w["high"]), (30, -35, 31.25))

    def test_first_order_is_irrevocable_and_costs_scale(self):
        t = np.arange(0, 24, 3)
        p = np.array([5000, 5000, 5000, 5000, 5001, 4990, 5012, 4991.25])
        row = setup()
        b, w = risk.paths(t, p, row, 12)
        self.assertEqual((w["entry_s"], w["barrier_s"], w["exit_s"]), (12, 15, 21))
        self.assertEqual(w["reason"], "stop")
        a = pd.DataFrame([vars(row)])
        x = risk.outcomes(a, pd.DataFrame([w]), risk.PROFILES["wide_double"], 622).iloc[0]
        self.assertEqual((x.risk, x.cost, x.gross, x.net), (107.44, 12.44, -97.5, -109.94))
        with self.assertRaises(ValueError):
            risk.outcomes(a, pd.DataFrame([b]), risk.PROFILES["wide_double"], 622)

    def test_timeout_and_runner(self):
        t = np.arange(0, 5410, 3)
        p = np.where(t % 6, 5000.25, 5000)
        p[3:] += 12
        for q in risk.paths(t, p, setup(target_pts=np.inf), 6):
            self.assertEqual((q["reason"], q["exit_s"], q["target"]), ("time", 5406, None))
        p[3:] -= 12
        for q in risk.paths(t, p, setup(max_minutes=10), 6):
            self.assertEqual((q["reason"], q["exit_s"]), ("time", 606))
        t += 80001
        for q in risk.paths(t, p, setup(trigger=80001), 6):
            self.assertEqual((q["reason"], q["exit_s"]), ("time", 82770))

    def test_jump_after_one_stop_and_missing_fills(self):
        t = np.arange(0, 18, 3)
        p = np.array([5000, 5000, 5000, 4993, 4993, 4950])
        b, w = risk.paths(t, p, setup(), 6)
        self.assertEqual((b["reason"], b["exit_s"]), ("stop", 12))
        self.assertEqual((w["reason"], w["exit_s"], w["gross"]), ("gap", 15, -250))
        _, unresolved = risk.paths(t[:-1], p[:-1], setup(), 6)
        self.assertEqual((unresolved["reason"], unresolved["gross"]), ("unresolved", None))
        for q in risk.paths(t[:2], p[:2], setup(), 6):
            self.assertEqual((q["reason"], q["gross"]), ("cancel", 0))


@skipUnless(RESEARCH, "research dependencies")
class RiskAccount(TestCase):
    def book(self):
        return pd.DataFrame(
            dict(
                date=DAY,
                window=[0, 0, 1, 1, 1, 2],
                s=[1300, 1400, 55799, 55801, 56000, 70000],
                trigger=[1310, 1410, 55800, 55802, 56001, 70100],
                reason="stop",
                exit_s=[55500, 1800, 56000, 56001, 56600, 76000],
                risk=[200, 100, 50, 100.01, 100, 50],
                net=[-200, -100, -50, -100, -101, -50],
            )
        )

    def test_fresh_contacts_remaining_budget_and_overrun(self):
        a = self.book()
        chosen, blocks = risk.account(a, 240)
        self.assertEqual(chosen.index.tolist(), [0, 4])
        self.assertEqual(chosen.balance.tolist(), [29800, 29699])
        self.assertEqual((blocks["risk_skips"], blocks["risk_skip_days"]), (2, 1))
        a.loc[0, "net"] = 20
        a.loc[3, "risk"] = 307.44
        chosen, _ = risk.account(a, 360)
        self.assertEqual(chosen.index.tolist(), [0, 3, 5])
        with self.assertRaises(ValueError):
            risk.account(a.iloc[::-1], 360)

    def test_session_locks_and_equity_floor(self):
        for reason, net in (("cancel", 0), ("gap", -200), ("unresolved", np.nan)):
            a = self.book()
            a.loc[0, ["reason", "net"]] = [reason, net]
            a.loc[5, "date"] = "2025-01-03"
            chosen, _ = risk.account(a, 240)
            self.assertEqual(chosen.index.tolist(), [0, 5])
        a.loc[0, ["reason", "net"]] = ["gap", -10000.01]
        chosen, blocks = risk.account(a, 240)
        self.assertEqual(chosen.index.tolist(), [0])
        self.assertTrue(blocks["suspended"])

    def test_matrix_of_losses_and_marked_drawdown(self):
        a = self.book().iloc[[0, 4]].copy()
        a["plan"], a["side"], a["entry_s"] = "break", 1, a.trigger + 6
        a["cost"], a["gross"] = 5, a.net + 5
        a["high"], a["low"] = [30, 0], [-200, -105]
        a["intra_drawdown"] = [230, 105]
        stats = risk.risk_stats(a, [DAY, "2025-01-03"], 240)
        self.assertEqual((stats["drawdown"], stats["marked_drawdown"]), (301, 335))
        self.assertEqual((stats["session_breaches"], stats["risk_overruns"]), (1, 1))
        self.assertEqual((stats["coverage"], stats["net_per_risk"]), (0.5, -301 / 300))

    def test_fixed_entry_and_account_changes_reconcile(self):
        a = self.book().iloc[[0, 3, 4]].copy()
        a["plan"], a["side"], a["entry_s"], a["entry"] = "break", 1, a.trigger + 6, 5000
        base = a.loc[[0, 3]].copy()
        a["net"] *= 2
        delta = risk.paired(a.loc[[0, 4]], base, a, [DAY])
        self.assertEqual(delta["fixed_change"], -300)
        self.assertEqual(delta["availability_change"], -2)
        self.assertEqual((delta["lost_entries"], delta["new_entries"]), (1, 1))
        self.assertEqual(delta["change"], -302)
        a.loc[3, "net"] = np.nan
        delta = risk.paired(a.loc[[0, 4]], base, a, [DAY])
        self.assertIsNone(delta["fixed_change"])
