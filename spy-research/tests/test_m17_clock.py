"""Timing, states and mirror symmetry on deterministic half-hour ES observations."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(name) for name in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m17_clock import CASH, COLUMNS, FEATURES, GRID, _state, build_day

DAY = "2024-04-01"


def synthetic(last=3600):
    t = np.arange(60, last + 1, 3)
    raw = np.full((len(t), 5), np.nan)
    raw[:, 0] = t
    raw[:, 1] = 5000 + 0.25 * (np.arange(len(t)) % 2)
    return raw


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ClockTest(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY, "2021-06-25"}))

    def clock(self, raw, day=DAY):
        audit = []
        valid = build_day(day, raw, data=self.data, audit=audit)
        self.assertEqual(list(valid), list(COLUMNS))
        self.assertEqual(tuple(r["s"] for r in audit), GRID)
        self.assertEqual([r["s"] for r in audit if r["status"] == "valid"], valid.s.tolist())
        return valid, audit

    def test_precommitted_clock_including_quiet_slots_and_pause(self):
        raw = synthetic(79200)
        valid, info = self.clock(raw)
        self.assertEqual((len(GRID), len(CASH)), (43, 11))
        self.assertEqual(tuple(valid.s), GRID)
        self.assertEqual(tuple(valid.s[valid.cash.eq(1)]), CASH)
        self.assertTrue(valid.es_extension.eq(0).all())
        self.assertTrue(valid.pts.eq(4).all())
        self.assertTrue(all(r["quality"] == "unverified" for r in info))
        early, audit = self.clock(raw, "2021-06-25")
        self.assertEqual(tuple(early.s), GRID[:-1])
        self.assertEqual(audit[-1]["status"], "runway")

    def test_three_reactions_endpoint_ties_and_reflection(self):
        for wick, close, col, sign in (
            (5001, 5002, "es_hold", 1),
            (5000.25, 5002, "es_retest", 1),
            (4999, 5002, "es_retest", 1),
            (5000, 5000.25, "es_fail", -1),
            (5001, 4999, "es_fail", -1),
        ):
            raw = synthetic()
            raw[raw[:, 0] >= 3300, 1] += 2
            raw[-6, 1], raw[-1, 1] = wick, close
            up, audit = self.clock(raw)
            self.assertEqual(up[col].iat[0], sign)
            self.assertEqual(audit[0]["high_30"], 5000.25)
            self.assertEqual(up.es_extension.iat[0], 1.75 / 4)
            self.assertEqual(up[["es_hold", "es_retest", "es_fail"]].abs().sum(axis=1).iat[0], 1)
            raw[:, 1] = 10000 - raw[:, 1]
            down, _ = self.clock(raw)
            pd.testing.assert_frame_equal(
                up[list(FEATURES)], -down[list(FEATURES)], check_exact=True
            )
        # An end-of-impulse mark exactly on the high leaves the decision unclassified.
        raw = synthetic()
        raw[raw[:, 0] == 3300, 1] = 5000.25
        raw[-1, 1] = 5002
        self.assertEqual(self.clock(raw)[0].es_extension.iat[0], 0)

    def test_latest_observation_and_lag_matched_return(self):
        raw = synthetic()
        for second, value in (
            (2637, 4999.0),
            (2700, 5001.0),
            (3300, 5004.0),
            (3537, 5005.0),
            (3543, 5007.0),
            (3600, 5006.0),
        ):
            raw[raw[:, 0] == second, 1] = value
        raw = raw[~np.isin(raw[:, 0], [2640, 3540])]
        valid, audit = self.clock(raw)
        self.assertEqual((audit[0]["s_16"], audit[0]["s_1"]), (2637, 3537))
        row = valid.iloc[0]
        self.assertEqual(
            (row.pts, row.es_lag, row.es_return, row.es_impulse), (7, 6 / 7, 5 / 7, 3 / 7)
        )
        self.assertEqual(row.es_location, 5 / 7)
        self.assertEqual(
            row.es_pressure,
            (audit[0]["up"] - audit[0]["down"]) / (audit[0]["up"] + audit[0]["down"]),
        )
        wide = raw.copy()
        wide[-5:, 1] += 15
        self.assertEqual(self.clock(wide)[0].pts.iat[0], 20)
        pts, values, _ = _state(np.full(10, 5000.0), 9, [0, 1, 2, 5, 7])
        self.assertEqual(pts, 4)
        np.testing.assert_array_equal(values, np.zeros(len(FEATURES)))

    def test_staleness_gap_warmup_and_excluded_days(self):
        good, _ = self.clock(synthetic(3594))
        self.assertEqual(good.mark_s.tolist(), [3594])
        self.assertEqual(self.clock(synthetic(3591))[1][0]["status"], "late")
        raw = synthetic()
        raw[-15:, 1] = 5000
        self.assertEqual(self.clock(raw)[1][0]["status"], "quality")
        raw = synthetic()
        gap = raw[(raw[:, 0] < 1200) | (raw[:, 0] > 1230)]
        self.assertEqual(self.clock(gap)[1][0]["status"], "history")
        for day, a, status in (
            (DAY, None, "missing"),
            (DAY, raw[:0], "missing"),
            ("2024-03-13", raw, "roll"),
        ):
            valid, audit = self.clock(a, day)
            self.assertTrue(valid.empty)
            self.assertEqual({r["status"] for r in audit}, {status})

    def test_prefix_and_freshness_of_observed_clocks(self):
        raw = synthetic(79200)
        raw[:, 1] = 5000 + np.cumsum(np.random.default_rng(17017).integers(-2, 3, len(raw))) / 4
        full, audit = self.clock(raw)
        self.assertEqual(len(full), 43)
        for cutoff in GRID[::4]:
            prefix, checks = self.clock(raw[raw[:, 0] <= cutoff])
            pd.testing.assert_frame_equal(prefix, full.loc[full.s <= cutoff], check_exact=True)
            self.assertEqual(checks[: len(prefix)], audit[: len(prefix)])

    def test_input_shape_and_clock(self):
        raw = synthetic()
        with self.assertRaises(ValueError):
            self.clock(raw[:, :2])
        raw[-1, 0] = raw[-2, 0]
        with self.assertRaises(ValueError):
            self.clock(raw)
