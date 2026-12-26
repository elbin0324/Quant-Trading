import math
import unittest
from copy import deepcopy

from quant.m3_engine import Bar, Engine, Setup, focus, history, memory
from quant.m3_levels import Zone

BASE = 5010
START = 20 * 60


def zone(price=BASE, strength=3):
    return Zone("level", price, price - 0.5, price + 0.5, (("level", price),), strength)


def candles(paths, d=1):
    bars = []
    for minute, path in enumerate(paths):
        b = Bar(minute)
        for i, offset in enumerate(path):
            b.add(minute * 60 + 10 * i, BASE + d * offset, 10)
        b.volume, b.baseline, b.vix, b.source = b.v, 30, 18, "second"
        bars.append(b)
    return bars


class VisitTests(unittest.TestCase):
    def test_wait_for_two_full_bars_and_measure_from_first_observed_contact(self):
        for d in (1, -1):
            bars = candles([[-3] * 6, [-2, -1, -0.5, 0, 1, -1], [-2] * 6, [-2] * 6], d)
            self.assertEqual(history(bars[:-1], zone(), 2), [])
            (visit,) = history(bars, zone(), 2)
            self.assertEqual((visit["s"], visit["direction"]), (80, d))
            self.assertEqual((visit["dwell"], visit["back"], visit["velocity"]), (10, 30, 1.5))
            self.assertEqual((visit["penetration"], visit["away"], visit["final"]), (1.5, 3, -2))
            self.assertEqual((visit["body"], visit["close"], visit["wick"]), (1, -1, 2 / 3))
            self.assertEqual(visit["volume"], 2)
            self.assertAlmostEqual(visit["pace"], 60 / 21)

    def test_high_in_completed_bar_cannot_invent_a_sampled_touch(self):
        bars = candles([[-3] * 6] * 4)
        bars[1].h = BASE + 1
        self.assertEqual(history(bars, zone(), 2), [])

    def test_later_extremes_cannot_change_a_completed_visit(self):
        prefix = [[-3] * 6, [-2, -1, 0, 1, 0, -1], [-1] * 6, [-2] * 6]
        prior = history(candles(prefix), zone(), 2)
        self.assertEqual(len(prior), 1)
        for direction in (-1, 1):
            future = [[direction * 10] * 6, [0] * 6, [1] * 6, [2] * 6]
            extended = history(candles(prefix + future), zone(), 2)
            self.assertEqual(extended[:1], prior)
            self.assertEqual(extended[1]["direction"], -direction)

    def test_independent_visits_keep_the_break_and_missing_volume(self):
        # Several crossings within the first measurement window, then a new
        # approach from above that continues through without recovering.
        bars = candles(
            [
                [-3] * 6,
                [-2, -1, 0, 1, -1, -3],
                [0] * 6,
                [-3] * 6,
                [0] * 6,
                [3] * 6,
                [2, 1, 0.5, 0, -1, -2],
                [-2] * 6,
                [-2] * 6,
            ]
        )
        bars[6].volume = None
        prior = history(bars, zone(), 2)
        self.assertEqual([(v["s"], v["direction"]) for v in prior], [(80, 1), (380, -1)])
        self.assertIsNone(prior[-1]["back"])
        x = memory(prior, 1, 540, 2)
        self.assertEqual((x["mem_count"], x["mem_same"], x["mem_latest_same"]), (2, 1, 0))
        self.assertEqual((x["mem_age"], x["mem_return"], x["mem_recovery_rate"]), (160, 0, 0.5))
        self.assertEqual((x["mem_vol_seen"], x["mem_vol_mean"], x["mem_final"]), (0, 2, 1))
        empty = memory([], 1, 540, 2)
        self.assertEqual(x.keys(), empty.keys())
        self.assertFalse(any(empty.values()))


class SetupTests(unittest.TestCase):
    def test_nearby_strength_can_win_but_cannot_skip_a_structural_barrier(self):
        for d in (1, -1):
            weak = zone(BASE + d, 2)
            barrier = zone(BASE + 2.5 * d, 3)
            far = zone(BASE + 4 * d, 5)
            for zones in ([weak, barrier, far], [far, barrier, weak]):
                self.assertIs(focus(zones, BASE, d, 2), barrier)
            invalid = [
                zone(BASE - 2 * d),
                zone(BASE + 0.5 * d),
                zone(BASE + d, 1.5),
                zone(BASE + 6.75 * d),
            ]
            self.assertIsNone(focus(invalid, BASE, d, 2))
            self.assertIs(focus(invalid + [weak], BASE, d, 2), weak)

    def test_break_timer_restarts_and_retest_needs_a_new_departure(self):
        for d in (1, -1):
            u = Setup(0, d, zone(), 2, [zone()], [])
            path = [
                (0, -3),
                (1, -1),
                (2, -1),
                (3, -0.5),
                (4, 1),
                (9, 0.5),
                (10, 1),
                (15, 1),
                (16, 1),
                (17, 1.5),
                (18, 0.75),
                (19, 1.5),
            ]
            events = [(s, action) for s, p in path if (action := u.observe(s, BASE + d * p))]
            self.assertEqual(
                events, [(0, "magnet"), (1, "anticipate"), (16, "break"), (19, "retest")]
            )
            self.assertEqual((u.touched, u.broken, u.retest, u.bottom), (3, 16, 18, 0.25))
            self.assertTrue(u.dead)

    def test_reject_once_and_failed_break_ends_setup(self):
        for rejected in (False, True):
            u = Setup(0, 1, zone(), 2, [zone()], [])
            self.assertIsNone(u.observe(0, BASE))
            if rejected:
                self.assertEqual(u.observe(1, BASE - 1.25), "reject")
                self.assertIsNone(u.observe(2, BASE - 1.5))
                self.assertFalse(u.dead)
            self.assertIsNone(u.observe(3, BASE + 1))
            self.assertEqual(u.observe(9, BASE + 1), "break")
            self.assertEqual(u.observe(10, BASE - 1.25), None if rejected else "reject")
            self.assertTrue(u.dead)

    def test_expiry_during_approach_or_after_contact(self):
        for offset, expiry in ((-3, 180), (0, 240)):
            u = Setup(0, 1, zone(), 2, [zone()], [])
            u.observe(0, BASE + offset)
            u.observe(expiry, BASE + offset)
            self.assertFalse(u.dead)
            self.assertIsNone(u.observe(expiry + 1, BASE - 1.5))
            self.assertTrue(u.dead)


def quote(p, volume=10):
    return (p, 16000, 2200, 17, volume)


def warm(d=1, *, touch=None):
    engine = Engine(daily=(("prior_day_high" if d > 0 else "prior_day_low", BASE + 4 * d, 5),))
    for s in range(0, START, 3):
        offset = (0, 0.5, -0.5, 0)[s % 60 // 15]
        if s == touch:
            offset = 4
        engine.tick(s, quote(BASE + d * offset))
    return engine


class ClockTests(unittest.TestCase):
    def test_only_mature_visits_feed_the_approach_and_its_later_triggers(self):
        for minute in (17, 18):
            touch = 60 * minute + 15
            e = warm(touch=touch)
            initial = e.tick(START, quote(BASE + 1.5))
            x = initial["x"]
            # At the approach only minute 17 has two full follow-up bars.
            count = int(minute == 17)
            self.assertEqual((x["mem_count"], x["mem_same"]), (count, count))
            self.assertEqual(x["mem_age"], (START - touch) * count)
            self.assertEqual(x["mem_away"], 4.5 * count)
            for t in range(3, 60, 3):
                self.assertIsNone(e.tick(START + t, quote(BASE + 1.5)))
            later = e.tick(START + 60, quote(BASE + 3.25))
            self.assertEqual(later["family"], "anticipate")
            self.assertEqual(later["detail"]["recent"], initial["detail"]["recent"])
            self.assertEqual(later["x"]["mem_age"], (START + 60 - touch) * count)
            self.assertEqual(e.count["approaches"], 1)

    def test_minute_publication_waits_for_fresh_quote_and_skips_partial_start(self):
        e = Engine()
        for s in range(3, 120, 3):
            e.tick(s, quote(BASE))
        self.assertEqual(e.bars, [])
        self.assertIsNone(e.tick(120))
        self.assertEqual(e.bars, [])
        self.assertEqual(e.seen, 117)
        completed = (BASE, BASE + 1, BASE - 1, BASE, 1234)
        e.tick(121, quote(BASE + 2), completed=completed)
        (b,) = e.bars
        self.assertEqual((b.m, b.source, b.h, b.volume), (1, "bar", BASE + 1, 1234))
        self.assertEqual(e.bar.samples, [(121, BASE + 2, 10)])

    def test_volume_fallback_and_invalid_counter(self):
        for value, expected in ((10, 200), (math.nan, None), (-1, None), (50000, None)):
            e = Engine()
            for s in range(0, 60, 3):
                e.tick(s, quote(BASE, value if s == 30 else 10))
            e.tick(60, quote(BASE), completed=(6000, 6000, 6000, 6000, 9999))
            (b,) = e.bars
            self.assertEqual((b.c, b.volume), (BASE, expected))
            self.assertEqual(b.source, "proxy" if expected else "missing")

    def test_invalid_external_volume_falls_back_to_observed_activity(self):
        for value in (math.nan, math.inf, -1):
            e = warm()
            completed = (BASE, BASE + 0.5, BASE - 0.5, BASE, value)
            row = e.tick(START, quote(BASE + 1.5), completed=completed)
            self.assertEqual((e.bars[-1].source, e.bars[-1].volume), ("proxy", 200))
            self.assertEqual(row["x"]["vol_relative"], 1)
            self.assertTrue(all(map(math.isfinite, row["x"].values())))

    def test_invalid_clock_and_prices(self):
        e = Engine()
        e.tick(20)
        for s in (-1, 19, 20, 21.1, 82800):
            with self.assertRaises(ValueError):
                e.tick(s)
        for p in (math.nan, math.inf, 0, -1, BASE + 0.1):
            with self.assertRaises(ValueError):
                Engine().tick(0, quote(p))

    def test_session_break_and_stale_feed(self):
        e = Engine()
        for s in range(79900, 80090, 10):
            e.tick(s, quote(BASE))
        self.assertEqual((e.start, e.count["segments"]), (80080, 2))
        e.tick(80090, quote(BASE))
        e.tick(80100, quote(BASE + 1))
        self.assertEqual(e.seen, 80090)
        e.tick(81000, quote(BASE + 1))
        self.assertEqual((e.start, e.count["segments"]), (81000, 3))

    def test_gap_and_jump_clear_live_setup_and_restart_warmup(self):
        for gap, move in ((10, 3.25), (11, 3.25), (1, 30)):
            e = warm()
            e.tick(START, quote(BASE + 1.5))
            self.assertIsNotNone(e.current)
            for i in range(1, gap):
                self.assertIsNone(e.tick(START + i))
            row = e.tick(START + gap, quote(BASE + move))
            if gap == 10:
                self.assertEqual((row["family"], len(e.bars)), ("anticipate", 20))
            else:
                self.assertIsNone(row)
                self.assertIsNone(e.current)
                self.assertEqual((e.count["segments"], e.bars, e.map.zones()), (2, [], []))
                for s in range(START + gap + 5, START + 125, 5):
                    self.assertIsNone(e.tick(s, quote(BASE + move)))
                self.assertEqual([b.m for b in e.bars], [21])

    def test_intrabar_signals_match_compressed_replay_in_both_directions(self):
        path = {0: 1.5, 2: 3.25, 4: 3.75, 6: 4.25, 7: 4.75, 14: 4.75, 15: 4.5, 16: 4.75}
        for d in (1, -1):
            full, sparse = warm(d), warm(d)
            events = []
            for t in range(17):
                s = START + t
                if t not in path:
                    self.assertIsNone(full.tick(s))
                    continue
                q = quote(BASE + d * path[t])
                row = full.tick(s, q)
                self.assertEqual(row, sparse.tick(s, q))
                if row:
                    events.append(row)
                    self.assertEqual(row["mark"], q[0])
                    self.assertEqual(row["price"], BASE + 4 * d)
                    self.assertTrue(all(map(math.isfinite, row["x"].values())))
                    self.assertEqual({a["plan"] for a in row["plans"]}, {"quick", "structure"})
            self.assertEqual(
                [(r["s"] - START, r["family"], r["side"]) for r in events],
                [(0, "magnet", d), (2, "anticipate", -d), (14, "break", d), (16, "retest", d)],
            )
            x = events[2]["x"]
            self.assertEqual((x["touch_age"], x["dwell"], x["penetration"]), (10, 2, 1))
            self.assertEqual((x["partial_body"], x["body"], x["candle_range"]), (3.25, 0, 1))
            self.assertAlmostEqual(x["vol_pace"], 60 / (200 * 15 / 60))
            self.assertIsNone(full.current)

    def test_future_candle_and_wall_changes_cannot_rewrite_an_offer(self):
        wall = (BASE + 4, BASE - 5, 0.2, 0.3, 0.4, 0.1, 9, 501, 500)
        e = warm(touch=17 * 60 + 15)
        initial = e.tick(START, quote(BASE + 1.5), wall=wall)
        frozen = deepcopy(initial)
        self.assertEqual(initial["x"]["opt_wall"], 1)
        self.assertEqual(initial["x"]["mem_count"], 1)
        self.assertFalse(initial["detail"]["current"]["touched"])
        e.tick(START + 3, quote(BASE + 4))
        changed = (BASE + 8, BASE - 5, 0.3, 0.3, 0.4, 0.1, 9, 502, 500)
        later = e.tick(START + 6, quote(BASE + 3), wall=changed, prev_wall=wall)
        self.assertEqual((later["family"], later["side"], later["price"]), ("reject", -1, BASE + 4))
        self.assertEqual(later["x"]["opt_call_shift"], 1)
        for t in range(9, 60, 3):
            e.tick(START + t, quote(BASE + 9))
        external = (BASE + 1.5, BASE + 12, BASE - 1, BASE + 9, 8000)
        e.tick(START + 60, quote(BASE + 10), completed=external)
        self.assertEqual(e.bars[-1].volume, 8000)
        self.assertEqual(initial, frozen)
        other = warm(touch=17 * 60 + 15)
        same = other.tick(START, quote(BASE + 1.5), wall=wall)
        for t in range(3, 63, 3):
            other.tick(START + t, quote(BASE - 9))
        self.assertEqual(same, frozen)

    def test_missing_context_is_flagged_with_finite_predictors(self):
        e = warm()
        row = e.tick(START, (BASE + 1.5, math.nan, math.nan, math.nan, math.nan))
        x = row["x"]
        self.assertTrue(all(map(math.isfinite, x.values())))
        self.assertEqual((x["nq_valid"], x["rty_valid"], x["vix_available"]), (0, 0, 0))
        self.assertEqual((x["vol_known"], x["vol_partial_known"], x["opt_present"]), (1, 0, 0))
