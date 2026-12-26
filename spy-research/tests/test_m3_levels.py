import math
import unittest
from dataclasses import FrozenInstanceError

from quant.m3_levels import CASH, CLOSE, Levels


def references(levels):
    return {name: p for zone in levels.zones() for name, p in zone.members}


def warm(start=120):
    levels = Levels()
    for m in range(start, start + 20):
        levels.push(m, 5000, 5001, 4999, 5000)
    return levels


class LevelTests(unittest.TestCase):
    def test_scale_is_trimmed_and_only_closed_bars_count(self):
        levels = Levels()
        for m in range(19):
            levels.push(m, 5000, 5001, 4999, 5000)
        self.assertEqual(levels.zones(), [])
        levels.push(19, 5000, 5033, 4999, 5000)
        self.assertEqual((levels.atr, levels.band), (2, 0.5))
        before = levels.zones()
        self.assertEqual(references(levels)["range_high"], 5033)
        levels.zones().clear()
        self.assertEqual(levels.zones(), before)
        levels.push(20, 5000, 5070, 4999, 5000)
        self.assertEqual(references(levels)["range_high"], 5070)
        self.assertIn(("range_high", 5033), [x for z in before for x in z.members])
        with self.assertRaises(FrozenInstanceError):
            before[0].price = 4

    def test_strongest_gets_first_choice_and_weak_chain_cannot_move_it(self):
        levels = warm()
        original = levels.zones()
        extra = [
            ("left", 5008, 4),
            ("center", 5008.5, 5),
            ("right", 5009, 4),
            ("neighbor", 5009.25, 3),
        ]
        zones = levels.zones(extra)
        self.assertEqual(zones, levels.zones(extra[::-1]))
        self.assertEqual(levels.zones(), original)
        center = next(z for z in zones if z.primary == "center")
        self.assertEqual((center.price, center.lo, center.hi), (5008.5, 5008, 5009))
        self.assertEqual(dict(center.members), dict((k, p) for k, p, _ in extra[:3]))
        self.assertEqual((center.strength, center.families), (5, 1))
        self.assertIn("center at 5008.50", center.explain())
        neighbor = next(z for z in zones if z.primary == "neighbor")
        self.assertEqual(neighbor.lo, 5009.25)
        for a, b in zip(zones, zones[1:]):
            self.assertLess(a.hi, b.lo)
        for zone in zones:
            self.assertEqual(zone.members[0], (zone.primary, zone.price))
            self.assertTrue(all(zone.lo <= p <= zone.hi for _, p in zone.members))

    def test_fixed_windows_and_running_extrema(self):
        levels = Levels()
        special = {0: 5111, 15: 5002, 16: 5003, CASH - 1: 5004, CASH: 5010}
        special.update({CASH + 15: 5012, CASH + 60: 5014, CLOSE: 5020})
        for m in range(CLOSE + 1):
            levels.push(m, 5000, special.get(m, 5001), 4999, 5000)
            if m == CASH - 2:
                self.assertNotIn("overnight_high", references(levels))
            if m == CASH - 1:
                self.assertNotIn("cash_open", references(levels))
            if m == CASH + 13:
                self.assertNotIn("cash_high", references(levels))
            if m == CASH + 58:
                self.assertNotIn("initial_balance_high", references(levels))
        r = references(levels)
        self.assertEqual(r["opening_high"], 5002)
        self.assertEqual(r["overnight_high"], 5004)
        self.assertEqual(r["cash_high"], 5010)
        self.assertEqual(r["initial_balance_high"], 5012)
        self.assertEqual(r["cash_session_high"], 5014)
        self.assertEqual(r["session_high"], 5020)
        self.assertEqual(r["cash_open"], 5000)
        partial = references(warm(CASH + 1))
        self.assertFalse(
            {"opening_high", "session_high", "cash_open", "cash_high"} & partial.keys()
        )

    def test_clock_hour_and_rolling_ranges_age_differently(self):
        levels = Levels()
        for m in range(120, 180):
            levels.push(m, 5000, {120: 5005, 160: 5003}.get(m, 5001), 4999, 5000)
        names = ("range_high", "range_60_high", "prior_hour_high")
        self.assertEqual([references(levels)[k] for k in names], [5003, 5005, 5005])
        levels.push(180, 5000, 5001, 4999, 5000)
        self.assertEqual([references(levels)[k] for k in names], [5001, 5003, 5005])
        for m in range(181, 240):
            levels.push(m, 5000, 5001, 4999, 5000)
        self.assertEqual([references(levels)[k] for k in names], [5001, 5001, 5001])

    def test_last_tied_pivot_needs_two_right_bars_and_expires(self):
        levels = warm(100)
        for m in (120, 121):
            levels.push(m, 5000, 5003, 4997, 5000)
        for m in range(122, 170):
            levels.push(m, 5000, 5001, 4999, 5000)
            r = references(levels)
            self.assertEqual("swing_high" in r, 123 <= m <= 168)
            self.assertEqual("swing_low" in r, 123 <= m <= 168)
            self.assertEqual("swing_5m_low" in r, m >= 134)
            if m == 134:
                self.assertEqual((r["swing_5m_high"], r["swing_5m_low"]), (5003, 4997))

    def test_vwap_needs_continuous_known_volume_and_positive_total(self):
        levels = Levels()
        for m in range(1, 20):
            levels.push(m, 5000, 5001, 4999, 5000, 1)
        levels.push(20, 5002, 5003, 5001, 5002, 19)
        self.assertEqual(references(levels)["session_vwap"], 5001)
        levels.push(21, 5000, 5001, 4999, 5000, math.nan)
        for m in range(22, CASH + 1):
            levels.push(m, 5000, 5001, 4999, 5000, 0)
        self.assertNotIn("cash_vwap", references(levels))
        levels.push(CASH + 1, 5010, 5011, 5009, 5010, 100)
        self.assertNotIn("session_vwap", references(levels))
        self.assertEqual(references(levels)["cash_vwap"], 5010)
        levels.push(CASH + 2, 5020, 5021, 5019, 5020, None)
        self.assertNotIn("cash_vwap", references(levels))

    def test_averages_wait_for_aligned_complete_bars(self):
        levels = Levels()
        for m in range(1, 60):
            p = 5000 + m // 5 if m < 55 else 5030
            levels.push(m, p, p + 1, p - 1, p)
            r = references(levels)
            if m < 49:
                self.assertNotIn("ema_9_5m", r)
            elif m < 54:
                self.assertEqual((r["ema_9_5m"], r["sma_9_5m"]), (5005, 5005))
            elif m < 59:
                self.assertEqual((r["ema_9_5m"], r["sma_9_5m"]), (5006, 5006))
        self.assertEqual((r["ema_9_5m"], r["sma_9_5m"]), (5010.75, 5009))

    def test_overlap_of_many_averages_has_one_vote(self):
        levels = Levels()
        for m in range(20, CLOSE):
            levels.push(m, 5011, 5015.5, 5009.5, 5012.5)
        zone = next(z for z in levels.zones() if z.price == 5012.5)
        self.assertEqual(len(zone.members), 38)
        self.assertEqual(zone.primary, "ema_21_60m")
        self.assertEqual((zone.strength, zone.families), (2, 1))
        external = levels.zones((("call_wall", 5012.75, 5),))
        focus = next(z for z in external if z.primary == "call_wall")
        self.assertEqual((focus.strength, focus.families), (5.5, 2))
        self.assertEqual(focus.members[0], ("call_wall", 5012.75))
        self.assertIn(("sma_200_5m", 5012.5), focus.members)
        daily = levels.zones((("ema_20_day", 5012.5, 2), ("sma_200_day", 5012.5, 2)))
        cluster = next(z for z in daily if z.price == 5012.5)
        self.assertEqual((cluster.primary, cluster.strength), ("ema_21_60m", 2))
        prior = levels.zones((("prior_day_high", 5015.5, 5), ("prior_week_high", 5015.5, 5)))
        self.assertEqual(next(z.families for z in prior if z.price == 5015.5), 1)

    def test_rounds_and_external_names_remain_identifiable(self):
        levels = warm()
        zones = levels.zones()
        focus = next(z for z in zones if z.price == 5000)
        self.assertEqual(focus.primary, "round_100")
        self.assertEqual(focus.strength, 3.5)
        self.assertIn(("round_25", 4975), [x for z in zones for x in z.members])
        self.assertIn(("round_50", 5050), [x for z in zones for x in z.members])
        for extra in [("", 5000, 3), ("bad", 5000, -1), ("bad", math.nan, 4)]:
            with self.assertRaises(ValueError):
                levels.zones((extra,))

    def test_invalid_or_discontinuous_ohlc_is_rejected(self):
        levels = warm()
        for m in (139, 140.5, 141, -1, 1380):
            with self.assertRaises(ValueError):
                levels.push(m, 5000, 5001, 4999, 5000)
        for c in (4998, 5002, 5000.2, math.inf, math.nan):
            with self.assertRaises(ValueError):
                levels.push(140, 5000, 5001, 4999, c)
        levels.push(140, 5000, 5001, 4999, 5000)
