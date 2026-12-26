"""Cross-component tests. No market recordings or network required."""

import contextlib
import io
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from quant.m20 import run
from tools.m17_report import explanation
from tools.m19_replay import fixture
from tools.m20_replay import example, main

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))


class Attribution(unittest.TestCase):
    def test_trigger_or_due(self):
        row = dict(
            path="early", s="100", side="-1", d="1", date="x", scenario="normal", reason="time"
        )
        source = dict(trigger="693", rule="1")
        marks = {("x", "100", "1"): source}
        self.assertEqual(explanation(row, marks, {}), ("stop", 693, 699))
        row["side"] = "1"
        self.assertEqual(explanation(row, marks, {}), ("target", 693, 699))
        source["trigger"] = "694"
        self.assertEqual(explanation(row, marks, {}), ("deadline", 694, 700))
        row["reason"] = "gap"
        self.assertEqual(explanation(row, marks, {}), ("gap", 694, 700))

    def test_requires_window(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["--capture", "fake.csv"])


@unittest.skipUnless(RESEARCH, "Requires research extras")
class Audit(unittest.TestCase):
    def test_packet_does_not_rewrite_account(self):
        from quant.m19 import study
        from quant.m19_stream import load

        r = example()
        self.assertFalse(r["live_eligible"])
        self.assertEqual(r["coverage"]["missing"], ["2026-01-14"])
        self.assertFalse(r["coverage"]["coverage_complete"])
        expected = study(
            {"2026-01-14": [], **load(fixture()), **load(fixture("2026-01-16", -1, confirm=False))},
            synthetic=True,
        )
        self.assertEqual(r["baseline"], expected)
        self.assertEqual(len(r["journal"]), len(expected["events"]))
        self.assertEqual(r["execution"]["summary"]["6"]["changed_barrier"], 1)
        self.assertEqual(r["execution"]["summary"]["12"]["changed_barrier"], 0)
        order = r["execution"]["orders"][0]
        self.assertTrue(order["vanished_by_close"])
        self.assertEqual(order["sampled_trigger_reason"], "target")
        self.assertEqual(order["packet_touch"]["reason"], "stop")
        self.assertEqual(order["packet_touch"]["receipt_us"], 59078050000)
        json.dumps(r, allow_nan=False)

    def test_file_provenance(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            source = Path(tmp) / "input.csv"
            out = Path(tmp) / "result.json"
            source.write_text(fixture().getvalue())
            argv = [
                "--capture",
                str(source),
                "--start",
                "2026-01-15",
                "--end",
                "2026-01-15",
                "--out",
                str(out),
            ]
            main(argv)
            result = json.loads(out.read_text())
            self.assertFalse(result["live_eligible"])
            self.assertIn("unverified", result["evidence"])
            self.assertEqual(len(result["source_sha256"][0]), 64)
            with self.assertRaises(FileExistsError):
                main(argv)
            with (
                patch("tools.m20_replay.digest", side_effect=["a", "b"]),
                self.assertRaisesRegex(ValueError, "changed"),
            ):
                main(argv)

    def test_empty(self):
        with self.assertRaises(ValueError):
            run([], "2026-01-15", "2026-01-15")

    def test_shared_draws_and_uneven_months(self):
        import numpy as np

        from quant.m20_selection import bands

        x = np.array([[1, -1, 0], [2, -2, 0], [6, -6, 0]], float)
        days = np.array([1, 2, 1])
        avg, se, q = bands(x * 100, days, seed=90, draws=500)
        self.assertEqual(avg.tolist(), [2.25, -2.25, 0])
        self.assertAlmostEqual(se[0], np.sqrt(1.5 * (1.25**2 + 2.5**2 + 3.75**2)) / 4)
        sampled = []
        for draw in np.random.default_rng(90).integers(0, 3, (500, 3)):
            value = x[draw, 0].sum() / days[draw].sum()
            sampled.append(abs(value - avg[0]) / se[0])
        self.assertAlmostEqual(q, np.quantile(sampled, 0.95))
        self.assertEqual(bands([[0], [0]], [1, 1])[2], 0)
        with self.assertRaises(ValueError):
            bands([[1], [2]], [1, 0])

    def test_different_forecast_tasks(self):
        import pandas as pd

        from quant.m20_forecasts import pairs, score_one, summarize

        self.assertEqual(pairs(pd.Series([0.5, 0.5, 0.7]), pd.Series([True, False, True])), (3, 2))
        one = pd.DataFrame(
            dict(q_result=["reject", "break", "expiry"], full_reject=[0.8, 0.9, 0.1])
        )
        s = summarize([score_one(one, "full")])
        self.assertEqual(s["rejection"], 0.5)
        self.assertEqual(s["direction_given_cross"], 0)
        self.assertEqual(s["any_cross"], 1)
