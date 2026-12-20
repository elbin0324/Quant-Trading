"""Synthetic checks for calendar, lagged pressure, risk and the shared overnight sample."""

import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m26_events import (
        COLUMNS,
        END,
        GRID,
        PRICES,
        START,
        TERMINAL,
        TIMES,
        WHEN,
        events,
        verify,
    )

DAY, PRIOR = "2024-04-01", "2024-03-28"


def night(step=6):
    t = np.arange(19500, 30600, 3)
    grid = np.clip((t - 21600) // 300, 0, 17)
    ticks = 20000 + step * grid + t % 2
    return np.column_stack((t, ticks / 4))


def closing(move=5):
    t = np.arange(75000, 80700, 3)
    ticks = 20000 + t % 2 + (move - 1) * (t > START)
    ticks[t >= END] -= 80
    return np.column_stack((t, ticks / 4, np.full(len(t), 18000)))


def minutes():
    t = np.arange(1210, 1350)
    flow = np.tile([0, 18001, 18000, 101, 45, 55, -10, 76, 0], (len(t), 1))
    flow[:, 0] = t
    outside = (t < 1275) | (t >= 1335)
    flow[outside, 8] = 1
    flow[outside, 6] = 1000
    return flow.astype(float)


@unittest.skipUnless(RESEARCH, "research dependencies")
class OvernightPressure(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for folder in ("m2", "m3bars", "m4flow"):
            (self.data / folder).mkdir()
        self.prior = self.data / "m2" / (PRIOR + ".npy")
        self.flow = self.data / "m4flow" / (PRIOR + ".npy")
        np.save(self.prior, closing())
        np.save(self.flow, minutes())
        self.enterContext(patch("quant.m25_events.previous", return_value=PRIOR))
        self.enterContext(patch("quant.m5_quality._full_days", return_value={DAY, PRIOR}))

    def check(self, raw=None, status="events"):
        x = events(DAY, night() if raw is None else raw, self.data)
        self.assertEqual(x.columns.tolist(), COLUMNS)
        c = x.attrs["counts"]
        self.assertEqual(sum(c[k] for k in TERMINAL), 1)
        self.assertEqual(c[status], 1)
        self.assertEqual(c["events"], len(x))
        if len(x):
            self.assertTrue(verify(x))
        return x

    def test_opposite_flags_and_realized_risk(self):
        row = self.check().iloc[0]
        self.assertEqual((row.s, row.mark, row.d), (27000, 20102, 1))
        self.assertEqual((row.prev_date, row.prev_s, row.prev_mark), (PRIOR, 80097, 20005))
        self.assertEqual((row.open_s, row.open_mark, row.open_side), (76500, 20000, 0))
        self.assertEqual((row.nq_minutes, row.nq_estimated, row.nq_volume), (60, 0, 6060))
        self.assertEqual((row.nq_buy, row.nq_sell, row.nq_delta), (2700, 3300, -600))
        self.assertEqual((row.nq_mark, row.nq_close), (72000, 72000))
        np.testing.assert_array_equal(row[TIMES], np.arange(21600, 27000, 300))
        np.testing.assert_array_equal(row[PRICES], 20000 + 6 * np.arange(18))
        self.assertEqual(row.sum_sq, 612)
        self.assertAlmostEqual(row.sigma_ticks, np.sqrt(864))
        self.assertEqual(row.r, 45)

    def test_equal_deltas_keep_the_row_and_never_short(self):
        a = minutes()
        a[:, 4:7] = [50, 50, 0]
        np.save(self.flow, a)
        np.save(self.prior, closing(0))
        x = self.check(night(0))
        row = x.iloc[0]
        self.assertEqual((row.d, row.open_side, row.r, row.sigma_ticks), (0, 0, 12, 0))
        self.assertEqual((x.attrs["counts"]["zero_side"], x.attrs["counts"]["zero_open"]), (1, 1))
        np.save(self.prior, closing(-1))
        a[:, 4:7] = [60, 40, 20]
        np.save(self.flow, a)
        row = self.check().iloc[0]
        self.assertEqual((row.d, row.open_side), (0, 1))

    def test_cannot_skip_prior_sessions_or_reuse_an_earlier_flow_hour(self):
        with patch("quant.m5_quality._full_days", return_value={DAY}):
            self.check(status="prior_calendar")
        with patch("quant.m5_quality.roll_window", side_effect=lambda d: d == PRIOR):
            self.check(status="prior_roll")
        self.flow.rename(self.flow.with_name("2024-03-27.npy"))
        self.check(status="flow_missing")
        self.prior.rename(self.prior.with_name("2024-03-27.npy"))
        self.check(status="prior_missing")

    def test_each_minute_and_matching_reference_required(self):
        for field, value, status in (
            (0, 1328, "flow_incomplete"),
            (2, 18054, "flow_disagreement"),
            (3, 99, "flow_invalid"),
            (4, -1, "flow_invalid"),
            (6, -12, "flow_invalid"),
            (6, np.nan, "flow_invalid"),
            (8, 1, "flow_estimated"),
        ):
            a = minutes()
            a[a[:, 0] == 1334, field] = value
            np.save(self.flow, a)
            self.check(status=status)
        a = minutes()
        np.save(self.flow, a[a[:, 0] != 1275])
        self.check(status="flow_incomplete")
        a[a[:, 0] == 1300, 4:7] = 0
        np.save(self.flow, a)
        self.check(status="flow_invalid")

    def test_clocks_and_interruption_screens(self):
        a = closing()
        t = a[:, 0]
        for raw, status in (
            (a[(t < START - 6) | (t > START)], "prior_clock"),
            (a[(t < END - 6) | (t >= END)], "prior_clock"),
            (a[(t <= 77100) | (t >= 77112)], "prior_interrupted"),
        ):
            np.save(self.prior, raw)
            self.check(status=status)
        a[(t >= START - 39) & (t <= START), 1] = 5000
        np.save(self.prior, a)
        self.check(status="prior_quality")
        np.save(self.prior, closing())
        a = night()
        t = a[:, 0]
        self.check(a[t > 21600], "grid_clock")
        self.check(a[(t <= 22500) | (t >= 22512)], "grid_interrupted")
        self.check(a[(t < WHEN) | (t > WHEN + 9)], "entry_clock")
        a[(t >= WHEN - 30) & (t <= WHEN), 1] = 5025
        self.check(a, "entry_quality")

    def test_full_prefix_agreement_and_bar_availability(self):
        a, b, f = closing(), night(), minutes()

        def save(day, raw, cutoff):
            bars = []
            labels = raw[:, 0] // 60
            for m in np.unique(labels):
                if m >= (cutoff - 2) // 60:
                    continue
                p = raw[labels == m, 1]
                bars.append([m, p[0], p.max(), p.min(), p[-1], 100])
            np.save(self.data / "m3bars" / (day + ".npy"), np.array(bars))

        save(PRIOR, a, 81000)
        save(DAY, b, 31000)
        full = self.check()
        x = full.iloc[0]
        self.assertEqual({x.quality, x.open_quality, x.prev_quality}, {"aligned"})
        save(PRIOR, a, x.prev_s)
        save(DAY, b, x.s)
        np.save(self.prior, a[a[:, 0] <= x.prev_s])
        np.save(self.flow, f[(f[:, 0] >= 1275) & (f[:, 0] < 1335)])
        prefix = self.check(b[b[:, 0] <= x.s])
        pd.testing.assert_frame_equal(prefix, full, check_exact=True)
        self.check(b[b[:, 0] < x.s], "entry_clock")

    def test_altered_public_evidence_fails(self):
        x = self.check()
        for name, value in (
            ("prev_date", "2024-03-27"),
            ("prev_s", END),
            ("open_s", START + 1),
            ("s", WHEN + 10),
            ("open_quality", "warmup"),
            ("d", 0),
            ("open_side", 1),
            ("nq_minutes", 59),
            ("nq_estimated", 1),
            ("nq_delta", -599),
            ("nq_volume", 5999),
            ("nq_buy", 2700.1),
            ("nq_close", 72216),
            ("grid_s_02", GRID[2] - 10),
            ("grid_tick_13", 20900),
            ("sum_sq", 613),
            ("sigma_ticks", np.nan),
            ("r", 46),
        ):
            with self.assertRaises(ValueError):
                verify(x.assign(**{name: value}))
        with self.assertRaises(ValueError):
            verify(pd.concat([x, x]))
