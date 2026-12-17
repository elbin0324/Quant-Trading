"""Check fixed-entry alternatives and cross-source labelling on synthetic paths."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(x) for x in ("pandas", "numpy", "exchange_calendars"))
if RESEARCH:
    import numpy as np

    from quant.v1 import render, write_csv
    from quant.v1_sensitivity import dashboard, fixed_trades, schedules

DAY = "2024-01-02"
TRADE = dict(
    date=DAY,
    time="10:05",
    side=1,
    policy="Runner",
    entry_at=36,
    horizon=8,
    risk=0.21,
    stop_cents=38,
    target_cents=63,
    net=58.77,
    reason="target",
)


@unittest.skipUnless(RESEARCH, "Requires research extras")
class Sensitivity(unittest.TestCase):
    def test_fixed_windows(self):
        tape = np.tile([100.0, 100.05, 99.99, 100, 1500], (390, 1))
        table = fixed_trades([TRADE], {DAY: tape})
        self.assertEqual(table[0]["reason"], "time")
        self.assertEqual(table[0]["net"], -4.23)
        tape[37, 1] = 100.64
        self.assertEqual(fixed_trades([TRADE], {DAY: tape})[0]["reason"], "target")
        self.assertEqual(fixed_trades([TRADE], {DAY: tape[:37]})[0]["reason"], "missing")
        self.assertEqual(fixed_trades([TRADE], {}), [])

    def test_alternate_widths(self):
        groups = schedules([TRADE], [])
        self.assertIsNone(groups["Matched Timed"][0]["target_cents"])
        self.assertEqual(groups["Matched Quick"][0]["stop_cents"], 27)
        self.assertEqual(groups["Matched Runner"][0]["target_cents"], 63)
        self.assertEqual({rows[0]["entry_at"] for rows in groups.values()}, {36})

    def test_annotation_preserves_original_report(self):
        with TemporaryDirectory() as root:
            source = Path(root)
            out = source / "checks"
            out.mkdir()
            base = render(dict(charts=[TRADE], headline="Simulation"))
            (source / "report.html").write_text(base)
            (out / "checks.json").write_text("{}")
            write_csv(
                out / "fixed-entries.csv",
                [TRADE | dict(original_reason="target", net=-4.23, reason="time")],
            )
            dashboard(source, out)
            self.assertEqual((source / "report.html").read_text(), base)
            body = (out / "report.html").read_text().split('id="payload">', 1)[1]
            data = json.JSONDecoder().raw_decode(body)[0]
            self.assertEqual(data["charts"][0]["audit"]["net"], -4.23)
            self.assertEqual(data["charts"][0]["net"], 58.77)
