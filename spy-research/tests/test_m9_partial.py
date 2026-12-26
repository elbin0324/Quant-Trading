"""Two-leg settlement, delayed fee protection, and unrestricted release timing."""

from importlib.util import find_spec
from types import SimpleNamespace
from unittest import TestCase, skipUnless

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m9_partial as study

DAY = "2025-01-02"


def price(moves, side=1, stress=False, times=None):
    t = np.arange(len(moves)) * 3 if times is None else np.array(times)
    p = 5000 + side * np.array(moves, dtype=float)
    row = SimpleNamespace(
        date=DAY, s=0, trigger=0, trigger_mark=5000, lo=4999.5, hi=5000.5, atr=1, z_pts=6, side=side
    )
    return study.paths(t, p, row, 12 if stress else 6, 622 if stress else 372, 4)


@skipUnless(RESEARCH, "research dependencies")
class PartialExit(TestCase):
    def test_two_whole_contracts_and_separate_settlements(self):
        for side in (-1, 1):
            v = price([0, 0, 0, 3, 4, 1, 0.75, -1, -5, -6], side)
            self.assertEqual([v[k]["gross"] for k in study.METHODS], [-60, 40, -10, 15])
            a, b = v["split"], v["tighten"]
            self.assertEqual((a["first_s"], a["exit_s"], b["exit_s"]), (12, 27, 21))
            self.assertEqual((a["cost"], a["risk"], a["net"]), (7.44, 47.44, -17.44))
            self.assertEqual((a["high"], a["low"], a["intra_drawdown"]), (40, -10, 50))
            self.assertEqual(study.realized_drawdown(pd.DataFrame([a])), 33.72)
            self.assertEqual((b["last_reason"], b["last_net"]), ("lock", -8.72))

    def test_immediate_cross_after_fill_and_pending_stop_precedence(self):
        self.assertEqual((study.lock_points(372), study.lock_points(622)), (0.75, 1.25))
        a = price([0, 0, 0, 3, 0.5, 1, -5, -6])["tighten"]
        self.assertEqual((a["first_s"], a["exit_s"], a["last_reason"]), (12, 15, "lock"))
        # With six seconds of exit latency a stop can fire before the target fills.
        a = price([0, 0, 0, 0, 0, 3, -5, 0.5, 2, -1], stress=True)["tighten"]
        self.assertEqual((a["first_s"], a["exit_s"], a["last_reason"]), (21, 24, "stop"))
        self.assertEqual((a["risk"], a["cost"], a["net"]), (52.44, 12.44, 0.06))
        b = price([0, 0, 0, 0, 0, 3, 3, 1, 3, 4, -5, 0, 1], stress=True)["tighten"]
        self.assertEqual((b["first_s"], b["exit_s"], b["last_reason"]), (21, 27, "lock"))

    def test_gap_deadline_and_unpriced_legs(self):
        v = price([0, 0, 0, 3, 4, 0.75, -10], times=[0, 3, 6, 9, 12, 15, 30])
        self.assertEqual(v["tighten"]["last_reason"], "gap")
        self.assertEqual(v["tighten"]["gross"], -30)
        self.assertEqual(price([0, 0])["split"]["reason"], "cancel")
        self.assertIsNone(price([0, 0, 0, 3, 4])["tighten"]["net"])
        t = np.arange(0, 5409, 3)
        t[-2] += 1
        p = np.where(t % 6, 1.0, 2.0)
        p[:5] = [0, 0, 0, 3, 4]
        p[-2] = 0.75
        a = price(p, times=t)["tighten"]
        self.assertEqual((a["exit_s"], a["last_reason"]), (5406, "time"))


@skipUnless(RESEARCH, "research dependencies")
class OpenAccount(TestCase):
    def test_screen_positive_forecast_and_ties_only(self):
        offers = pd.DataFrame(
            dict(
                date=DAY,
                s=0,
                trigger=3,
                window=0,
                pts=6,
                plan=["sweep", "break", "reject"],
                reaction=[-4, 4, 3.72],
                reaction_limit=100,
                cue=[-1, 1, -1],
            )
        )
        context = offers[study.risk.IDENTITY].assign(z_pts=6, d=1)
        rows = study.free_signals(offers, context)
        self.assertEqual(rows.plan.tolist(), ["break", "sweep"])
        self.assertEqual(rows.side.tolist(), [1, -1])

    def test_release_at_last_exit_with_no_contact_or_count_limit(self):
        a = pd.DataFrame(
            dict(
                date=DAY,
                s=0,
                window=0,
                trigger=[0, 15, 18, 30, 42, 54, 66],
                first_s=[9, 21, 24, 36, 48, 60, 72],
                exit_s=[18, 27, 30, 42, 54, 66, 78],
                net=[-200, 1, 20, 20, 20, 20, 20],
                risk=[100, 100, 100, 121, 120, 100, 100],
                reason=["stop", "target", "stop", "stop", "stop", "gap", "stop"],
            )
        )
        rows, skips = study.free_account(a)
        self.assertEqual(rows.index.tolist(), [0, 2, 4, 5])
        self.assertEqual(skips["risk_skips"], 1)
        historical, _ = study.risk.account(a, study.CAP)
        self.assertEqual(historical.index.tolist(), [0])
        for reason in ("unresolved", "cancel"):
            a.loc[0, "reason"] = reason
            a.loc[0, "net"] = np.nan if reason == "unresolved" else 0
            rows, _ = study.free_account(a)
            self.assertEqual(rows.index.tolist(), [0])
