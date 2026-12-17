import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant.sp_sec_sim import simulate


DAY, CASH, NEXT = DAYS = ["2024-03-08", "2024-03-11", "2024-03-12"]


def panel(n):
    marks = np.tile([2100, 400, 3, 400, 400.10, 401, 400.80], (n, 1))
    marks[:, 0] += 90 * np.arange(n)
    return np.full(n, DAY), marks, np.full(n, 2.0)


@unittest.skipUnless(RESEARCH, "requires the research extra")
class SecondsSimulation(unittest.TestCase):
    def test_cash_days_fees_and_unchanged_stress_hurdle(self):
        dates, marks, scores = panel(3)
        # At USD 400 one bp is USD 4. The reference hurdle is USD 5.84.
        scores[:] = [1.459, 1.46, -1.46]
        marks[2, 4] = 399.90
        daily, (long, short), missing = simulate(DAYS, dates, marks, scores)
        self.assertEqual(daily, {DAY: 10.32, CASH: 0.0, NEXT: 0.0})
        self.assertEqual(list(daily), DAYS)
        self.assertFalse(missing)
        self.assertEqual(
            long,
            dict(
                date=DAY,
                time="10:06:30",
                entry_time="10:06:36",
                exit_time="10:07:36",
                side=1,
                forecast_bp=1.46,
                spot=400,
                entry=400.01,
                exit=400.09,
                gross=10,
                fees=2.84,
                impact=2,
                net=5.16,
                notional=40001,
            ),
        )
        self.assertEqual((short["side"], short["entry"], short["exit"]), (-1, 399.99, 399.91))
        stress, ledger, missing = simulate(DAYS, dates, marks, scores, friction=0.02)
        self.assertEqual([row["time"] for row in ledger], [long["time"], short["time"]])
        self.assertEqual([row["impact"] for row in ledger], [4, 4])
        self.assertEqual(stress[DAY], 6.32)
        self.assertFalse(missing)

    def test_delay_uses_only_shifted_legs_at_last_decision(self):
        dates, marks, scores = panel(1)
        marks[0, 0] = 22800
        marks[:, 3:5] = np.nan
        daily, (trade,), missing = simulate(DAYS, dates, marks, -scores, delayed=True)
        self.assertFalse(missing)
        self.assertEqual(daily[DAY], 15.15)
        self.assertEqual((trade["entry"], trade["exit"]), (400.99, 400.81))
        self.assertEqual((trade["entry_time"], trade["exit_time"]), ("15:50:09", "15:51:09"))

    def test_missing_leg_halts_only_after_selection_and_preserves_realized_net(self):
        for column, reason in [(3, "missing_entry"), (4, "missing_exit")]:
            with self.subTest(column=column):
                dates, marks, scores = panel(5)
                dates[-1], marks[-1, 0] = NEXT, 2100
                scores[0] = 0
                marks[[0, 2], column] = np.nan
                daily, ledger, missing = simulate(DAYS, dates, marks, scores)
                self.assertEqual([row["date"] for row in ledger], [DAY, NEXT])
                self.assertEqual(daily, {DAY: 5.16, CASH: 0.0, NEXT: 5.16})
                (attempt,) = missing
                self.assertEqual((attempt["time"], attempt["reason"]), ("10:08:00", reason))
                self.assertNotIn("net", attempt)
                json.dumps([daily, ledger, missing], allow_nan=False)
                _, delayed, problems = simulate(DAYS, dates, marks, scores, delayed=True)
                self.assertEqual(len(delayed), 4)
                self.assertFalse(problems)

    def test_five_attempt_cap_resets_next_session(self):
        dates, marks, scores = panel(8)
        dates[-1], marks[-1, 0] = NEXT, 2100
        scores[0] = 0
        marks[6, 4] = np.nan
        daily, ledger, missing = simulate(DAYS, dates, marks, scores)
        self.assertEqual(len(ledger), 6)
        self.assertEqual(daily, {DAY: 25.80, CASH: 0.0, NEXT: 5.16})
        self.assertFalse(missing)

    def test_inclusive_realized_daily_loss_stop_in_each_scenario(self):
        dates, marks, scores = panel(4)
        dates[-1], marks[-1, 0] = NEXT, 2100
        marks[:2, 4] = 399.5484  # Two USD 50 losses after charges.
        daily, ledger, _ = simulate(DAYS, dates, marks, scores)
        self.assertEqual(daily, {DAY: -100.0, CASH: 0.0, NEXT: 5.16})
        self.assertEqual(len(ledger), 3)
        marks[:2, 4] += 0.01
        base, _, _ = simulate(DAYS, dates, marks, scores)
        stressed, _, _ = simulate(DAYS, dates, marks, scores, friction=0.02)
        self.assertEqual(base[DAY], -92.84)
        self.assertEqual(stressed[DAY], -102)

    def test_reject_bad_calendar_and_decision_order_even_below_threshold(self):
        dates, marks, scores = panel(2)
        scores[:] = 0
        for calendar, days in [
            (DAYS[::-1], dates),
            ([DAY, DAY], dates),
            ([CASH], dates),
            (DAYS, np.array([NEXT, DAY])),
        ]:
            with self.subTest(calendar=calendar, dates=days), self.assertRaises(ValueError):
                simulate(calendar, days, marks, scores)
        for times in ([2190, 2100], [2100, 2100], [2100, 2106], [2100, 22890]):
            marks[:, 0] = times
            with self.subTest(times=times), self.assertRaises(ValueError):
                simulate(DAYS, dates, marks, scores)
