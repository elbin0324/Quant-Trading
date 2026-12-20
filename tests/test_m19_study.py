"""Integration checks with artificial packets and a demonstration independent of external data."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path

from quant.m19 import study
from tools.m19_replay import fixture, main

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    from quant.m19_stream import load
    from tools.m19_report import demonstration


@unittest.skipUnless(HAS_RESEARCH, "research dependencies required")
class SyntheticReplay(unittest.TestCase):
    def test_demonstration_is_replay(self):
        log = StringIO()
        with redirect_stdout(log):
            main(["--fixture"])
        result, traces = demonstration()
        self.assertEqual(json.loads(log.getvalue()), result)
        self.assertFalse(result["calendar_verified"])
        self.assertEqual(len(traces), 2)
        self.assertEqual([r["signal"]["confirmed"] for r in traces], [True, False])
        for delay in ("6", "12"):
            group = result["results"][delay]
            self.assertEqual(group["control"]["n"], 2)
            self.assertEqual(group["challenger"]["n"], 1)
            self.assertEqual(group["control"]["reserved"], 2)
            self.assertEqual(
                group["comparison"]["delta"], group["challenger"]["net"] - group["control"]["net"]
            )
        self.assertGreater(result["results"]["6"]["challenger"]["net"], 0)
        self.assertLess(result["results"]["12"]["challenger"]["net"], 0)

    def test_missing_exposed_second_does_not_become_zero_cash(self):
        snapshot = load(fixture(break_at=1477))
        report = study(snapshot, synthetic=True)
        self.assertEqual(report["coverage"]["2026-01-15"]["missing_mes"], 1)
        self.assertFalse(report["results"]["6"]["comparison"]["known"])
        self.assertIsNone(report["results"]["6"]["comparison"]["delta"])
        self.assertIsNone(report["results"]["6"]["control"]["ending"])
        # The 12-second order was still in transit at this missing observation.
        self.assertTrue(report["results"]["12"]["comparison"]["known"])

    def test_input_hash_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as name, redirect_stdout(StringIO()):
            source = Path(name) / "example.csv"
            source.write_text(fixture().read())
            out = source.with_suffix(".json")
            main(["--capture", str(source), "--out", str(out)])
            product = json.loads(out.read_text())
            self.assertIn("unverified", product["evidence"])
            self.assertEqual(len(product["source_sha256"][0]), 64)
            self.assertNotIn(str(source), out.read_text())
            with self.assertRaises(FileExistsError):
                main(["--fixture", "--out", str(out)])
            empty = Path(name) / "empty.csv"
            empty.write_text(source.read_text().splitlines()[0] + "\n")
            with self.assertRaisesRegex(ValueError, "No completed session seconds"):
                main(["--capture", str(source), str(empty)])
            with self.assertRaisesRegex(ValueError, "Duplicate session"):
                main(["--capture", str(source), str(source)])
        with self.assertRaises(ValueError):
            study({})
