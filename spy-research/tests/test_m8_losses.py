"""Loss accounting, post-stop censoring and the early liquidation comparison."""

import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from tools.m8_losses import changes, observe, totals


class LossAttribution(unittest.TestCase):
    def test_cost_flips_and_winner_offset(self):
        a = pd.DataFrame({"gross": [-5.0, 0.0, 1.25, 10.0], "cost": [3.72] * 4, "score": [1] * 4})
        a["net"] = (a.gross - a.cost).round(2)
        out = totals(a)
        self.assertEqual((out["losses"], out["gross_losses"], out["cost_only"]), (3, 1, 2))
        self.assertEqual((out["losing_net"], out["winning_net"], out["net"]), (-14.91, 6.28, -8.63))
        diff = changes(a, pd.Series([7.5, -2.5, 0, -6.25]))
        self.assertEqual((diff["on_losses"], diff["on_wins"], diff["delta"]), (5, -6.25, -1.25))

    def setUp(self):
        self.t = np.arange(0, 5500, 3)
        # Keep changing by a tick to avoid an artificial interruption after 180s.
        self.move = (np.arange(len(self.t)) % 2) * 0.25
        self.r = SimpleNamespace(
            date="2025-01-02",
            policy="original_refit",
            atr=1,
            pts=6,
            cost=3.72,
            trigger=0,
            trigger_mark=5000,
            entry_s=6,
            entry=5000,
            max_minutes=90,
            side=1,
            stop=4994,
            reason="stop",
            barrier_s=9,
            exit_s=12,
            exit=4992.5,
            gross=-37.5,
        )
        self.move[3:6] = [-6.5, -7.5, 0.0]
        self.move[6] = 0.75
        self.move[1802] = -2.0

    def test_recovery_differs_from_time_fill_on_either_side(self):
        for side in (1, -1):
            self.r.side = side
            self.r.stop = 5000 - side * 6
            self.r.exit = 5000 - side * 7.5
            p = observe(self.r, self.t, 5000 + side * self.move)
            self.assertFalse(p["checkable"])
            self.assertEqual((p["mfe"], p["mae"]), (0, 7.5))
            self.assertEqual((p["stop_overshoot"], p["stop_delay"]), (-2.5, -5))
            self.assertEqual((p["held_net"], p["held_delta"]), (-13.72, 27.5))
            self.assertTrue(p["touched_entry"] and p["touched_profit"])
            self.assertTrue(p["profit_before_1_5r"])
            self.assertEqual(p["held_mae_r"], 1.25)

    def test_adverse_move_before_and_after_recovery(self):
        self.move[7] = -9.0
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertEqual(p["held_mae_r"], 1.5)
        self.assertTrue(p["profit_before_1_5r"])
        self.move[5] = -9.0
        q = observe(self.r, self.t, 5000 + self.move)
        self.assertTrue(q["touched_profit"])
        self.assertFalse(q["profit_before_1_5r"])

    def test_recovery_only_after_gap_is_censored(self):
        self.t[5:] += 20
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertEqual(p["status"], "interrupted")
        self.assertEqual(p["gap_delta"], 37.5)
        self.assertNotIn("touched_profit", p)
        self.assertNotIn("held_net", p)
        q = observe(self.r, self.t[:5], 5000 + self.move[:5])
        self.assertEqual(q["status"], "missing")

    def test_recovery_must_be_after_fill_and_by_deadline(self):
        self.r.policy = "adaptive_refit"
        self.r.pts, self.r.stop, self.r.max_minutes = 3, 4997, 10
        self.move[5:202] -= 2
        self.move[202] = 1
        self.t[202:] += 1  # A scheduled 606s deadline with a 607s fill.
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertFalse(p["touched_entry"] or p["touched_profit"])
        self.assertEqual(p["held_net"], 1.28)
        self.t[202:] -= 1
        q = observe(self.r, self.t, 5000 + self.move)
        self.assertTrue(q["touched_profit"])

    def test_early_exit_waits_three_seconds_and_can_cost_a_winner(self):
        self.move[3:7] = 0
        self.move[22:26] = [-1, -0.5, 6.25, 5.75]
        self.r.reason = "target"
        self.r.barrier_s, self.r.exit_s = 72, 75
        self.r.exit, self.r.gross = 5005.75, 28.75
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertTrue(p["checkable"] and p["early"])
        self.assertEqual(p["early_delta"], -31.25)
        self.assertEqual((p["mfe"], p["mae"]), (6.25, 1))

    def test_barrier_has_priority_over_early_order(self):
        self.move[3:7] = 0
        self.move[22:24] = [-6.25, -7.5]
        self.r.barrier_s, self.r.exit_s = 66, 69
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertFalse(p["checkable"] or p["early"])
        self.assertEqual(p["early_delta"], 0)

    def test_old_segment_end_clips_recovery(self):
        self.r.date = "2021-06-25"
        offset = 78180
        self.t += offset
        for k in ("trigger", "entry_s", "barrier_s", "exit_s"):
            setattr(self.r, k, getattr(self.r, k) + offset)
        self.move[5:631] -= 2
        self.move[631] = 3  # 80073, after the 80070 time exit.
        p = observe(self.r, self.t, 5000 + self.move)
        self.assertTrue(p["shortened"])
        self.assertFalse(p["touched_entry"] or p["touched_profit"])
        self.assertEqual(p["held_net"], -13.72)

    def test_wrong_recorded_fill_fails(self):
        self.r.exit_s = 15
        with self.assertRaisesRegex(ValueError, "Path mismatch"):
            observe(self.r, self.t, 5000 + self.move)
