"""Synthetic closing pressure clocks, no account or market data access."""

import hashlib
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m25_clock as clock

DAY = "2024-07-16"
PRIOR = "2024-07-15"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class CloseTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.events = pd.DataFrame(
            [dict(date=DAY, prev_date=PRIOR, s=77380, d=-1, mark=24000, prev_mark=24004)]
        )
        self.scores = self.events[["date", "s"]].assign(full_side=-1)
        self.paths = pd.DataFrame(
            dict(
                date=DAY,
                s=77380,
                side=d,
                delay=lag,
                entry_s=77380 + lag,
                entry=24000,
                endpoint_s=79181,
                endpoint=23996,
            )
            for d in (-1, 1)
            for lag in (6, 12)
        )
        self.enterContext(patch.object(clock, "_contracts", return_value={DAY: "MESU4"}))
        self.enterContext(
            patch.object(clock.m21_clock, "_calendar", return_value={DAY: ("pilot", 3)})
        )
        (self.data / "m3_second").mkdir()
        self.file = self.data / f"m3_second/{DAY}.npy"
        self.fine = np.array(
            [
                [77386, 6000, 3, 6000, 3],
                [77392, 5999.75, 2, np.nan, np.nan],
                [79181, 5999.25, 2, 5999, 4],
            ]
        )
        np.save(self.file, self.fine)
        minute = [
            ("19:30", "ESU4", 6000, 6000),
            ("19:59", "ESU4", 6001, 5999),
            ("19:30", "MESU4", 6000, 6001),
            ("19:59", "MESU4", 6000, 5998.75),
            ("19:59", "MESZ4", 6100, 6100),
            ("20:00", "MESU4", 6200, 6200),
        ]
        self.dated = self.data / "tednovak.zip"
        pd.DataFrame(
            dict(ts_event=f"{DAY} {stamp}:00+00:00", symbol=symbol, open=o, close=c)
            for stamp, symbol, o, c in minute
        ).to_csv(self.dated, index=False)
        self.enterContext(patch.object(clock, "NOVAK", digest(self.dated)))
        self.spy = self.data / "spy.csv.gz"
        pd.DataFrame(
            dict(
                timestamp=[PRIOR + " 15:59:00", DAY + " 15:28:00", DAY + " 15:29:00"],
                close=[600, 599, 605],
            )
        ).to_csv(self.spy, index=False)
        self.enterContext(patch.object(clock, "SPY", {self.spy.name: digest(self.spy)}))

    def audit(self):
        report = clock.audit(self.events, self.scores, self.paths, self.data)
        result = json.loads(json.dumps(report, allow_nan=False))
        clock.verify(result, self.events, self.scores, self.paths)
        return result

    def test_right_expiry_two_clocks_and_known_spy_sign(self):
        x = self.audit()["summary"]
        self.assertEqual(x["spy"]["same"], 1)
        dated = x["dated"]["mes_minus_es"]
        self.assertEqual(
            (dated["left_ticks"], dated["right_ticks"], dated["delta_ticks"]), (5, 4, 1)
        )
        lag = x["seconds"]["by_delay"]
        self.assertEqual(lag["6"]["es_minus_original"]["delta_ticks"], -1)
        self.assertEqual(lag["6"]["mes_minus_es"]["delta_ticks"], 1)
        self.assertEqual(lag["12"]["es_minus_original"]["left_ticks"], 2)
        self.assertEqual(lag["12"]["mes_minus_es"]["matched"], 0)
        self.assertIsNone(lag["12"]["mes_minus_es"]["delta_ticks"])

    def test_no_nearest_mark_or_late_window(self):
        self.fine[-1, 0] += 1
        np.save(self.file, self.fine)
        x = self.audit()["summary"]["seconds"]["by_delay"]
        self.assertEqual(x["6"]["es_minus_original"]["missing"], 1)
        self.paths["endpoint_s"] = 79200
        with self.assertRaises(ValueError):
            self.audit()

    def test_unpriced_endpoint_or_neutral_is_never_a_zero_return(self):
        self.paths[["endpoint_s", "endpoint"]] = np.nan
        x = self.audit()["summary"]
        self.assertEqual(x["seconds"]["by_delay"]["6"]["es_minus_original"]["matched"], 0)
        self.events["prev_mark"] = 24000
        self.events["d"] = self.scores["full_side"] = 0
        x = self.audit()["summary"]
        self.assertEqual(x["signals"], 0)
        self.assertIsNone(x["dated"]["mes_minus_es"]["delta_ticks"])

    def test_tampering_or_source_change(self):
        report = self.audit()
        report["rows"][0]["seconds"]["6"]["original"] += 1
        with self.assertRaises(ValueError):
            clock.verify(report, self.events, self.scores, self.paths)
        self.spy.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.audit()
