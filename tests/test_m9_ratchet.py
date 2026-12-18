"""Synthetic ES paths for three staged targets and moving stops."""

import unittest
from importlib.util import find_spec

from tests.test_m9_exit import REF, offer

RESEARCH = find_spec("numpy") is not None
if RESEARCH:
    import numpy as np

    from quant.m9_exit import replay
    from quant.m9_ratchet import ratchets
    from quant.m9_three import combine


def examples(moves, *, times=None, side=1, delay=6):
    t = np.arange(len(moves)) * 3 if times is None else np.asarray(times)
    p = REF + side * np.asarray(moves, dtype=float)
    row = offer(side=side)
    plans = replay(t, p, row, delay)
    fee = 372 if delay == 6 else 622
    output = ratchets(t, p, row, plans, delay, fee)
    for legs in output.values():
        combine(t, p, row, legs, fee)
    return output


def outcome(leg):
    return leg["reason"], leg["barrier_s"], leg["exit_s"], leg["gross"]


@unittest.skipUnless(RESEARCH, "research dependencies")
class Ratchets(unittest.TestCase):
    def test_second_fill_arms_trail_and_steps(self):
        for side in (-1, 1):
            # A jump to +12 sends both targets. Their sale at +6 initializes
            # the new peak, ignoring the earlier trigger price.
            paths = examples([0, 0, 0, 12, 6, 5, 8, 6, 5, 3, 2], side=side)
            a, b, last = paths["step"]
            self.assertEqual(outcome(a), ("target", 9, 12, 30))
            self.assertEqual(outcome(b), outcome(a))
            self.assertEqual(outcome(last), ("lock", 27, 30, 10))
            self.assertEqual(outcome(paths["trail"][2]), ("trail", 21, 24, 25))
            self.assertEqual(outcome(paths["early"][2]), ("trail", 12, 15, 25))
            self.assertEqual(paths["trail"][2]["intra_drawdown"], 35)

    def test_first_fill_can_lose_and_still_arm_both(self):
        for side in (-1, 1):
            paths = examples([0, 0, 0, 3, -1, 2, 6, 7], side=side)
            for method in ("step", "trail"):
                a, b, c = paths[method]
                self.assertEqual(outcome(a), ("target", 9, 12, -5))
                self.assertEqual(outcome(b), ("lock", 12, 15, 10))
                self.assertEqual(outcome(c), outcome(b))

    def test_early_cover_before_any_sale(self):
        paths = examples([0, 0, 0, 2, 0.75, -2, -4, -6])
        for leg in paths["early"]:
            self.assertEqual(outcome(leg), ("lock", 12, 15, -10))
        for leg in paths["step"]:
            self.assertEqual(outcome(leg), ("stop", 18, 21, -30))

    def test_under_stress_preserve_pending_sale(self):
        # Second target ordered at 18, before the first target fills at
        # 21. Only the third contract can now submit the fee-cover stop.
        paths = examples([0, 0, 0, 0, 0, 3, 6, 1.25, 3, -1], delay=12)
        a, b, c = paths["step"]
        self.assertEqual(outcome(a), ("target", 15, 21, 6.25))
        self.assertEqual(outcome(b), ("target", 18, 24, 15))
        self.assertEqual(outcome(c), ("lock", 21, 27, -5))

    def test_pending_original_stops_win(self):
        paths = examples([0, 0, 0, 0, 0, 3, -5, 1, 2], delay=12)
        for method, (a, b, c) in paths.items():
            self.assertEqual(outcome(a), ("target", 15, 21, 5))
            kind = "lock" if method == "early" else "stop"
            self.assertEqual(outcome(b), (kind, 18, 24, 10))
            self.assertEqual(outcome(c), outcome(b))

    def test_stale_gap_missing_and_cancel(self):
        for leg in examples([0, 0])["early"]:
            self.assertEqual(leg["reason"], "cancel")
        gap = examples([0, 0, 3, 0.75, -8], times=[0, 6, 9, 12, 25])
        for _, b, c in gap.values():
            self.assertEqual(outcome(b), ("gap", 12, 25, -40))
            self.assertEqual(outcome(c), outcome(b))
        paths = examples([0, 0, 0, 3, 0.75])
        self.assertEqual(outcome(paths["trail"][2]), ("unresolved", 12, 82800, None))
        frozen = examples([0, 0, 0, 3, 4] + [4] * 61 + [-12])
        for _, b, c in frozen.values():
            self.assertEqual(outcome(b), ("gap", None, 198, -60))
            self.assertEqual(outcome(c), outcome(b))

    def test_delayed_sale_races_deadline(self):
        for remaining in (2, 3):
            t = np.unique(np.r_[np.arange(0, 5407, 3), 5406 - remaining])
            move = np.where(np.arange(len(t)) % 2, 0.25, 0)
            move[t == 9] = 3
            move[t >= 12] = np.where(t[t >= 12] % 2, 2, 2.25)
            move[t >= 5406 - remaining] = 0
            path = examples(move, times=t)["step"][2]
            self.assertEqual(
                outcome(path), ("lock" if remaining == 3 else "time", 5406 - remaining, 5406, 0)
            )
