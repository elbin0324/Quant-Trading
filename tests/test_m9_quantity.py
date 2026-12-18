"""Size a shared position before observing its fills and settle each leg once."""

from importlib.util import find_spec
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_quantity as study

DAY = "2025-01-02"


def signal(side=1):
    return SimpleNamespace(
        Index=0,
        date=DAY,
        s=0,
        trigger=0,
        trigger_mark=5000,
        plan="reject",
        lo=4999.5,
        hi=5000.5,
        atr=1,
        z_pts=6,
        side=side,
    )


@skipUnless(RESEARCH, "research dependencies")
class Sizing(TestCase):
    def test_tick_boundary_and_skipping_instead_of_shrinking(self):
        for fee, width in ((372, 15.25), (622, 14.75)):
            unit = study.reserve(width, fee)
            wider = study.reserve(width + 0.25, fee)
            self.assertEqual(unit * 3, 23991)
            a, b = study.Account("three"), study.Account("variable")
            self.assertEqual(a.quantity(DAY, 5, unit), 3)
            self.assertEqual(a.quantity(DAY, 6, wider), 0)
            self.assertEqual(b.quantity(DAY, 6, wider), 2)
            stats, _ = a.summarize([DAY], fee)
            self.assertEqual(
                (stats["n"], stats["position_skips"], stats["session_skips"]), (0, 1, 0)
            )
        with self.assertRaises(ValueError):
            study.reserve(6.1, 372)

    def test_remaining_budget_reset_and_locks(self):
        a = study.Account("variable")
        unit = study.reserve(10, 372)
        self.assertEqual(a.quantity(DAY, 0, unit), 3)
        for available, n in ((3 * unit, 3), (3 * unit - 1, 2), (unit, 1), (unit - 1, 0)):
            a.daily = available - study.risk.SESSION
            self.assertEqual(a.quantity(DAY, 50, unit), n)
        self.assertEqual(a.session_skips, 1)
        self.assertEqual(a.quantity("2025-01-03", 5, unit), 3)
        a.cash = study.risk.FLOOR - 1
        self.assertEqual(a.quantity("2025-01-03", 6, unit), 0)
        self.assertEqual(a.suspended_skips, 1)
        for reason in ("gap", "unresolved", "cancel"):
            a = study.Account("three")
            n = a.quantity(DAY, 0, unit)
            a.accept(signal(), n, unit, dict(reason=reason, risk=3 * unit / 100, exit_s=12, net=0))
            self.assertEqual(a.quantity(DAY, 12, unit), 0)

    def test_three_separate_fills_and_same_position_until_last_exit(self):
        t = np.arange(0, 33, 3)
        for side in (1, -1):
            p = 5000 + side * np.array([0, 0, 0, 3, 3.25, 6, 6.25, 4, 0, -4, -5])
            row = signal(side)
            paths = study.m9_exit.replay(t, p, row, 6)
            for plan in study.PLANS:
                for n in (1, 2, 3):
                    v = study.settle(t, p, row, paths, plan, n, 372)
                    self.assertEqual(v["cost"], 372 * n / 100)
                    self.assertEqual(v["risk"], 2372 * n / 100)
                    if plan == "runners" or n == 1:
                        self.assertEqual(v["net"], -2872 * n / 100)
                    elif n == 2:
                        self.assertEqual(v["net"], -16.19)
                    else:
                        self.assertEqual((v["first_s"], v["second_s"], v["exit_s"]), (12, 18, 30))
                        self.assertEqual(v["net"], 11.34)
                        a = study.Account("variable")
                        qty = a.quantity(DAY, 0, 2372)
                        a.accept(row, qty, 2372, v)
                        self.assertEqual(a.quantity(DAY, 29, 2372), 0)
                        self.assertEqual(a.quantity(DAY, 30, 2372), 3)
                        stats, _ = a.summarize([DAY], 372)
                        self.assertEqual(stats["quantities"], {"1": 0, "2": 0, "3": 1})
                        self.assertEqual(stats["settlement_drawdown"], 28.72)
                        self.assertEqual(stats["drawdown"], 0.0)
                        self.assertEqual(stats["middle_leg"]["net"], 27.53)
                        self.assertEqual(stats["middle_leg"]["three_fill_times"], 1)

    def test_common_added_lost_positions_reconcile(self):
        a = pd.DataFrame(
            dict(date=DAY, entry_s=6, entry=5000, side=1, net=[-10, 40, 20], reason="time")
        )
        before, after = a.iloc[:2], a.iloc[1:].copy()
        after.loc[1, "net"] = 60
        v = study.difference(after, before, [DAY])
        self.assertEqual(
            (v["common_change"], v["lost_net"], v["added_net"], v["change"]), (20, -10, 20, 50)
        )
        after.loc[1, "entry_s"] = 7
        with self.assertRaises(ValueError):
            study.difference(after, before, [DAY])
