"""Replay fixed entries to distinguish a stop touching from its delayed fill."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np

    from quant.m9_exit import replay
    from tools.m9_attribution import observe, summary


def sample(t, moves, method="base", side=1):
    row = SimpleNamespace(
        date="2024-06-10",
        s=0,
        trigger=0,
        trigger_mark=5000,
        lo=4999.5,
        hi=5000.5,
        plan="reject",
        family="rejection",
        atr=1.0,
        z_pts=6.0,
        side=side,
        level="test",
        scenario="normal",
        method=method,
        win_base=20.0,
    )
    p = 5000 + side * np.asarray(moves)
    x = replay(t, p, row)[method]
    vars(row).update(x)
    row.cost = 3.72
    row.net = None if row.gross is None else round(row.gross - row.cost, 2)
    return p, row


@unittest.skipUnless(RESEARCH, "research dependencies")
class Attribution(unittest.TestCase):
    def test_breach_delay_and_recovery_after_large_adverse_move(self):
        t = np.arange(0, 5409, 3)
        moves = t % 2 * 0.25
        moves[3:8] = [2, -6.5, -6.75, -9, 0.75]
        moves[-1] = -1
        for side in (-1, 1):
            p, row = sample(t, moves, side=side)
            x = observe(t, p, row)
            self.assertEqual((x["overshoot"], x["wait"], x["slippage"]), (-2.5, -1.25, -3.75))
            self.assertTrue(x["green"] and x["revisit"] and x["newly_15"])
            self.assertFalse(x["green_first"])
            self.assertEqual((x["held_net"], x["delta"]), (-8.72, 28.75))
            a = summary([x])
            self.assertEqual(a["stops"]["continuous"]["losing"], 1)
            self.assertEqual(a["losses"]["half_target"], 0)
            self.assertEqual(a["losses"]["half_win"], 1)
            row.exit += 0.25
            with self.assertRaises(ValueError):
                observe(t, p, row)

    def test_recovery_cutoff_and_discontinuities(self):
        t = np.arange(0, 5412, 3)
        t[-2] += 1
        moves = t % 2 * 0.25 - 1.5
        moves[:5] = [0, 0, 0, -6, -6]
        moves[-2:] = 2
        x = observe(t, *sample(t, moves))
        self.assertFalse(x["revisit"] or x["green"])
        self.assertEqual((x["due"], x["held_s"], x["held_net"]), (5406, 5407, 6.28))
        t[7:] += 12
        gap = observe(t, *sample(t, moves))
        missing = observe(t[:6], *sample(t[:6], moves[:6]))
        b = summary([gap, missing])
        self.assertEqual(b["stops"]["status"], dict(interrupted=1, missing=1))
        self.assertEqual(b["stops"]["continuous"]["n"], 0)
        self.assertIsNone(b["stops"]["continuous"]["worst"])

    def test_target_delay_can_conceal_a_stop(self):
        t = np.array([0, 6, 9, 10, 12, 13, 15])
        for side in (1, -1):
            x = observe(t, *sample(t, [0, 0, 6, -6, 4, -7, 3], side=side))
            self.assertEqual((x["exit_s"], x["net"]), (12, 16.28))
            self.assertEqual((x["alt_reason"], x["alt_s"], x["alt_net"]), ("stop", 13, -38.72))
            a = summary([x])["targets"]["without_target"]
            self.assertEqual((a["lost_winners"], a["change"]), (1, -55))

    def test_quick_without_target_keeps_ten_minute_deadline(self):
        t = np.arange(0, 630, 3)
        moves = t % 2 * 0.25
        moves[3:5] = [3, 4]
        moves[t == 606] = 1.25
        moves[t >= 609] = -7
        for side in (1, -1):
            x = observe(t, *sample(t, moves, method="quick", side=side))
            self.assertEqual((x["alt_s"], x["alt_reason"], x["alt_net"]), (606, "time", 2.53))
            self.assertIsNone(x["forecast_win"])
            y = observe(t[:8], *sample(t[:8], moves[:8], method="quick", side=side))
            self.assertEqual(y["alt_reason"], "unresolved")
            a = summary([x, y])["targets"]
            self.assertEqual((a["n"], a["without_target"]["n"]), (2, 1))

    def test_sparse_or_no_fills(self):
        for orders in ([], [dict(reason="cancel"), dict(reason="unresolved")]):
            a = summary(orders, examples=True)
            self.assertEqual((a["n"], a["net"], a["examples"]), (0, 0, {}))


if __name__ == "__main__":
    unittest.main()
