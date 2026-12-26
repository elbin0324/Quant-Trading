"""As-of relative pressure, stale marks and protected minute windows."""

import unittest
from importlib.util import find_spec

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m16_context as c
    from tools import m16_context as report

DAY = "2025-01-07"
S = 57602


def fixture():
    t = np.arange(54000, 58001)
    up = t % 2
    raw = np.column_stack((t, 5000 + 0.5 * up, 20000 + up, 2000 + 0.1 * up, 20 + 0.01 * up))
    raw[t == S - 6, 2:] = [20004, 1999.6, 19.60]
    m = np.arange(900, 967)
    bars = np.column_stack((m, np.tile([5000, 5001, 4999, 5000.5, 100], (len(m), 1))))
    bars[m == 959, -1] = 400
    visits = pd.DataFrame(
        [
            dict(
                date=DAY,
                s=s,
                d=1,
                visit_s=s,
                visit=5000 + 0.5 * (s % 2),
                level=5000,
                pivot_s=57000,
                stage=1,
                current_atr=0.5,
            )
            for s in (S - 1, S, S + 3)
        ],
        index=[9, 1, 4],
    )
    return visits, raw, bars


@unittest.skipUnless(RESEARCH, "research extra")
class ContextTests(unittest.TestCase):
    def test_signed_peer_and_embargo(self):
        visits, raw, bars = fixture()
        f, a = c.measure(DAY, raw, visits, bars)
        self.assertEqual(list(f.columns), list(c.FEATURES))
        self.assertEqual(list(f.index), [9, 1, 4])
        self.assertAlmostEqual(f.at[1, "c_nq_1m"], 2)
        self.assertAlmostEqual(f.at[1, "c_nq_5m"], 2 / np.sqrt(5))
        self.assertAlmostEqual(f.at[1, "c_rty_5m"], -2 / np.sqrt(5))
        self.assertAlmostEqual(f.at[1, "c_vix_easing"], 100 * np.log(20 / 19.6))
        self.assertEqual(a.at[1, "peer_s"], S - 6)
        self.assertEqual(a.at[1, "start_1m"], S - 66)
        raw[raw[:, 0] > S - 6, 2:] = np.nan
        later = c.features(DAY, raw, visits, bars)
        pd.testing.assert_frame_equal(f.iloc[:2], later.iloc[:2])
        self.assertEqual(later.at[4, "c_nq_1m"], 0)

    def test_two_second_lag_volume_and_orientation(self):
        visits, raw, bars = fixture()
        f, a = c.measure(DAY, raw, visits, bars)
        self.assertEqual(a.volume_m.tolist(), [958, 959, 959])
        self.assertEqual(f.c_volume_surge.tolist(), [0, 2, 2])
        self.assertEqual(f.c_volume_pressure.tolist(), [0.25] * 3)
        self.assertEqual(f.at[1, "c_volume_change"], 2)
        mirrored = c.features(DAY, raw, visits.assign(d=-1), bars)
        for name in c.FEATURES:
            sign = 1 if name in ("c_volume_surge", "c_volume_change") else -1
            np.testing.assert_allclose(mirrored[name], sign * f[name])
        bars[bars[:, 0] == 959, 4] = 4998
        _, flags = c.measure(DAY, raw, visits, bars)
        self.assertEqual(flags.c_volume_surge_ok.tolist(), [1, 0, 0])

    def test_missing_archive_and_stale_peers(self):
        visits, raw, _ = fixture()
        raw[(raw[:, 0] >= S - 36) & (raw[:, 0] <= S - 6), 2] = 20008
        raw[raw[:, 0] == S - 170, 3] = np.nan
        raw[:, 4] = np.nan
        f, a = c.measure(DAY, raw, visits)
        self.assertEqual(a.at[1, "nq_age"], 30)
        self.assertEqual(a.at[1, "c_rty_1m_ok"], 1)
        self.assertEqual(a.at[1, "c_rty_5m_ok"], 0)
        for key in ("c_nq_1m", "c_nq_5m", "c_rty_pivot", "c_vix_easing", "c_volume_surge"):
            self.assertEqual(f.at[1, key], 0)
            self.assertFalse(a.at[1, key + "_ok"])

    def test_pivot_inside_embargo_is_unavailable(self):
        visits, raw, bars = fixture()
        _, a = c.measure(DAY, raw, visits.assign(pivot_s=S - 4), bars)
        self.assertEqual(a.c_nq_pivot_ok.tolist(), [0, 0, 1])

    def test_forming_bars_future_labels_and_bad_clocks(self):
        visits, raw, bars = fixture()
        f, a = c.measure(DAY, raw, visits, bars)
        report._prefix(DAY, raw, bars, visits, f, a)
        bars[bars[:, 0] >= 960, 1:] = np.nan
        future = c.features(DAY, raw, visits.assign(trigger=60000, rule=-1), bars)
        pd.testing.assert_frame_equal(f, future)
        v = visits[c.KEY].join(f)
        evidence = visits[c.KEY].join(a)
        report.validate(visits, v, evidence)
        with self.assertRaises(ValueError):
            report.validate(visits, v, evidence.assign(peer_s=visits.s - 5))
        with self.assertRaises(ValueError):
            report.validate(visits, v, evidence.assign(c_nq_5m_ok=0))
        with self.assertRaises(ValueError):
            c.features(DAY, raw, visits.assign(pivot_s=visits.s), bars)
        with self.assertRaises(ValueError):
            c.features(DAY, raw, visits.assign(current_atr=1), bars)
