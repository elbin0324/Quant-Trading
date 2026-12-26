"""Frozen research thresholds and as-of plan eligibility."""

import unittest
from importlib.util import find_spec

if find_spec("pandas"):
    import pandas as pd

    from quant.m4_revision import add
    from quant.m4_study import choose, hurdles


@unittest.skipUnless(find_spec("pandas"), "research extra")
class SelectionTests(unittest.TestCase):
    def test_continuation_boundary(self):
        candidate = dict(family="break", plan="clock", s=55800, raw=4.0)
        rows = [
            candidate,
            candidate | dict(family="reject"),
            candidate | dict(family="retest"),
            candidate | dict(raw=3.72),
            candidate | dict(s=79200),
            candidate | dict(plan="runner"),
            candidate | dict(s=55799),
        ]
        self.assertEqual(
            add(pd.DataFrame(rows)).revision.tolist(), [4.0, 0.0, 4.0, 0.0, 0.0, 0.0, 0.0]
        )

    def test_insufficient_validation(self):
        first = {"revision": {"normal": dict(net=80, n=300)}}
        val = {"revision": {"normal": dict(net=80, n=29)}}
        allperiod = {"revision": dict(normal=dict(ci=[0.1, 0.3], unresolved=0), fees=dict(net=1))}
        self.assertFalse(choose(first, val, allperiod)["qualified"])
        val["revision"]["normal"]["n"] = 30
        self.assertEqual(choose(first, val, allperiod)["chosen"], "revision")
        allperiod["revision"]["normal"]["unresolved"] = 1
        self.assertFalse(choose(first, val, allperiod)["qualified"])

    def test_all_constraints(self):
        test = {
            k: dict(net=34, unresolved=0)
            for k in ("normal", "delay", "fees", "both", "2025", "2026")
        }
        test["normal"].update(n=100, ci=[0.001, 0.20], drawdown=1200)
        self.assertTrue(all(hurdles(test).values()))
        test["fees"]["net"] = 0
        self.assertFalse(hurdles(test)["stress"])
        test["normal"]["ci"][0] = 0
        self.assertFalse(hurdles(test)["interval"])
