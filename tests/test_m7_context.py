import importlib.util
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from tools.m7_context import KEYS, SYMBOLS, _build, _closes, features


class TestM7Context(unittest.TestCase):
    def setUp(self):
        self.sessions = [date(2020, 1, 1) + timedelta(days=i) for i in range(70)]
        self.tables = {
            symbol: {d: float(i + 1) for i, d in enumerate(self.sessions)} for symbol in SYMBOLS
        }

    def row(self, i):
        d = self.sessions[i].isoformat()
        return _build([d], self.sessions, self.tables)[d]

    def test_ratios_and_strictly_earlier_standardization(self):
        self.tables["VXN"][self.sessions[60]] = 122.0
        self.tables["RVX"][self.sessions[60]] = 91.5
        self.tables["SKEW"][self.sessions[60]] = 1_000.0
        r = self.row(61)
        self.assertEqual(tuple(r), KEYS)
        self.assertEqual(r["m_known"], 1.0)
        self.assertEqual(r["m_vix"], 61.0)
        self.assertEqual(r["m_vxn_ratio"], 2.0)
        self.assertEqual(r["m_rvx_ratio"], 1.5)
        self.assertAlmostEqual(r["m_vix_z"], (61 - 30.5) / math.sqrt((60**2 - 1) / 12))
        self.assertEqual(r["m_skew_z"], 4.0)
        self.assertEqual(r["m_vxn_ratio_z"], 0.0)
        for s in SYMBOLS:
            for d in self.sessions[61:]:
                self.tables[s][d] *= 100
        self.assertEqual(self.row(61), r)

    def test_missing_sessions_and_warmup(self):
        unavailable = dict.fromkeys(KEYS, 0.0)
        self.assertEqual(self.row(0), unavailable)
        self.assertEqual(self.row(60), unavailable)
        del self.tables["SKEW"][self.sessions[61]]
        self.assertEqual(self.row(62), unavailable)
        self.assertEqual(self.row(63)["m_vix"], 63.0)
        for d in self.sessions[40:45]:
            del self.tables["VIX"][d]
        self.assertEqual(self.row(69), unavailable)

    def test_bad_closes(self):
        for value in ("0", "-1", "nan", "inf", "13\n01/02/2020,12"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _closes("VVIX", f"DATE,VVIX\n01/02/2020,{value}".encode())
        for payload in (b"DATE,VVIX\n", b"DATE,OPEN\n01/02/2020,12"):
            with self.assertRaises(ValueError):
                _closes("VVIX", payload)

    @unittest.skipUnless(importlib.util.find_spec("exchange_calendars"), "research extra")
    def test_local_csv_and_prior_half_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for s in SYMBOLS:
                field = s if s in ("SKEW", "VVIX") else "CLOSE"
                with (folder / f"{s}.csv").open("w") as f:
                    f.write(f"DATE,{field}\n")
                    for i in range(120):
                        d = date(2024, 12, 2) - timedelta(days=i)
                        f.write(f"{d:%m/%d/%Y},{i + 1}\n")
            days = ["2024-12-02", "2024-11-29"]
            r = features(iter(days), folder=folder)
            # Friday Nov 29 closed early, Thursday Nov 28 was Thanksgiving.
            self.assertEqual(r[days[0]]["m_vix"], 4.0)
            self.assertEqual(r[days[1]]["m_vix"], 6.0)
            self.assertEqual(features([days[0]], folder=folder)[days[0]], r[days[0]])
            self.assertEqual(features([], folder=folder), {})

    @unittest.skipUnless(importlib.util.find_spec("pandas"), "research extra")
    def test_evening_availability_boundary(self):
        import numpy as np
        import pandas as pd

        from quant.m7_state import prepare

        tape = np.array([[8099, 4000, 13000, 1850, 20, 1], [8100, 4001, 13000, 1850, 20, 2]])
        offers = pd.DataFrame({"trigger": tape[:, 0], "atr": 1.0, "plan": "sweep", "d": 1})
        daily = self.row(61)
        state = prepare("2024-05-08", tape, offers, daily)
        for key, value in daily.items():
            self.assertEqual(state[key].tolist(), [0.0, value])
