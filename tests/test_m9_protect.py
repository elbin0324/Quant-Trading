"""Runner-only stop rules on synthetic ES marks."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np

    from tools.m9_protect import paths


def run_paths(moves, *, side=1, delay=6, times=None):
    t = np.asarray(times) if times is not None else np.arange(len(moves)) * 3
    p = 5000 + side * np.asarray(moves, dtype=float)
    row = SimpleNamespace(date="2025-01-02", trigger=0, side=side, pts=4)
    return paths(t, p, row, delay, 372 if delay == 6 else 622)


@unittest.skipUnless(RESEARCH, "research dependencies")
class NoTargets(unittest.TestCase):
    def test_no_amendment_before_one_full_s(self):
        for side in (1, -1):
            events = run_paths([0, 0, 0, 3.75, 0.75, -4, -5], side=side)
            for leg in events.values():
                self.assertEqual(leg, events["runners"])
                self.assertEqual((leg["reason"], leg["exit_s"], leg["net"]), ("stop", 18, -86.16))

    def test_distinct_partial_realizations_and_symmetric_shorts(self):
        for side in (1, -1):
            out = run_paths([0, 0, 0, 4, 10, 6, 5, 0.75, 1, -4, -5], side=side)
            a, b, c, d = out.values()
            self.assertEqual([x["gross"] for x in (a, b, c, d)], [-75, 15, 75, 5])
            self.assertEqual((c["reason"], b["reason"], a["reason"]), ("trail", "lock", "stop"))
            self.assertEqual((d["first_s"], d["second_s"], d["exit_s"]), (18, 24, 30))
            self.assertEqual((d["high"], d["intra_drawdown"], d["risk"]), (150, 145, 71.16))
            self.assertEqual((d["net"], d["cost"]), (-6.16, 11.16))
            self.assertEqual(round(3 * d["net"], 2), round(a["net"] + b["net"] + c["net"], 2))

    def test_stress_floor_and_market_delay(self):
        out = run_paths(
            [0, 0, 0, 4, 1.25, -3, -1, -4, -5], times=[0, 6, 12, 15, 18, 21, 24, 27, 33], delay=12
        )
        for k in ("trail", "lock"):
            r = out[k]
            self.assertEqual((r["reason"], r["exit_s"], r["net"]), ("lock", 24, -33.66))
            self.assertEqual((r["risk"], r["cost"]), (78.66, 18.66))

    def test_gaps_and_unresolved(self):
        for r in run_paths([0, 0, 4, 0.75, -6], times=[0, 6, 9, 12, 25]).values():
            self.assertEqual((r["reason"], r["net"]), ("gap", -101.16))
        for r in run_paths([0, 0, 0, 4, 0.75]).values():
            self.assertEqual((r["reason"], r["net"]), ("unresolved", None))
        for r in run_paths([0, 0]).values():
            self.assertEqual((r["reason"], r["net"]), ("cancel", 0))

    def test_timeout_supersedes_late_lock(self):
        t = np.arange(0, 5407, 2)
        p = np.where(t % 4 == 0, 2, 2.25)
        p[t <= 6] = 0
        p[t == 10] = 4
        p[t >= 5404] = 0
        for r in run_paths(p, times=t).values():
            self.assertEqual((r["reason"], r["exit_s"]), ("time", 5406))
