"""Deterministic examples of the range order, uncertain fills and paired controls."""

import unittest
from importlib.util import find_spec
from itertools import product

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m18_passive as p

S = 59400
T = S // 60
DAY = "2024-04-01"


def bars():
    a = np.full((1380, 4), 101.0)
    a[T - 31] = [101, 105, 100, 101]
    a[T - 1] = [101, 125, 89, 125]
    a[T, 2] = 100
    a[T + 5, 2] = 91
    a[T + 15] = [102, 109, 99, 107]
    return a


def watch(a):
    return p.opportunity(DAY, "MESM4", a, S)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class PassiveTest(unittest.TestCase):
    def test_prior_signal_embargo_expiry_and_exit_open(self):
        a = bars()
        row = watch(a)
        self.assertEqual((row["level"], row["side"]), (100, 1))
        self.assertEqual((row["near_limit"], row["far_limit"]), (100.5, 99.5))
        self.assertEqual(
            (row["real_now"], row["near_now"], row["far_now"]), ("may", "must", "none")
        )
        self.assertEqual((row["market_gross"], row["real_gross"]), (5, 10))
        a[T - 1] = np.nan
        a[T + 5 : T + 15] = np.nan
        a[T + 15, 1:] = 999
        self.assertEqual(row, watch(a))
        a[T + 15, 0] = 99
        after = watch(a)
        self.assertEqual(after["real_gross"], -5)
        self.assertEqual(after["real_now"], "may")

    def test_freeze_side_before_open_and_idle_ties(self):
        a = bars()
        a[T, 0] = 104.75
        self.assertEqual((watch(a)["level"], watch(a)["side"]), (100, 1))
        a[T, 0] = 100.50
        self.assertEqual(watch(a)["status"], "crossed")
        a[T - 2, 3] = 102.5
        self.assertEqual(watch(a)["status"], "tie")
        a[T - 2, 3] = 100
        self.assertEqual(watch(a)["status"], "outside")
        a[T - 2, 3] = 105
        self.assertEqual(watch(a)["status"], "outside")
        with self.assertRaises(ValueError):
            p.orders(1, 100, 100.5, 99, 100, 105)

    def test_missing_never_silently_becomes_a_losing_or_idle_order(self):
        for offset, status in [
            (-31, "prior_gap"),
            (-2, "prior_gap"),
            (0, "open_gap"),
            (4, "window_gap"),
            (15, "exit_gap"),
        ]:
            a = bars()
            a[T + offset] = np.nan
            result = watch(a)
            self.assertEqual(result["status"], status)
            self.assertNotIn("market_gross", result)
        a = bars()
        a[T, 0] = 100.5
        a[T + 4] = np.nan
        self.assertEqual(watch(a)["status"], "crossed")

    def test_delayed_first_minute_and_later_trade_through(self):
        a = bars()
        a[T, 2] = 99.75
        row = watch(a)
        self.assertEqual((row["real_now"], row["real_delay"]), ("must", "may"))
        a[T + 4, 2] = 100
        self.assertEqual(watch(a)["real_delay"], "may")
        a[T + 4, 2] = 99.75
        self.assertEqual(watch(a)["real_delay"], "must")
        a[T, 2] = 100
        self.assertEqual(watch(a)["real_now"], "must")
        a[T + 4, 2] = 99.25
        row = watch(a)
        self.assertEqual(row["far_delay"], "must")
        self.assertEqual(row["near_gross"] + row["far_gross"], 2 * row["real_gross"])

    def test_mirror(self):
        a = bars()
        x, y = watch(a), watch(200 - a[:, [0, 2, 1, 3]])
        self.assertEqual((x["side"], y["side"]), (1, -1))
        self.assertEqual(x["market_gross"], y["market_gross"])
        for k in p.SHIFTS:
            self.assertEqual(x[k + "_limit"] + y[k + "_limit"], 200)
            for field in ("gross", "now", "delay"):
                self.assertEqual(x[k + "_" + field], y[k + "_" + field])

    def test_bounds_against_exhaustive_queue_choices(self):
        rows = []
        for i, (price, fill) in enumerate([(102, 99.75), (102, 100), (99, 100), (109, 101)]):
            a = bars()
            a[T + 15, 0] = price
            a[T, 2] = fill
            rows.append(dict(watch(a), s=p.GRID[i]))
        a = bars()
        a[T - 2, 3] = 102.5
        rows.append(dict(watch(a), s=p.GRID[4]))
        a[T - 31] = np.nan
        rows.append(dict(watch(a), s=p.GRID[5]))
        frame = pd.DataFrame(rows, columns=p.COLUMNS)
        result = p.study(frame)
        self.assertEqual(result["coverage"]["supported"], 5)
        book = result["scenarios"]["now"]["2.47"]
        real = book["real"]
        self.assertEqual((real["must"], real["may"], real["none"]), (1, 2, 1))
        choices = [round(7.53 + 7.53 * i - 7.47 * j, 2) for i, j in product((0, 1), repeat=2)]
        self.assertEqual(real["bounds"], [min(choices), max(choices)])
        self.assertEqual(real["selection_upper"], 7.59)
        self.assertAlmostEqual(real["per_opportunity"][1], max(choices) / 5)
        self.assertEqual(
            book["contrast"]["bounds"],
            [
                round(
                    real["bounds"][i]
                    - 0.5 * (book["near"]["bounds"][1 - i] + book["far"]["bounds"][1 - i]),
                    3,
                )
                for i in (0, 1)
            ],
        )
        for field, value in (
            ("real_now", "may"),
            ("side", -1),
            ("market_gross", 0),
            ("open", 100.1),
        ):
            bad = frame.copy()
            bad.loc[0, field] = value
            with self.assertRaises(ValueError):
                p.study(bad)

    def test_two_tick_placebo_can_have_a_negative_optimistic_premium(self):
        a = bars()
        a[T, 2] = 99.75
        a[T + 15, 0] = 99
        row = watch(a)
        frame = pd.DataFrame([row], columns=p.COLUMNS)
        books = p.study(frame)["scenarios"]["now"]["2.47"]
        self.assertEqual(books["contrast"]["bounds"], [-2.485, -2.485])

    @unittest.skipUnless(find_spec("duckdb"), "private archive loader dependency")
    def test_previous_es_session_leader_no_mes_substitution(self):
        def row(day, symbol, volume):
            return dict(
                ts_event=f"2024-04-0{day}T14:30:00Z",
                symbol=symbol,
                rtype=33,
                publisher=1,
                instrument=1,
                volume=volume,
                open=100,
                high=101,
                low=100,
                close=101,
            )

        raw = pd.DataFrame(
            [
                row(1, "ESU4", 5),
                row(1, "ESM4", 5),
                row(2, "ESU4", 20),
                row(2, "ESM4", 2),
                row(2, "MESM4", 1),
                row(2, "MESU4", 30),
                row(3, "ESM4", 2),
                row(3, "MESM4", 100),
            ]
        )
        first, second = list(p.contracts(raw))
        self.assertEqual(first[:2], ("2024-04-02", "MESM4"))
        self.assertEqual(first[2][T, 0], 100)
        self.assertEqual(second[:2], ("2024-04-03", "MESU4"))
        self.assertTrue(np.isnan(second[2]).all())
        with self.assertRaises(ValueError):
            list(p.contracts(pd.concat([raw, raw.tail(1)])))


if __name__ == "__main__":
    unittest.main()
