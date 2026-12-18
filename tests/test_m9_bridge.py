"""Match Model 8 entries, distinguish payoff changes from subsequent account choices."""

from importlib.util import find_spec
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_bridge as bridge

DAY = "2025-01-02"


@skipUnless(RESEARCH, "research dependencies")
class BridgePaths(TestCase):
    def setUp(self):
        self.offers = pd.DataFrame(
            dict(
                date=DAY,
                s=0,
                trigger=6,
                plan=["break", "reject", "sweep"],
                cue=[1, -1, -1],
                window=0,
                pts=6.0,
                reaction=[-6, 7, -3.72],
                reaction_limit=0,
            )
        )
        self.context = self.offers[bridge.KEY].assign(
            d=1, mark=5000, trigger_mark=5000, atr=1, z_pts=6, lo=4999.5, hi=5000.5
        )
        self.pool = bridge.align(self.offers, self.context.iloc[::-1])
        t = np.arange(0, 5419, 3)
        p = np.where(t % 6 == 0, 5000, 5000.25)
        p[1] = 4995
        p[5:9] = [5006.5, 5006.75, 5007, 4994]
        self.raw = np.column_stack((t, p))

    def test_alignment_and_true_side_on_both_types_of_conflict(self):
        self.assertEqual(self.pool.plan.tolist(), ["reject", "break"])
        self.assertEqual(self.pool.agreement.tolist(), ["opposed", "opposed"])
        self.assertEqual(self.pool.side.tolist(), [1, -1])
        for bad in (
            self.context.iloc[1:],
            self.context.assign(z_pts=7),
            self.context.assign(d=-1),
            self.context.assign(trigger=3),
        ):
            with self.assertRaises(ValueError):
                bridge.align(self.offers, bad)
        with patch.object(bridge.risk, "read", return_value=self.raw):
            paths = bridge.price(self.pool, Path("."))
        self.assertEqual(paths["normal", "base"].gross.tolist(), [33.75, -33.75])
        self.assertEqual(paths["both", "base"].entry_s.tolist(), [18, 18])
        # Same band. Only the long reserves for the low in the observed prefix.
        for scenario, (_, fee) in bridge.risk.SCENARIOS.items():
            a = bridge.outcomes(self.pool, paths[scenario, "trail"], fee)
            self.assertEqual(a.risk.tolist(), [(2750 + fee) / 100, (2000 + fee) / 100])
            self.assertEqual(a.pts.tolist(), [5.5, 4])
            self.assertEqual(a.z_pts.tolist(), [6, 6])

    def test_prefix_invariance_and_old_control_checks_reject_tampering(self):
        replay = bridge.m9_exit.replay
        for name, key in (("trail", "stop_pts"), ("uncap", "gross"), ("base", "gross")):

            def changed(*args):
                result = replay(*args)
                result[name][key] += 1
                return result

            with (
                patch.object(bridge.risk, "read", return_value=self.raw),
                patch.object(bridge.m9_exit, "replay", side_effect=changed),
                self.assertRaises(ValueError),
            ):
                bridge.price(self.pool, Path("."))


@skipUnless(RESEARCH, "research dependencies")
class BridgeEconomics(TestCase):
    def test_initial_risk_and_cooldown_survive_new_exit_types(self):
        a = pd.DataFrame(
            dict(
                date=DAY,
                s=[0, 55799, 55800, 55810, 70000],
                trigger=[1, 55800, 55809, 55811, 70100],
                window=[0, 1, 1, 1, 2],
                reason=["stop", "stall", "trail", "trail", "stall"],
                exit_s=[55500, 56000, 56000, 56000, 70400],
                risk=[103.72, 23.72, 103.72, 23.72, 103.72],
                net=[-200, -20, 20, 10, -20],
            )
        )
        rows, skips = bridge.route(a)
        self.assertEqual(rows.index.tolist(), [0, 3, 4])
        self.assertEqual(rows.reason.tolist(), ["stop", "trail", "stall"])
        self.assertEqual(skips["risk_skips"], 1)
        self.assertEqual(rows.balance.tolist(), [29800, 29810, 29790])

    def test_contributions_include_partial_savings_and_reversals(self):
        old = pd.Series([40, 50, 15, -30, -40, -10])
        new = pd.Series([-20, 30, 16, -50, -30, 20])
        v = bridge.breakdown(old, new)
        self.assertEqual((v["win_to_loss"], v["loss_to_win"]), (1, 1))
        self.assertEqual((v["winners_gained"], v["winners_gave_back"]), (1, -80))
        self.assertEqual((v["losses_saved"], v["losses_deepened"]), (40, -20))
        self.assertEqual(v["change"], -59)
        with self.assertRaises(ValueError):
            bridge.breakdown(old, new.iloc[::-1])

    def test_fixed_trades_and_replacements_reconcile_including_idle_dates(self):
        dates = [DAY, "2025-01-03"]
        a = pd.DataFrame(
            dict(
                date=DAY,
                s=[0, 55800, 55806],
                trigger=[1, 55801, 55807],
                window=[0, 1, 1],
                entry_s=[7, 55807, 55813],
                entry=5000,
                plan=["break", "reject", "sweep"],
                side=1,
                agreement=["opposed", "agreed", "opposed"],
                reason=["target", "stop", "stop"],
                exit_s=[55000, 56000, 56000],
                pts=10,
                risk=53.72,
                gross=[50, -50, -15],
                net=[46.28, -53.72, -18.72],
                cost=3.72,
                clipped=False,
                high=[50, 15, 0],
                low=[0, -50, -15],
                intra_drawdown=[0, 65, 15],
            )
        )
        base, _ = bridge.route(a)
        a.loc[0, ["exit_s", "gross", "net", "reason", "intra_drawdown"]] = [
            55503,
            10,
            6.28,
            "trail",
            40,
        ]
        a.loc[1, ["gross", "net", "reason"]] = [15, 11.28, "target"]
        rows, blocks = bridge.route(a)
        self.assertEqual(rows.index.tolist(), [0, 2])
        v = bridge.compare(base, rows, a, dates, blocks)
        self.assertEqual(v["fixed"]["by_plan"]["reject"]["change"], 65)
        self.assertEqual(v["fixed"]["by_agreement"]["opposed"]["change"], -40)
        np.testing.assert_allclose(v["fixed"]["paired_ci"], [12.5, 12.5])
        self.assertEqual((v["fixed_change"], v["availability_change"], v["change"]), (25, -30, -5))
        self.assertEqual((v["lost_entries"], v["new_entries"]), (1, 1))
        self.assertAlmostEqual(v["paired_ci"][0], -2.5)
        self.assertLess(v["drawdown"], v["marked_drawdown"])
        a.loc[1, ["reason", "net"]] = ["unresolved", np.nan]
        v = bridge.compare(base, rows, a, dates, blocks)
        self.assertIsNone(v["fixed"])
        self.assertIsNone(v["availability_change"])
        self.assertEqual(v["change"], -5)
        a.loc[2, ["reason", "net"]] = ["unresolved", np.nan]
        rows, blocks = bridge.route(a)
        v = bridge.compare(base, rows, a, dates, blocks)
        self.assertEqual(v["unresolved"], 1)
        self.assertIsNone(v["change"])
        self.assertIsNone(v["paired_ci"])
