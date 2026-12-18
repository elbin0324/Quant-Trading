"""Synthetic cash controls, lagged option maps and frozen strike repricing."""

import unittest
from importlib.util import find_spec
from math import log
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant import m6_levels as m
    from quant.m3_context import project
    from quant.sp_gamma import Surface
    from tools.m6_controls import summarize
    from tools.m6_walls import valuations

DAY, PREV, OLDER = "2024-01-03", "2024-01-02", "2023-12-29"


def maps():
    def series(value):
        return np.full(78, value, dtype=float)

    # The overall put peak is above spot. At 09:45, K=499 wins below spot.
    puts = np.tile([3, 5, 20, 6, 8, 41], (78, 1)).astype(float)
    puts[2] = [3, 5, 10, 6, 16, 41]
    puts[4] = [3, 5, 8, 6, 20, 41]
    return dict(
        day=DAY,
        recent=PREV,
        older=OLDER,
        strikes=np.array([497, 498, 499, 499.5, 500, 501]),
        puts=puts,
        stamp=55799 + 300.0 * np.arange(78),
        es=series(5004.25),
        spot=series(500.4),
        basis=series(0.25),
        call_wall=series(501),
    )


def bars():
    a = np.tile([0, 5000, 5001, 4999, 5000, 12], (392, 1)).astype(float)
    a[:, 0] = np.arange(929, 1321)
    a[0, 2], a[-1, 3] = 5200, 4800
    a[1, 2], a[-2, 3] = 5012.5, 4987.5
    return a


def tape():
    return np.array([[55799, 5000], [55800, 5040], [56699, 5004.25], [56700, 4900]])


@unittest.skipUnless(RESEARCH, "requires research extra")
class MenuTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for name in ("m3bars", "m2", "m6walls"):
            (self.data / name).mkdir()
        self.cache = self.data / "m6walls" / f"{DAY}.npz"

    def test_previous_full_cash_only_and_precise_release(self):
        np.save(self.data / "m3bars" / f"{PREV}.npy", bars())
        items = m.menu(DAY, tape(), None, self.data)
        self.assertEqual(items, m.menu(DAY, tape()[:1], None, self.data))
        self.assertEqual([r["book"] for r in items], ["cash", "shadow", "cash", "shadow"])
        for (real, other), price, d in zip((items[:2], items[2:]), (5012.5, 4987.5), (1, -1)):
            self.assertEqual((real["price"], real["d"], real["asof"]), (price, d, PREV))
            self.assertEqual(abs(price - other["price"]), 5)
            for r in (real, other):
                self.assertTrue(r["matched"])
                self.assertEqual(r["anchor"], 5000)
                self.assertEqual((r["start"], r["end"]), (55800, 79200))
                self.assertEqual(r["distance"] // m.BIN, real["distance"] // m.BIN)
                self.assertEqual(m.features(r, 56700)["gamma_ok"], 0)
        gap = tape()
        gap[0, 1] = 5012.5
        self.assertFalse(m.menu(DAY, gap, None, self.data)[0]["matched"])
        gap[0, 0] = 55789
        self.assertEqual(m.menu(DAY, gap, None, self.data), [])

    def test_missing_roll_and_calendar_gaps(self):
        np.save(self.data / "m3bars" / f"{OLDER}.npy", bars())
        stale = ((("prior_cash_high", 5012.5, 5),), {})
        self.assertEqual(m.menu(DAY, tape(), stale, self.data), [])
        self.assertEqual(m.menu(PREV, tape(), stale, self.data)[0]["asof"], OLDER)
        np.save(self.data / "m3bars" / f"{PREV}.npy", np.delete(bars(), 31, axis=0))
        self.assertEqual(m.menu(DAY, tape(), stale, self.data), [])
        for day in ("2024-03-06", "2024-03-13"):
            np.save(self.data / "m3bars" / f"{day}.npy", bars())
        for day in ("2024-03-07", "2024-03-14", "2024-01-06"):
            self.assertEqual(m.menu(day, tape(), stale, self.data), [])

    def test_sampled_fallback_requires_continuity(self):
        t = np.arange(m.OPEN, m.CLOSE, 10)
        a = np.column_stack((t, 5000.0 + np.arange(len(t)) % 2))
        path = self.data / "m2" / f"{PREV}.npy"
        np.save(path, a)
        self.assertEqual(m._cash_range(PREV, self.data), (5001, 5000, "sampled"))
        jump = a.copy()
        jump[18, 1] += 40
        flat = a.copy()
        flat[:20, 1] = 5000
        for broken in (jump, flat, np.delete(a, 22, axis=0)):
            np.save(path, broken)
            self.assertIsNone(m._cash_range(PREV, self.data))

    def test_downside_same_grid_and_call_exclusion(self):
        w = maps()
        np.savez(self.cache, **w)
        put, strike = m.menu(DAY, tape(), None, self.data)
        self.assertEqual([r["strike"] for r in (put, strike)], [499, 500])
        self.assertEqual([r["price"] for r in (put, strike)], [4990.25, 5000.25])
        for row in (put, strike):
            self.assertEqual((row["anchor_s"], row["start"], row["d"]), (56699, 56700, -1))
            self.assertTrue(row["matched"])
        w["call_wall"][3] = 500
        np.savez(self.cache, **w)
        (real,) = m.menu(DAY, tape(), None, self.data)
        self.assertFalse(real["matched"])
        w["stamp"][3] = np.nan
        np.savez(self.cache, **w)
        self.assertEqual(m.menu(DAY, tape(), None, self.data), [])
        w["recent"] = DAY
        np.savez(self.cache, **w)
        with self.assertRaises(ValueError):
            m.load_walls(DAY, self.data)

    def test_fixed_strike_and_peak_rotation_have_different_signals(self):
        w = maps()
        put, strike = m._put_menu(DAY, tape(), w)
        self.assertEqual(m.features(put, 56699)["gamma_ok"], 0)
        before = m.features(put, 56700)
        self.assertEqual(before, m.features(put, 56999))
        self.assertAlmostEqual(before["growth"], log(20 / 10))
        self.assertAlmostEqual(before["share"], 20 / 83)
        self.assertEqual((before["rotated"], before["shift"], before["still_wall"]), (1, -1, 1))
        after = m.features(put, 57000)
        self.assertAlmostEqual(after["growth"], log(8 / 20))
        self.assertAlmostEqual(after["open_growth"], log(8 / 20))
        self.assertEqual((after["rotated"], after["shift"], after["still_wall"]), (1, 1, 0))
        self.assertAlmostEqual(m.features(strike, 57000)["growth"], log(20 / 8))
        self.assertEqual(m.features(put, m.CLOSE)["gamma_ok"], 0)
        w["puts"][4] = np.nan
        self.assertEqual(before, m.features(put, 56999))
        self.assertEqual(m.features(put, 57000)["gamma_ok"], 0)
        next_map = m.features(put, 57300)
        self.assertEqual((next_map["gamma_ok"], next_map["growth_ok"]), (1, 0))
        self.assertEqual(next_map["rotation_ok"], 0)

    def test_repricing_uses_strict_prefix_and_validates_original_map(self):
        surface = Surface(
            PREV,
            DAY,
            np.array([1, 1]),
            np.array([499, 500]),
            np.full(2, 0.2),
            np.array([[1, 7], [7, 1]]),
            np.zeros((2, 2)),
            1,
            1,
        )
        t = np.arange(56640, 56701, 3)
        spy = 500 + 0.1 * (np.arange(len(t)) % 2)
        a = np.column_stack((t, 10 * spy + 2.25))
        published = project(surface, a, spy)
        spy[-1] = 540
        cache = valuations(surface, OLDER, a, spy, published)
        self.assertEqual(cache["stamp"][3], 56697)
        self.assertEqual(cache["basis"][3], 2.25)
        self.assertEqual(cache["spot"][3], spy[-2])
        self.assertTrue(np.isnan(cache["puts"][2]).all())
        with self.assertRaises(ValueError):
            valuations(surface, DAY, a, spy, published)
        published[3, 8] = 470
        with self.assertRaises(ValueError):
            valuations(surface, OLDER, a, spy, published)

    def test_contacts_never_determine_the_pairs(self):
        np.save(self.data / "m3bars" / f"{PREV}.npy", bars())
        np.savez(self.cache, **maps())
        menu = [dict(date=DAY, **item) for item in m.menu(DAY, tape(), None, self.data)]
        high, _, _, _, put, _ = menu

        def contact(item, gross, reason):
            return dict(
                **item,
                **m.features(item, 56702),
                s=56702,
                quality="aligned",
                touch_reason=reason,
                touch_gross=gross,
                touch_side=-item["d"],
            )

        cash = contact(high, 10, "time")
        wall = contact(put, 0, "cancel")
        summary = summarize(menu, [cash, wall])
        self.assertEqual(summarize(menu)["cash"]["pairs"], 2)
        self.assertEqual(summary["cash"]["visits"]["primary_only"], 1)
        self.assertEqual(summary["cash"]["visits"]["neither"], 1)
        self.assertEqual(summary["cash"]["cash"]["net_per_published_pair"], 3.14)
        self.assertEqual(summary["cash"]["shadow"]["net_per_published_pair"], 0)
        self.assertIsNone(summary["cash"]["shadow"]["net_per_contact"])
        growth = summary["put"]["put"]["fixed_strike_5m"]["positive"]
        self.assertEqual((growth["contacts"], growth["cancelled"], growth["net"]), (1, 1, 0))
        unresolved = summarize(menu, [contact(put, None, "unresolved")])
        self.assertIsNone(unresolved["put"]["put"]["net_per_published_pair"])
        with self.assertRaises(ValueError):
            summarize(menu, [cash, cash])
        with self.assertRaises(ValueError):
            summarize(menu[:-1], [])
        with self.assertRaises(ValueError):
            summarize(menu, [dict(wall, s=56699)])
