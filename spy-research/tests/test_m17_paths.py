"""Controlled half-hour replay tests with sparse, interrupted and mirrored tapes."""

import unittest
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(x) for x in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m17_paths import HOLD, KEY, paths
    from tools.m13_challenge import Months
    from tools.m17_paths import _controls, _delay, selected, validate

DAY = "2024-04-01"
S = 3600


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SlotPaths(unittest.TestCase):
    def tape(self, changes=None, *, s=S, day=DAY):
        offset = np.arange(-1, 1820, 3)
        raw = np.column_stack((offset + s, 5000 + np.arange(len(offset)) % 2 * 0.25))
        for t, pts in (changes or {}).items():
            raw[offset == t, 1] = 5000 + pts
        q = pd.DataFrame([dict(date=day, s=s, mark_s=s - 1, mark=5000.0, pts=4.0, es_return=0.0)])
        return raw, q

    def priced(self, raw, q):
        p = paths(q.date.iat[0], raw, q)
        validate(q, p)
        return q.join(p.drop(columns=KEY))

    def test_absolute_clock_and_frozen_fill_stop(self):
        x = self.priced(*self.tape({2: -8, 8: 1, 14: -1, HOLD: 0.5})).iloc[0]
        self.assertEqual((x.n_entry_s, x.z_entry_s), (S + 8, S + 14))
        self.assertEqual((x.n_long_stop, x.z_long_stop), (4997, 4995))
        self.assertEqual((x.n_long_reason, x.z_short_reason), ("time", "time"))
        self.assertEqual((x.n_long_exit_s, x.z_short_exit_s), (S + HOLD, S + HOLD))
        self.assertEqual((x.n_long_gross, x.z_short_gross), (-2.5, -7.5))
        self.assertTrue(pd.isna(x.n_long_trigger))

    def test_stop_monitoring_and_delay_on_both_sides(self):
        for direction, leg in ((1, "long"), (-1, "short")):
            raw, q = self.tape(
                {8: 0, 14: 0, 17: -4 * direction, 20: 0, 23: -5 * direction, 29: -2 * direction}
            )
            x = self.priced(raw, q).iloc[0]
            for prefix, delay, pnl in (("n", 6, -25), ("z", 12, -10)):
                name = f"{prefix}_{leg}_"
                self.assertEqual(
                    (x[name + "trigger"], x[name + "mark"]), (S + 17, 5000 - 4 * direction)
                )
                self.assertEqual((x[name + "reason"], x[name + "exit_s"]), ("stop", S + 17 + delay))
                self.assertEqual(x[name + "gross"], pnl)

    def test_deadline_tie_and_maximum_continuous_gap(self):
        raw, q = self.tape({8: 0, HOLD - 6: -4})
        a = self.priced(raw, q).iloc[0]
        self.assertEqual(
            (a.n_long_trigger, a.n_long_reason, a.n_long_exit_s), (S + HOLD - 6, "time", S + HOLD)
        )
        raw[raw[:, 0] == S + HOLD - 3, 0] += 2
        raw = raw[(raw[:, 0] < S + HOLD) | (raw[:, 0] >= S + HOLD + 9)]
        b = self.priced(raw, q).iloc[0]
        self.assertEqual((b.n_short_reason, b.n_short_exit_s), ("time", S + 1799))
        raw[raw[:, 0] == S + 1799, 0] += 1
        c = self.priced(raw, q).iloc[0]
        self.assertEqual((c.n_short_reason, c.n_short_exit_s), ("gap", S + 1800))

    def test_interruption_before_one_fill_and_after_the_other(self):
        raw, q = self.tape({8: 0, 11: -4, 14: -6})
        raw[raw[:, 0] >= S + 14, 0] += 15
        x = self.priced(raw, q)
        self.assertEqual((x.n_long_reason.iat[0], x.z_long_reason.iat[0]), ("gap", "cancel"))
        self.assertEqual((x.n_long_exit_s.iat[0], x.z_long_exit_s.iat[0]), (S + 29, S + 29))
        report = _delay(x, Months([DAY], x.date), pd.Series([1]))
        self.assertEqual(report["paired_fills"], 0)
        self.assertEqual(report["totals"]["cancellation_gross"], 30)
        self.assertEqual(report["totals"]["cancellation_fee"], 3.72)
        self.assertEqual(report["totals"]["net_change"], 33.72)

    def test_unpriced_outcome_and_flat_momentum(self):
        raw, q = self.tape({8: 0, 11: 4, 17: 5})
        x = self.priced(raw[:7], q)
        self.assertTrue(pd.isna(x.n_long_gross.iat[0]))
        self.assertEqual(x.n_short_gross.iat[0], -25)
        months = Months([DAY], x.date)
        c = _controls(x, months, x.pts.gt(0), "n")
        self.assertEqual(c["paired"]["n"], 0)
        self.assertEqual(c["momentum"]["counts"], {"pass": 1})
        self.assertEqual(selected(x, "n", pd.Series([0])).net.iat[0], 0)
        self.assertEqual(_delay(x, months, pd.Series([-1]))["paired"]["n"], 0)

    def test_delayed_fill_decomposition(self):
        x = self.priced(*self.tape({8: 1, 14: 0, 17: -3, 23: -4, 35: 0.25, HOLD: 1}))
        result = _delay(x, Months([DAY], x.date), pd.Series([1]))
        t = result["totals"]
        self.assertEqual((result["changed_exit"], result["changed_reason"]), (1, 0))
        self.assertEqual((t["entry_change"], t["exit_change"], t["higher_fee"]), (5, 21.25, -2.5))
        self.assertEqual(t["net_change"], 23.75)

    def test_first_and_last_authorized_clocks(self):
        with self.assertRaises(ValueError):
            self.priced(*self.tape(s=79200, day="2021-06-25"))
        self.priced(*self.tape(s=79200, day="2021-06-28"))
        raw, q = self.tape()
        for bad in (
            pd.concat([q, q]),
            q.assign(mark_s=S),
            q.assign(mark=5001),
            q.assign(s=S + 1),
            q.assign(pts=3.75),
            q.assign(pts=4.1),
        ):
            with self.assertRaises(ValueError):
                paths(DAY, raw, bad)
        stale = raw.copy()
        stale[0, 0] = S - 7
        with self.assertRaises(ValueError):
            paths(DAY, stale, q.assign(mark_s=S - 7))
        with self.assertRaises(ValueError):
            validate(q, paths(DAY, raw, q).assign(n_long_gross=999))
