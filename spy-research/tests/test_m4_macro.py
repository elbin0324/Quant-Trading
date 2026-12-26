import unittest
from datetime import date

from tools.m4_macro import bls, lagged


class TestMacro(unittest.TestCase):
    def test_prior_common_close_and_ratios(self):
        friday, monday, tuesday = [date(2024, 1, d) for d in (5, 8, 9)]
        v = {friday: 20, monday: 21, tuesday: 999}
        short = {friday: 24, tuesday: 999}
        long = {friday: 25, monday: 26, tuesday: 999}
        rows = list(lagged([v, short, long], friday.replace(day=6), tuesday))
        self.assertEqual(rows, [(day, friday, 20, 24, 25, 1.2, 0.8) for day in (monday, tuesday)])

    def test_missing_and_stale_closes_refused(self):
        day = date(2024, 1, 10)
        for other in (day, date(2024, 1, 5)):
            with self.assertRaises(ValueError):
                list(lagged([{other: 10}] * 3, day, day))

    def test_release_time_ignores_related_series(self):
        def row(name, time):
            return (
                '<td class="date-cell"><p>Friday, January 05, 2024</p></td>'
                f'<td class="time-cell"><p>{time}</p></td>'
                f'<td class="desc-cell"><p><strong>{name}</strong></p></td>'
            )

        text = row("Employment Situation of Veterans", "10:00 AM")
        text += row("Employment Situation", "08:30 AM")
        self.assertEqual(list(bls(text)), [(date(2024, 1, 5), 52200, "EMPLOYMENT")])
