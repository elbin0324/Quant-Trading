"""Portable replay, provenance and report checks with no broker, network, or private history."""

import gzip
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tools.m3_preview import report_handler

HAS_RESEARCH = all(
    importlib.util.find_spec(n) for n in ("pandas", "numpy", "sklearn", "exchange_calendars")
)
if HAS_RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m21_paths import paths
    from quant.m21_traces import readback, record, recover
    from tools.m21_audit import manifests
    from tools.m25_study import HOME, NIGHT, _horizon, signals
    from tools.m26_report import cases, policies


class Preview(unittest.TestCase):
    def test_digest_checked_before_serving_latest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "model26"
            base.mkdir()
            page = base / "report.html"
            page.write_bytes(b"Offline only")
            marks = {"report.html": hashlib.sha256(page.read_bytes()).hexdigest()}
            (base / "sha256.json").write_text(json.dumps(marks))
            self.assertIsNotNone(report_handler(Path(tmp), current=26))
            page.write_bytes(b"Changed")
            with self.assertRaises(ValueError):
                report_handler(Path(tmp), current=26)
            if HAS_RESEARCH:
                with self.assertRaises(ArithmeticError):
                    manifests(base)


@unittest.skipUnless(HAS_RESEARCH, "requires research stack")
class Archive(unittest.TestCase):
    def test_neutral_signal_is_preserved_alongside_long_control(self):
        events = pd.DataFrame({"date": ["2021-01-04"], "s": [77380], "d": [0], "open_side": [-1]})
        self.assertEqual(signals(events).full_side.iloc[0], 0)
        self.assertEqual(signals(events).base_side.iloc[0], -1)
        self.assertEqual(signals(events, True).full_side.iloc[0], 1)
        self.assertEqual(signals(events, True).base_side.iloc[0], 0)
        self.assertEqual((_horizon(HOME), _horizon(NIGHT)), (1800, 7200))

    def test_partial_example_and_gaps(self):
        df = pd.DataFrame(
            dict(
                date=["2021-01-04"] * 4,
                s=[2, 5, 7, 8],
                status=["sent"] * 4,
                gap=[1, 0, 0, 0],
                reason=["target"] * 4,
                net_cents=[10, 11, 13, -1],
                early_reason=["", "", "target", ""],
                early_exit_s=[None, None, 8, None],
                exit_s=[4, 6, 10, 12],
            )
        )
        self.assertEqual(cases(df).s.tolist(), [7, 5, 8])
        for v in (25, 26):
            self.assertIn("time", policies(v, "")["full_static"].lower())
            self.assertIn("time", policies(v, "")["full_fixed240"].lower())

    def test_approve_recover_and_reject_conflicting_tick(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "m2").mkdir()
            day = "2021-02-03"
            s = 56000
            t = np.arange(s - 300, s + 2500, 3)
            prices = 4000 + (np.arange(len(t)) % 8) * 0.25
            raw = np.column_stack([t, prices, prices, prices, prices])
            np.save(root / "m2" / (day + ".npy"), raw)
            e = pd.DataFrame(
                {
                    "date": [day] * 3,
                    "s": [s, s + 30, s + 60],
                    "d": [1] * 3,
                    "r": [12] * 3,
                    "open_side": [1] * 3,
                    "mark": [int(4 * prices[100 + i]) for i in (0, 10, 20)],
                }
            )
            sc = signals(e)
            sc.loc[2, ["base_side", "full_side"]] = 0
            out = root / "trace.gz"
            record(e, sc, out, data=root, horizon=1800)
            p = paths(day, raw, e, horizon=1800)
            self.assertIn(day, recover(e, sc, out, p, horizon=1800))
            rows = list(readback(out))
            self.assertEqual(len(rows), 2)
            rows[1][3][0] += 1
            with gzip.open(out, "wt") as f:
                for row in rows:
                    f.write(json.dumps(row) + "\n")
            with self.assertRaisesRegex(ValueError, "Overlapping"):
                recover(e, sc, out, p, horizon=1800)
