"""Paired ES clocks retain the frozen contacts and separate missingness from decisions."""

import unittest

from quant import m18_hold as hold


class Hold(unittest.TestCase):
    def test_selection_reserves_deadline_ignoring_price_and_early_exit(self):
        events = [("A", 699, -1), ("A", 100, 1), ("A", 700, -1), ("B", 150, 1), ("B", 150, -1)]
        self.assertEqual(hold.selected(events), {("A", 100, 1), ("A", 700, -1), ("B", 150, -1)})

    def test_crossing_side_and_deadline_precedence(self):
        r = dict(s="100", d="-1", rule="-1", trigger="690.0")
        self.assertEqual(hold.kind(r, 6), "target")
        self.assertEqual(hold.kind(dict(r, rule="1"), 6), "stop")
        self.assertEqual(hold.kind(r, 12), "deadline")
        self.assertEqual(hold.kind(dict(r, trigger="694"), 6), "deadline")
        self.assertEqual(hold.kind(dict(r, trigger=""), 6), "deadline")

    def test_known_pairs_gap_cancel_unknown_and_concentration(self):
        self.assertEqual(hold.gross(-1, 2, -1, "gap"), 3.75)
        self.assertEqual(hold.gross(1, None, None, "cancel"), 0)
        self.assertIsNone(hold.gross(1, 2, None, "unresolved"))
        with self.assertRaises(ValueError):
            hold.gross(1, 2, None, "time")
        rows = [
            dict(
                date="A",
                early_reason="time",
                early_gross=5.0,
                fixed_reason="time",
                fixed_gross=10.0,
            ),
            dict(
                date="B",
                early_reason="time",
                early_gross=100.0,
                fixed_reason="unresolved",
                fixed_gross=None,
            ),
            dict(
                date="C",
                early_reason="cancel",
                early_gross=0.0,
                fixed_reason="cancel",
                fixed_gross=0.0,
            ),
            dict(
                date="D",
                early_reason="gap",
                early_gross=-1.25,
                fixed_reason="gap",
                fixed_gross=-1.25,
            ),
        ]
        result = hold.summarize(rows, 372, ["A", "B", "C", "D"])
        self.assertEqual((result["n"], result["paired"]), (4, 3))
        self.assertEqual(result["fixed_reason"]["unresolved"], 1)
        self.assertEqual(result["fixed_net"], 1.31)
        self.assertEqual(result["early_net"], -3.69)
        self.assertEqual(result["fixed_ex_two"], -4.97)
        self.assertEqual(result["delta"], 5.0)

    def test_contact_clocks_and_paired_values_checked(self):
        source = dict(visit="5000", trigger="200", rule="1", s="100", d="1")
        contacts = {("A", 100, 1): source}
        basis, rows = {}, []
        for delay, pre in [(6, "n_"), (12, "z_")]:
            for field, value in (
                ("entry", 5000.25),
                ("entry_s", 100 + delay),
                ("split", 5001.25),
                ("split_s", 200 + delay),
                ("split_reason", "time"),
            ):
                source[pre + field] = str(value)
            basis["A", 100, 1, delay] = dict(basis_gross=0.0, es_gross=10.0)
            rows.append(
                dict(
                    date="A",
                    s=100,
                    d=1,
                    delay=delay,
                    entry_s=100 + delay,
                    early_s=200 + delay,
                    fixed_s=700,
                    entry_ticks=1,
                    early_ticks=5,
                    fixed_ticks=9,
                    kind="target",
                    early_reason="time",
                    fixed_reason="time",
                    selected=1,
                    exact=1,
                    early_gross=5.0,
                    fixed_gross=10.0,
                )
            )
        report = hold.study(rows, contacts, basis, ["A"])
        self.assertEqual(report["stress"]["all"]["delta"], 5.0)
        for change in (dict(selected=0), dict(entry_s=101), dict(fixed_ticks=8), dict(fixed_s=701)):
            with self.assertRaises(ValueError):
                hold.validate([dict(rows[0], **change), rows[1]], contacts, basis)
