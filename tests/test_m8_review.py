"""Tests for the Model 8 trade explorer and standalone report."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

from tools.m8_report import render

LIBS = all(
    find_spec(k) for k in ("numpy", "pandas", "duckdb", "exchange_calendars", "threadpoolctl")
)
if LIBS:
    import numpy as np

    from tools.m8_inspect import profile


class Review(unittest.TestCase):
    def test_escaped_inlined_json(self):
        out = render(dict(level="</script><b>"))
        self.assertNotIn("</script><b>", out)
        self.assertNotIn("__M8_JSON__", out)
        self.assertIn(r"\u003c/script>", out)


@unittest.skipUnless(LIBS, "requires research libraries")
class Profile(unittest.TestCase):
    def test_short_reverses_path_and_preserves_empty_bins(self):
        r = SimpleNamespace(entry_s=10, exit_s=42, side=-1, entry=5500, exit=5505, pts=10.0)
        chart = profile(np.array([10, 11, 12, 42]), np.array([5500, 5497, 5502, 5505]), r)
        self.assertEqual(len(chart), 16)
        self.assertEqual(chart[0], [0, 30, 30])
        self.assertEqual(chart[1], [-20, -20, -20])
        self.assertIsNone(chart[3])
        self.assertEqual(chart[15], [-50, -50, -50])

    def test_reject_misaligned_fills(self):
        r = SimpleNamespace(entry_s=10, exit_s=24, side=1, entry=4000, exit=4001, pts=7.0)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            profile(np.array([10, 25]), np.array([4000, 4001]), r)
