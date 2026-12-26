"""One frozen external clock, different sampling, no retimed level detection."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

HAS_RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from tools.m18_source import price, rebuild, study, validate

DAY = "2026-03-10"
S = 3600


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class AlternativeSource(unittest.TestCase):
    @staticmethod
    def tape():
        t = np.arange(S - 2, S + 610, 3)
        p = 5000 + np.arange(len(t)) % 2 * 0.25
        p[t == S + 7] = 5000.0
        p[t == S + 19] = 5003.0
        p[t == S + 601] = 4998.0
        return t, p

    def test_frozen_timing_and_triggers(self):
        t, p = self.tape()
        for d in (1, -1):
            x = price(DAY, t, p, S, d, 6, 5002.0, S + 11)
            self.assertEqual((x["entry_s"], x["entry_ticks"]), (S + 7, -8))
            self.assertEqual((x["early_s"], x["early_gross"]), (S + 19, 15 * d))
            self.assertEqual((x["fixed_s"], x["fixed_gross"]), (S + 601, -10 * d))
            for trigger in (np.nan, S + 594, S + 999):
                y = price(DAY, t, p, S, d, 6, 5002.0, trigger)
                self.assertEqual((y["early_s"], y["early_gross"]), (S + 601, -10 * d))

    def test_entry_gap_and_canceled_orders(self):
        t, p = self.tape()
        self.assertEqual(price(DAY, t[1:], p[1:], S, 1, 6, 5000.0, None)["fixed_reason"], "missing")
        t[0] = S - 11
        self.assertEqual(price(DAY, t, p, S, 1, 6, 5000.0, None)["fixed_reason"], "missing")
        t, p = self.tape()
        t[t >= S + 10] += 20
        x = price(DAY, t, p, S, 1, 6, 5000.0, S + 2)
        self.assertEqual((x["early_reason"], x["fixed_reason"]), ("gap", "gap"))
        self.assertEqual(x["fixed_s"], S + 30)
        y = price(DAY, t, p, S, 1, 12, 5000.0, S + 2)
        self.assertEqual((y["early_reason"], y["fixed_reason"]), ("cancel", "cancel"))
        self.assertEqual(y["fixed_gross"], 0.0)

    def test_late_unresolved_cannot_erase_known_early_exit(self):
        t, p = self.tape()
        x = price(DAY, t[:10], p[:10], S, 1, 6, 5000.0, S + 11)
        self.assertEqual((x["early_gross"], x["early_reason"]), (15, "time"))
        self.assertEqual((x["fixed_gross"], x["fixed_reason"]), (None, "unresolved"))

    def test_no_substitution_for_missing_original(self):
        t, p = self.tape()
        q = pd.DataFrame(
            [
                dict(
                    date=DAY,
                    s=S,
                    d=1,
                    delay=6,
                    visit=5002.0,
                    exact=0,
                    original=np.nan,
                    trigger=S + 11,
                ),
                dict(
                    date=DAY,
                    s=S,
                    d=1,
                    delay=12,
                    visit=5002.0,
                    exact=1,
                    original=5.0,
                    trigger=S + 11,
                ),
            ]
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            absent = study([DAY], q, rebuild(q, folder))
            self.assertEqual(absent["normal"]["all"]["fixed"]["missing"], 1)
            np.save(folder / f"{DAY}.npy", np.column_stack((t, p, p, p, p)))
            marks = rebuild(q, folder)
        report = study([DAY], q, marks)
        self.assertEqual(report["normal"]["missing"]["fixed"]["gross"], -10.0)
        self.assertEqual(report["normal"]["exact"]["contacts"], 0)
        self.assertIsNone(report["normal"]["missing"]["paired"]["original"])
        self.assertEqual(report["stress"]["exact"]["paired"]["original"], 5.0)
        self.assertTrue(pd.isna(q.original.iat[0]))
        for bad in (
            marks.assign(fixed_s=S + 6030),
            marks.assign(early_gross=0),
            marks.assign(entry_s=S + 2),
            marks.assign(exact=1),
            marks.assign(fixed_ticks=1.2),
        ):
            with self.assertRaises(ValueError):
                validate(q, bad)
