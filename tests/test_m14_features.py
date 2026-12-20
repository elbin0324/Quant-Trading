"""Timing, alignment and missing-history tests for Model 14."""

import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m14_features import (
        CLOSE,
        EVENTS,
        FEATURES,
        OPEN,
        Cash,
        observations,
        prior_cash,
    )

DAY = "2024-04-02"
PREVIOUS = "2024-04-01"


def tape():
    t = np.arange(0, 81000, 3)
    step = np.arange(len(t)) % 2
    p = 5000 + 0.25 * (step + t // 900)
    nq = 15000 + 0.25 * (step + t // 90)
    rty = 2000 + 0.1 * (step + t // 150)
    return np.column_stack([t, p, nq, rty, np.full(len(t), np.nan)])


def events(raw, clocks):
    idx = raw[:, 0].searchsorted(clocks)
    return pd.DataFrame(
        dict(
            date=DAY,
            trigger=clocks,
            mark=raw[idx, 1],
            current_atr=0.5,
            d=1,
            stage=1,
            rule=-1,
            level=raw[idx, 1] - 0.25,
            band=0.25,
            visit_s=raw[idx, 0].astype(int) - 120,
            g_eff=-0.25,
            e_sweep=1,
            x_volume_ok=1,
            x_volume_surge=1.75,
            x_volume_pressure=-0.5,
        )
    )


def approve(day, raw, indices):
    return pd.DataFrame({"ok": np.ones(len(indices), dtype=bool)})


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SessionState(unittest.TestCase):
    def test_prior_cash_excludes_close_and_refuses_interruptions_and_rolls(self):
        raw = tape()
        raw[raw[:, 0] >= CLOSE, 1] += 10
        cash = raw[(raw[:, 0] >= OPEN) & (raw[:, 0] < CLOSE), 1]
        prior = prior_cash(PREVIOUS, raw)
        self.assertEqual(prior, Cash(PREVIOUS, cash[0], cash.max(), cash.min(), cash[-1]))
        self.assertIsNone(prior_cash("2024-03-11", raw))
        self.assertIsNone(prior_cash(PREVIOUS, raw[raw[:, 0] < CLOSE - 12]))
        self.assertIsNone(prior_cash(PREVIOUS, raw[np.abs(raw[:, 0] - 60000) > 6]))
        raw[raw[:, 0] >= CLOSE - 60, 1] = 5022
        self.assertIsNone(prior_cash(PREVIOUS, raw))
        for when in (DAY, "2024-03-25", "2024-04-03"):
            with self.assertRaises(ValueError):
                observations(DAY, raw, events(raw, [5400]), prior._replace(day=when))

    def test_anchor_prices_and_freezes(self):
        raw = tape()
        clocks = [OPEN - 3, OPEN, OPEN + 1800, OPEN + 3600, CLOSE - 3, CLOSE, CLOSE + 300]
        prior = Cash(PREVIOUS, 4990, 5010, 4980, 4997)
        _, x = observations(DAY, raw, events(raw, clocks), prior)
        self.assertAlmostEqual(x.f_prior_return.iloc[0], 14 / 30)
        self.assertAlmostEqual(x.f_gap.iloc[0], 12 / 30)
        self.assertEqual(x.f_location.iloc[0], (raw[(OPEN - 3) // 3, 1] * 2 - 9990) / 30)
        night = 200 * (raw[OPEN // 3 - 1, 1] / raw[20, 1] - 1)
        self.assertTrue((x.f_night == night).all())
        self.assertEqual(x.f_open_night.tolist(), [0, night, night, 0, 0, 0, 0])
        self.assertFalse(x.has_cash.iloc[0])
        self.assertEqual(x.f_cash.iloc[1], 0.0)
        final = 200 * (raw[CLOSE // 3 - 1, 1] / raw[OPEN // 3, 1] - 1)
        self.assertEqual(x.f_cash.iloc[-3:].tolist(), [final, final, final])
        self.assertAlmostEqual(x.f_short_day.iloc[-1], 1 - (82800 - 30 - CLOSE - 300) / 7200)

    def test_time_weighted_price_and_breadth(self):
        raw = tape()
        raw = raw[raw[:, 0] != 5100]
        _, x = observations(DAY, raw, events(raw, [7200]))
        q = x.iloc[0]
        hist = raw[(raw[:, 0] >= 60) & (raw[:, 0] <= 7200)]
        twap = np.average(hist[:-1, 1], weights=np.diff(hist[:, 0]))
        self.assertAlmostEqual(q.f_twap, (hist[-1, 1] - twap) / (0.5 * np.sqrt(119)))
        old, now = raw[raw[:, 0].searchsorted([3600, 7200])]
        peer = old[1] * ((now[2:4] / old[2:4]).mean() - 1)
        self.assertAlmostEqual(q.f_breadth, 2 * (peer - now[1] + old[1]) / (0.5 * np.sqrt(60)))
        self.assertAlmostEqual(q.f_hour, (now[1] - old[1]) / (0.5 * np.sqrt(60)))
        raw[raw[:, 0] == 3600, 3] = np.nan
        _, z = observations(DAY, raw, events(raw, [7200]))
        self.assertFalse(z.has_breadth.iloc[0])
        self.assertEqual(z.f_breadth.iloc[0], 0)
        self.assertEqual(z.f_hour.iloc[0], q.f_hour)

    def test_overnight_interruption_does_not_impute_prior_or_erase_cash(self):
        raw = tape()
        raw = raw[np.abs(raw[:, 0] - 9000) > 6]
        _, x = observations(DAY, raw, events(raw, [7200, 11100, OPEN + 1800]))
        self.assertEqual(x.has_night.tolist(), [True, False, False])
        self.assertEqual(x.has_hour.tolist(), [True, False, True])
        self.assertEqual(x.has_cash.tolist(), [False, False, True])
        self.assertEqual(x.f_night.iloc[-1], 0)
        self.assertNotEqual(x.f_cash.iloc[-1], 0)
        self.assertTrue(
            (x[["f_gap", "f_prior_return", "f_location", "f_outside"]] == 0).all().all()
        )

    def test_level_direction_and_band_share_before_the_visit(self):
        raw = tape()
        ev = events(raw, [9000, 9000])
        ev.loc[1, ["d", "rule", "stage", "e_sweep", "x_volume_ok"]] = [-1, 1, 2, 0, 0]
        prior = Cash(PREVIOUS, 4990, 5000, 4980, 4997)
        _, x = observations(DAY, raw, ev, prior)
        p = raw[(raw[:, 0] >= 1680) & (raw[:, 0] < 8880), 1]
        share = np.mean(abs(p - ev.level.iloc[0]) <= 0.25)
        self.assertGreater(share, 0.0)
        self.assertEqual(x.f_acceptance.tolist(), [-np.sqrt(10 * share), np.sqrt(10 * share)])
        self.assertEqual(x.f_attack.tolist(), [1, -1])
        self.assertEqual(x.f_rule.tolist(), [-1, 1])
        self.assertEqual(x.f_outside.tolist(), [-1, 1])
        self.assertEqual(x.f_retest.tolist(), [0, 1])
        self.assertEqual(x.f_sweep.tolist(), [-1, 0])
        self.assertEqual(x.f_volume.tolist(), [-1.75, 0])
        self.assertEqual(x.f_efficiency.tolist(), [-0.75, 0.75])
        self.assertEqual(x.f_body.tolist(), [-1.5, 0])

    @patch("quant.m13_grid.m5_quality.assess", approve)
    def test_grid_shared_market_terms_and_independence_from_later_marks(self):
        raw = tape()
        clocks = [1800, 7200, OPEN - 3, OPEN, OPEN + 1800, CLOSE, CLOSE + 300]
        ev = events(raw, clocks).assign(n_long_net=np.nan)
        grid, x = observations(DAY, raw, ev, train=True)
        self.assertTrue((grid[list(EVENTS)] == 0).all().all())
        self.assertTrue((x[list(FEATURES + EVENTS)].abs() <= 4).all().all())
        for i, clock in enumerate(clocks):
            prefix = raw[raw[:, 0] <= clock]
            one = ev.iloc[[i]].assign(n_long_net=1e9)
            g, at = observations(DAY, prefix, one, train=False)
            self.assertTrue(g.empty)
            pd.testing.assert_frame_equal(at, x.iloc[[i]], check_exact=True)
            shared = grid.loc[grid.trigger == clock, list(FEATURES)]
            if len(shared):
                np.testing.assert_array_equal(shared, at[list(FEATURES)])

    def test_rejects_misaligned_inputs(self):
        raw = tape()
        ev = events(raw, [5400])
        for key, value in (
            ("trigger", 5401),
            ("mark", 5000),
            ("d", 0),
            ("visit_s", 5403),
            ("current_atr", 7),
            ("rule", 0),
            ("stage", 0),
            ("date", PREVIOUS),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                observations(DAY, raw, ev.assign(**{key: value}))
