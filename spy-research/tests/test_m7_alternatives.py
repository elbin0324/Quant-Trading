"""Side-dependent runners, interruptions, and setup assignments in exit research."""

import unittest

import numpy as np
import pandas as pd

from tools.m7_alternatives import masks, paths, width


class AlternativeExits(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(0, 5500, 3)
        self.p = np.full(len(self.t), 5000.0)
        self.day = "2025-01-02"

    def test_uncapped_direction(self):
        p = self.p
        p[3:5] += 4
        p[5:7] += 8
        p[7:] += np.where(np.arange(len(p) - 7) % 2, 10.25, 10)
        for sign in (1, -1):
            prices = 5000 + sign * (p - 5000)
            base, fast, up, down = paths(self.day, self.t, prices, 0, 8, 6)
            runner, opposite = (up, down) if sign == 1 else (down, up)
            self.assertEqual((fast["exit_s"], base["exit_s"]), (12, 18))
            self.assertEqual(opposite, base)
            self.assertEqual((runner["exit_s"], runner["reason"]), (5406, "time"))
            self.assertGreater(sign * runner["gross"], sign * base["gross"])

    def test_interruption_after_fast_timeout(self):
        t = self.t.copy()
        t[300:] += 30
        p = self.p
        p[::2] += 0.25
        base, fast, up, down = paths(self.day, t, p, 0, 10, 6)
        self.assertEqual(fast["reason"], "time")
        self.assertEqual(fast["exit_s"], 606)
        self.assertEqual(base["reason"], "gap")
        self.assertEqual(base, up)
        self.assertEqual(base, down)
        self.assertEqual(width(6.25), 3.25)

    def test_setup(self):
        a = pd.DataFrame({"plan": ["reject", "break", "sweep", "retest"]})
        fast, runners = masks(a, "adaptive")
        np.testing.assert_array_equal(fast, [True, False, True, False])
        np.testing.assert_array_equal(~fast, runners)
