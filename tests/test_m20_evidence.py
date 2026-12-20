"""Historical ledger schema tests with artificial V15–17 derivative rows only."""

import unittest

from tools.m20_evidence import settled, summarize

DAY = "2025-04-07"


def position(side, path):
    row = dict(
        date=DAY,
        s="100",
        side=str(side),
        scenario="stress",
        entry_s="112",
        entry="5000",
        exit_s="312",
        exit=str(5000 + side * 2),
        net="3.78",
        risk="106.22",
        reason="time" if path == "early" else "stop",
    )
    timing = {}
    if path == "clock":
        row["pts"] = "20"
        prefix = "z_long_" if side == 1 else "z_short_"
    else:
        row.update(path=path, d="1", cross_in_transit="False")
        timing.update(level="5000", visit="5000", excursion="40", z_entry_s="112", z_entry="5000")
        prefix = path + ("_z_follow_" if side == 1 else "_z_fade_")
    if path == "early":
        timing.update(
            trigger="300",
            mark=str(5000 - side * 20),
            rule=str(-side),
            z_split=row["exit"],
            z_split_s=row["exit_s"],
            z_split_low="4977",
            z_split_high="5025",
        )
    more = {
        prefix + "trigger": "300",
        prefix + "mark": str(5000 - side * 20),
        prefix + "exit": row["exit"],
        prefix + "exit_s": row["exit_s"],
        prefix + "low": "4977",
        prefix + "high": "5025",
    }
    return row, timing, more


class Exposure(unittest.TestCase):
    def test_inclusive_extrema_on_both_sides_and_all_ledger_schemas(self):
        for path in ("early", "bridge", "wide", "clock"):
            for side in (-1, 1):
                with self.subTest(path=path, side=side):
                    trade = settled(*position(side, path))
                    self.assertEqual(trade["cause"], "stop")
                    self.assertEqual(trade["net_usd"], 3.78)
                    self.assertEqual(trade["mae_usd"], 121.22 if side == 1 else 131.22)
                    self.assertEqual(trade["worst_mark"], 4977 if side == 1 else 5025)

    def test_per_session_trough_uses_only_prior_settlements(self):
        first = settled(*position(1, "early"))
        first.update(net_usd=-180, mae_usd=180)
        for excursion, n in ((120, 0), (120.01, 1)):
            second = dict(
                first, contact_s=700, entry_s=712, exit_s=1300, net_usd=100, mae_usd=excursion
            )
            stats = summarize([first, second], [DAY, "2025-04-08"])
            self.assertEqual(stats["worst_day_usd"], -80)
            self.assertEqual(stats["worst_settled_intraday_usd"], -180)
            self.assertEqual(stats["days_settled_beyond_300"], 0)
            self.assertEqual(stats["days_marked_beyond_300"], n)
            self.assertEqual(stats["interim_beyond_120"], 1 + n)
            self.assertEqual(stats["worst_marked_intraday_usd"], -180 - excursion)

    def test_empty_book_and_corruption(self):
        self.assertIsNone(summarize([], [DAY])["max_mae_usd"])
        order, timing, more = position(-1, "clock")
        trade = settled(order, timing, more)
        with self.assertRaises(AssertionError):
            summarize([trade, trade], [DAY])
        more["z_short_high"] = "4999"
        with self.assertRaises(AssertionError):
            settled(order, timing, more)


if __name__ == "__main__":
    unittest.main()
