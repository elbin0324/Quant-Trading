"""Synthetic overnight trade clocks. No historical tapes or order submissions."""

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

    from quant import m26_clock as clock

DAY = "2024-03-11"
PRIOR = "2024-03-08"


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class OvernightTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(TemporaryDirectory()))
        self.events = pd.DataFrame(
            [
                dict(
                    date=DAY,
                    prev_date=PRIOR,
                    s=27001,
                    d=1,
                    open_s=76500,
                    prev_s=80094,
                    open_mark=24000,
                    prev_mark=24004,
                    open_side=0,
                )
            ]
        )
        self.scores = self.events[["date", "s"]].assign(full_side=1)
        self.paths = pd.DataFrame(
            dict(
                date=DAY,
                s=27001,
                side=side,
                delay=lag,
                entry_s=27001 + lag,
                entry=24000,
                endpoint_s=34203,
                endpoint=24004,
            )
            for side in (-1, 1)
            for lag in (6, 12)
        )
        self.enterContext(
            patch.object(clock.m25_clock, "_contracts", return_value={PRIOR: "MESH4", DAY: "MESM4"})
        )
        self.enterContext(
            patch.object(clock.m21_clock, "_calendar", return_value={DAY: ("pilot", 3)})
        )
        (self.data / "m3_second").mkdir()
        self.file = self.data / f"m3_second/{DAY}.npy"
        self.fine = np.array(
            [
                [27007, 6000, 3, 6000, 3],
                [27013, 5999.75, 2, np.nan, np.nan],
                [34203, 6000.75, 2, 6001, 4],
            ]
        )
        np.save(self.file, self.fine)
        # US DST changed between the price reference (Friday) and decision (Monday).
        self.minute = [
            (PRIOR, "20:14", "ESH4", 6000, 6000),
            (PRIOR, "21:14", "ESH4", 6000, 5999),
            (PRIOR, "21:15", "ESH4", 6001, 6001),
            (DAY, "05:30", "ESM4", 6000, 6003),
            (DAY, "07:29", "ESM4", 6000, 6001),
            (DAY, "05:30", "MESM4", 6000, 6003),
            (DAY, "07:29", "MESM4", 6000, 6001.25),
            (DAY, "07:29", "MESH4", 6100, 6100),
            (DAY, "07:30", "MESM4", 6200, 6200),
        ]
        self.dated = self.data / "tednovak.zip"
        self.write_minutes()

    def write_minutes(self):
        pd.DataFrame(
            dict(ts_event=f"{date} {stamp}:00+00:00", symbol=symbol, open=o, close=c)
            for date, stamp, symbol, o, c in self.minute
        ).to_csv(self.dated, index=False)
        digest = hashlib.sha256(self.dated.read_bytes()).hexdigest()
        self.enterContext(patch.object(clock.m25_clock, "NOVAK", digest))

    def audit(self):
        report = clock.audit(self.events, self.scores, self.paths, self.data)
        result = json.loads(json.dumps(report, allow_nan=False))
        clock.verify(result, self.events, self.scores, self.paths)
        return result

    def test_exact_endpoints_and_price_control_use_local_time_and_selected_expiry(self):
        summary = self.audit()["summary"]
        self.assertEqual(summary["prior_es_control"]["changed"], 1)
        timed = summary["dated"]["mes_minus_es"]
        self.assertEqual(
            (timed["left_ticks"], timed["right_ticks"], timed["delta_ticks"]), (5, 4, 1)
        )
        seconds = summary["seconds"]["by_delay"]
        self.assertEqual(seconds["6"]["es_minus_original"]["delta_ticks"], -1)
        self.assertEqual(seconds["6"]["mes_minus_es"]["delta_ticks"], 1)
        self.assertEqual(seconds["12"]["es_minus_original"]["delta_ticks"], 0)
        self.assertIsNone(seconds["12"]["mes_minus_es"]["delta_ticks"])

    def test_nearby_minute_other_contract_and_nearby_second_do_not_fill_gaps(self):
        del self.minute[6], self.minute[1]
        self.write_minutes()
        self.fine[-1, 0] += 1
        np.save(self.file, self.fine)
        summary = self.audit()["summary"]
        self.assertEqual(summary["prior_es_control"]["missing"], 1)
        self.assertEqual(summary["dated"]["mes_minus_es"]["missing"], 1)
        self.assertEqual(summary["seconds"]["by_delay"]["6"]["es_minus_original"]["missing"], 1)

    def test_unpriced_time_exit_and_no_order_are_separate(self):
        self.paths[["endpoint_s", "endpoint"]] = np.nan
        summary = self.audit()["summary"]
        self.assertEqual(summary["seconds"]["by_delay"]["6"]["es_minus_original"]["missing"], 1)
        self.assertEqual(summary["dated"]["mes_minus_es"]["matched"], 1)
        self.events["d"] = self.scores["full_side"] = 0
        summary = self.audit()["summary"]
        self.assertEqual(summary["signals"], 0)
        self.assertEqual(summary["dated"]["dates"], 1)
        self.assertIsNone(summary["dated"]["mes_minus_es"]["delta_ticks"])

    def test_invalid_prior_and_time_exit(self):
        self.events["prev_s"] = 80100
        with self.assertRaises(ValueError):
            self.audit()
        self.events["prev_s"] = 80099
        self.paths["endpoint_s"] = 34211
        with self.assertRaises(ValueError):
            self.audit()

    def test_changed_endpoint_or_private_source(self):
        report = self.audit()
        report["rows"][0]["seconds"]["6"]["original"] += 1
        with self.assertRaises(ValueError):
            clock.verify(report, self.events, self.scores, self.paths)
        self.dated.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.audit()
