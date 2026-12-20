"""Small controlled checks for the V15 sampling-frequency pilot."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m15_cadence_compare as pilot


def row(arm, **kwargs):
    v = dict(
        arm=arm,
        date="2026-04-14",
        s=120,
        d=-1,
        stage=1,
        visit_s=120,
        visit=5000,
        level=5000,
        pivot_s=60,
        excursion=4,
        b=2,
        p0=0.5,
        p_hit=0.52,
        direct_gross=0.5,
        hit_gross=0.4,
        direct_side=0,
        hit_side=0,
        trigger=150,
        q_result="break",
        mes_entry=5000,
        mes_split=4997.75,
    )
    for prefix, delay in [("n", 6), ("z", 12)]:
        for key, value in dict(
            entry_s=120 + delay,
            entry=5000,
            split=4998,
            split_s=150 + delay,
            split_reason="time",
            gross=10,
        ).items():
            v[prefix + "_" + key] = value
    return v | kwargs


@unittest.skipUnless(RESEARCH, "research extra")
class CadenceTests(unittest.TestCase):
    def test_symmetric_unique_match_and_unmatched(self):
        one = pd.DataFrame([row("one", pivot_s=58), row("one", pivot_s=61)])
        three = pd.DataFrame([row("three"), row("three", level=5001)])
        i, j, d = pilot.match(one, three)
        self.assertEqual((len(i), len(j)), (0, 0))
        self.assertEqual(d["ambiguous_one"], 2)
        self.assertEqual(d["ambiguous_three"], 1)
        self.assertEqual(d["no_one_counterpart"], 1)
        i, j, d = pilot.match(one.iloc[:1], three)
        self.assertEqual((i.tolist(), j.tolist()), ([0], [0]))
        self.assertEqual(d["ambiguous_one"], 0)

    def test_crossing_change_and_missing_micro(self):
        later = row("three", mes_entry=np.nan)
        earlier = row(
            "locked",
            trigger=125,
            q_result="reject",
            n_split_s=131,
            n_split=5002,
            n_gross=-10,
            mes_split=5002,
        )
        result = pilot.study(pd.DataFrame([row("one"), later, earlier]))
        fixed = result["fixed_visit"]
        self.assertEqual(fixed["rows"], 1)
        self.assertEqual(fixed["opposite"], 1)
        self.assertEqual(fixed["earlier_over_2s"], 1)
        self.assertEqual(fixed["transitions"], {"reject": {"break": 1}})
        self.assertEqual(fixed["n"]["one_net"], -13.72)
        self.assertEqual(fixed["n"]["entry_change"], 0)
        self.assertEqual(fixed["n"]["exit_change"], -20)
        self.assertEqual(fixed["ordinary_mes"]["paired"], 0)
        self.assertEqual(result["locked"]["n"]["by_entry"], 1)

    def test_no_invented_exit_and_frozen_forecast(self):
        missing = row(
            "locked",
            trigger=np.nan,
            q_result="unknown",
            n_split_reason="unresolved",
            n_split=np.nan,
            n_split_s=np.nan,
            n_gross=np.nan,
            mes_split=np.nan,
        )
        frame = pd.DataFrame([row("one"), row("three"), missing])
        result = pilot.study(frame)
        self.assertEqual(result["locked"]["n"]["known"], 0)
        self.assertIsNone(result["locked"]["n"]["mean_net"])
        self.assertEqual(result["fixed_visit"]["n"]["paired"], 0)
        frame.loc[frame.arm.eq("locked"), "p_hit"] = 0.6
        with self.assertRaises(ValueError):
            pilot.study(frame)

    def test_mismatched_settlement_or_micro_tick(self):
        with self.assertRaises(ValueError):
            pilot.inspect(pd.DataFrame([row("three", n_gross=-10)]))
        with self.assertRaises(ValueError):
            pilot.inspect(pd.DataFrame([row("one", mes_entry=5000.1)]))
