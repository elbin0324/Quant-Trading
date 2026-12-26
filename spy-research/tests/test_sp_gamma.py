"""SPY option and minute fixtures are synthetic, including the simulated fills."""

import math
import unittest
from importlib.util import find_spec
from io import StringIO
from unittest.mock import patch

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.sp_gamma import Book, Surface, books, features, pair_books
    from quant.sp_panel import build
    from quant.sp_setup import C, H, L, O, V, context, full_sessions


OLDER, PRIOR, SHORT, DAY = "2024-11-26", "2024-11-27", "2024-11-29", "2024-12-02"


def chain(stamp, expiries=(DAY,), strikes=range(94, 107), oi=10):
    return pd.DataFrame(
        [
            dict(date=stamp, expiry=expiry, strike=k, right=r, open_interest=oi, iv=0.2)
            for expiry in expiries
            for k in strikes
            for r in ("C", "P")
        ]
    )


def stream(*frames):
    return StringIO(pd.concat(frames).to_csv(index=False))


def prepare(recent, older=None):
    if older is None:
        older = recent.assign(date=OLDER)
    return Surface.prepare(DAY, 100, Book.from_frame(PRIOR, recent), Book.from_frame(OLDER, older))


def minutes():
    return np.tile([100.0, 100.1, 99.9, 100.0, 1000.0], (390, 1))


@unittest.skipUnless(RESEARCH, "requires the research extra")
class OptionBooks(unittest.TestCase):
    def test_csv_chunk_boundary_and_missing_scheduled_day(self):
        frame = pd.concat([chain(OLDER), chain(SHORT), chain(DAY)])
        parts = [frame.iloc[:5], frame.iloc[5:42], frame.iloc[42:]]
        with patch("quant.sp_gamma.pd.read_csv", return_value=iter(parts)):
            pairs = list(pair_books(None, [OLDER, PRIOR, DAY, "2024-12-03"]))
        # The missing Wednesday must not be replaced by Tuesday or the Friday half day.
        self.assertIsNone(pairs[2][1])
        self.assertEqual(pairs[2][2].asof, OLDER)
        self.assertEqual(len(pairs[2][2].keys), 13)
        self.assertEqual(pairs[3][1].asof, DAY)
        self.assertIsNone(pairs[3][2])

    def test_reject_out_of_order_duplicate_and_lookahead(self):
        with self.assertRaisesRegex(ValueError, "ascending"):
            list(books(stream(chain(PRIOR), chain(OLDER))))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            list(books(stream(chain(PRIOR), chain(PRIOR))))
        past = Book.from_frame(PRIOR, chain(PRIOR))
        for stamp in (DAY, "2024-12-03"):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError, "precede"):
                Surface.prepare(DAY, 100, Book.from_frame(stamp, chain(stamp)), past)
        with self.assertRaisesRegex(ValueError, "precede"):
            Surface.prepare(DAY, 100, past, past)

    def test_inclusive_window_on_decision_date_and_prior_spot(self):
        expiries = ("2024-11-29", DAY, "2025-01-01", "2025-01-02")
        surface = prepare(chain(PRIOR, expiries, range(92, 109)))
        np.testing.assert_array_equal(surface.expiry_days, np.repeat([0, 30], 15))
        np.testing.assert_array_equal(surface.strikes, np.tile(np.arange(93, 108), 2))

    def test_otm_iv_interpolation_flat_wings_and_no_cross_expiry_fill(self):
        recent = chain(PRIOR)
        recent["iv"] = 1.8  # The ITM quote must not supply the smile.
        put = recent.right == "P"
        recent.loc[put & (recent.strike < 100), "iv"] = 0.02
        recent.loc[~put & (recent.strike >= 100), "iv"] = 3.01
        recent.loc[put & (recent.strike == 98), "iv"] = 0.1
        recent.loc[~put & (recent.strike == 102), "iv"] = 0.3
        recent.loc[~put & (recent.strike == 101), "iv"] = np.nan
        unsupported = chain(PRIOR, ("2024-12-03",), [100])
        surface = prepare(pd.concat([unsupported, recent.iloc[::-1]]))
        np.testing.assert_array_equal(surface.expiry_days, np.zeros(13))
        np.testing.assert_allclose(surface.iv, [0.1] * 5 + [0.15, 0.2, 0.25] + [0.3] * 5)
        self.assertAlmostEqual(surface.coverage, 13 / 14)

    def test_oi_exclusions_overlap_and_no_invented_changes(self):
        recent = chain(PRIOR)
        recent.loc[(recent.strike == 94) & (recent.right == "P"), "open_interest"] = -1
        recent = recent[~((recent.strike == 95) & (recent.right == "C"))]
        older = chain(OLDER, strikes=range(95, 106), oi=7)
        older.loc[(older.strike == 100) & (older.right == "P"), "open_interest"] = np.nan
        surface = prepare(recent, older)
        np.testing.assert_array_equal(surface.strikes, np.arange(96, 107))
        self.assertAlmostEqual(surface.coverage, 11 / 13)
        self.assertAlmostEqual(surface.matched, 9 / 11)
        unchanged = np.isin(surface.strikes, [100, 106])
        np.testing.assert_array_equal(surface.change[unchanged], 0)
        np.testing.assert_array_equal(surface.change[~unchanged], 3)
        self.assertIsNone(prepare(recent, chain(OLDER, ("2024-12-03",))))
        self.assertIsNone(prepare(pd.concat([recent, chain(PRIOR, ("2024-12-03",), oi=-1)])))
        recent.loc[recent.right == "C", "open_interest"] = 0
        self.assertIsNone(prepare(recent, older))

    def test_gamma_units_time_decay_and_inventory_at_fixed_iv(self):
        recent = chain(PRIOR, (DAY, "2024-12-09"), oi=0)
        older = recent.assign(date=OLDER, iv=0.9)
        for side, count in (("C", 30), ("P", 10)):
            at_spot = (recent.strike == 100) & (recent.right == side)
            recent.loc[at_spot, "open_interest"] = count
            older.loc[at_spot, "open_interest"] = 15
        surface = prepare(recent, older)
        table = surface.reprice([30, 380], [100, 100])
        for i, remaining in enumerate([360, 10]):
            # At the money d1 = sigma * sqrt(T) / 2. Price in USD millions per 1% move.
            factors = []
            for days in (0, 7):
                width = 0.2 * math.sqrt((days + remaining / 1440) / 365)
                gamma = math.exp(-(width**2) / 8) / (math.sqrt(2 * math.pi) * 100 * width)
                factors.append(gamma * 100**2 * 100 * 0.01 / 1_000_000)
            self.assertAlmostEqual(table["calls"][i].sum(), 30 * sum(factors))
            self.assertAlmostEqual(table["puts"][i].sum(), 10 * sum(factors))
            self.assertAlmostEqual(table["zero"][i], 40 * factors[0])
            self.assertAlmostEqual(table["delta_call"][i], 15 * sum(factors))
            self.assertAlmostEqual(table["delta_put"][i], -5 * sum(factors))
        with self.assertRaises(ValueError):
            surface.reprice([390], [100])


@unittest.skipUnless(RESEARCH, "requires the research extra")
class GammaPanel(unittest.TestCase):
    def test_unsigned_total_and_signed_scenario_are_separate(self):
        ctx = context([minutes()] * 20)
        recent = chain(PRIOR)
        totals = []
        for right, expected in (("C", 0.5), ("P", -0.5)):
            recent["open_interest"] = np.where(recent.right == right, 30, 10)
            _, x, groups, _ = features(minutes()[:30], ctx, prepare(recent))
            self.assertIn("gross_log", groups[2])
            self.assertEqual(groups[3], ["signed_scenario", "signed_shift", "signed_trend"])
            row = dict(zip(sum(groups, []), x[0], strict=True))
            totals.append(row["gross_log"])
            self.assertAlmostEqual(row["signed_scenario"], expected)
            self.assertAlmostEqual(row["signed_shift"], 0)
        self.assertAlmostEqual(*totals)

    def test_rejection_uses_start_wall_even_when_the_end_wall_moves(self):
        recent = chain(PRIOR, oi=0)
        for side, primary, secondary in (("C", 101, 98), ("P", 99, 102)):
            right = recent.right == side
            recent.loc[right & (recent.strike == primary), "open_interest"] = 100
            recent.loc[right & (recent.strike == secondary), "open_interest"] = 1
        surface = prepare(recent)
        ctx = context([minutes()] * 20)
        for side, end, start_wall in (("call", 98, 101), ("put", 102, 99)):
            with self.subTest(side=side):
                bars = minutes()[:30]
                bars[25:, V] *= 2
                bars[26, H], bars[26, L] = 101, 99
                bars[29, C], bars[29, H], bars[29, L] = end, max(100, end), min(100, end)
                times, x, groups, table = features(bars, ctx, surface)
                np.testing.assert_array_equal(times, [30])
                np.testing.assert_array_equal(table[side + "_wall"], [start_wall, end])
                row = dict(zip(sum(groups, []), x[0], strict=True))
                self.assertEqual(row[side + "_rejection"], 1)
                self.assertAlmostEqual(row[side + "_volume_interaction"], math.log(2))
                self.assertAlmostEqual(row[side + "_shift"], (end - start_wall) / end * 10000)
                self.assertAlmostEqual(row[side + "_distance"], 0)
                self.assertAlmostEqual(row[side + "_strike"], (start_wall / end - 1) * 10000)
                self.assertAlmostEqual(row["expiry_share"], 1)

    def test_feature_prefix_is_unchanged_by_future_prices_and_volume(self):
        surface = prepare(chain(PRIOR))
        bars = minutes()
        bars[30:, :V] += 2.0
        bars[30:, V] *= 9
        ctx = context([minutes()] * 20)
        _, prefix, _, _ = features(bars[:30], ctx, surface)
        times, x, _, _ = features(bars, ctx, surface)
        np.testing.assert_array_equal(times, np.arange(30, 381, 5))
        np.testing.assert_allclose(prefix[0], x[0], rtol=0, atol=1e-12)
        self.assertFalse(np.array_equal(x[0], x[1]))

    def test_panel_uses_full_sessions_delay_and_nonoverlapping_fills(self):
        days = {date: minutes() for date in full_sessions("2024-10-01", DAY)[-21:]}
        bars = days[DAY]
        bars[:, :V] += np.arange(390)[:, None] / 100
        bars[:, C] += 0.01
        lagged = [chain(OLDER), chain(PRIOR)]
        dates, mat, groups, examples, audit, _ = build(days, stream(*lagged))
        np.testing.assert_array_equal(dates, [DAY] * 71)
        t = np.arange(30, 381, 5)
        expected = np.column_stack((t, bars[t - 1, C], bars[t + 1, O], bars[t + 4, O]))
        np.testing.assert_array_equal(mat[:, :4], expected)
        self.assertEqual(mat.shape[1], 4 + sum(map(len, groups)))
        self.assertEqual(examples[0]["asof"], PRIOR)
        self.assertEqual(audit["oi_overlap"]["min"], 1.0)
        self.assertEqual(audit["retained_pairs"]["min"], 1.0)
        # Neither shortened Friday nor Monday's end-of-day data can alter Monday's panel.
        poisoned = stream(*lagged, chain(SHORT, oi=9000), chain(DAY, oi=8000))
        np.testing.assert_array_equal(build(days, poisoned)[1], mat)

    def test_gap_in_price_history_and_missing_chain_prevent_substitution(self):
        dates = full_sessions("2024-10-01", "2024-12-04")[-23:]
        days = {date: minutes() for date in dates}
        days[dates[0]] = days[dates[0]][:100]
        chains = stream(chain(PRIOR, ("2024-12-06",)), chain(DAY, ("2024-12-06",)))
        labels, _, _, _, _, skipped = build(days, chains)
        self.assertEqual(skipped[DAY], "insufficient price history")
        np.testing.assert_array_equal(labels, ["2024-12-03"] * 71)
        self.assertEqual(skipped["2024-12-04"], "missing lagged chain")

    def test_incomplete_held_out_exit_cannot_disappear_from_panel(self):
        days = {date: minutes() for date in full_sessions("2024-10-01", DAY)[-21:]}
        days[DAY] = days[DAY][:34]
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            build(days, stream(chain(OLDER), chain(PRIOR)))
