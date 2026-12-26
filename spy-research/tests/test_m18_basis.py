"""Endpoint availability and a relaxed hindsight ceiling for the V15 pilot."""

import itertools
import unittest

from quant import m18_basis as m


class Basis(unittest.TestCase):
    def test_identity_preserves_direction_and_overshoot(self):
        tape = {100: (100, 99), 106: (104, 103), 700: (103, 105)}
        for d in (1, -1):
            r = m.measure(tape, "A", 100, d, 6)
            self.assertEqual((r["entry_s"], r["exit_s"]), (106, 700))
            self.assertEqual((r["entry_basis_ticks"], r["exit_basis_ticks"]), (1, -2))
            self.assertEqual(r["basis_gross"], 3.75 * d)
            self.assertEqual(r["mes_gross"], r["basis_gross"] + r["es_gross"])
            self.assertEqual(r["net_ceiling"], 0.03)
            encoded = {k: str(v) for k, v in r.items()}
            self.assertEqual(m.decode(encoded), r)
            with self.assertRaises(ValueError):
                m.decode(dict(encoded, net_ceiling="1.25"))
            with self.assertRaises(ValueError):
                m.decode(dict(encoded, entry_basis_ticks="-1"))

    def test_absent_print_never_lends_a_price(self):
        tape = {100: (90, 91), 111: (90, 90), 113: (91, 89), 700: (90, None), 701: (91, 91)}
        row = m.measure(tape, "A", 100, 1, 12)
        self.assertEqual(row["entry_status"], "es_missing")
        self.assertEqual(row["exit_status"], "mes_missing")
        for field in ("net_ceiling", "mes_move_ticks", "basis_gross", "es_gross"):
            self.assertIsNone(row[field])
        self.assertEqual(row["fee"], 6.22)

    def test_ceiling_matches_all_subsets(self):
        values = [3, -247, 128, -372, 0, -122]
        for n in range(len(values) + 2):
            choices = [
                sum(group)
                for k in range(n, len(values) + 1)
                for group in itertools.combinations(values, k)
            ]
            self.assertEqual(m.upper(values, n), max(choices, default=None))
        with self.assertRaises(ValueError):
            m.upper(values, -1)

    def test_hidden_ticks_need_strict_profit_including_all_unknown(self):
        # One known +$0.03 and one unpriced pair. Three hidden ticks yield $0.06 net.
        contacts = [("A", 100, 1), ("A", 900, 1)]
        tape = {100: (100, 100), 106: (103, 100), 112: (103, 100), 700: (100, 100), 900: (100, 100)}
        rows = [m.measure(tape, *event, delay) for event in contacts for delay in m.FEES]
        result = m.study(rows, contacts, ["A", "B"])["normal"]
        self.assertEqual(result["missing"], 1)
        self.assertIsNone(result["oracle"]["known_minimum"])
        self.assertEqual(result["oracle"]["known_with_missing"], 0.03)
        self.assertEqual(result["oracle"]["hidden_gross_per_fill"], 3.69)
        self.assertEqual(result["oracle"]["hidden_ticks_to_profit"], 3)
        with self.assertRaises(ValueError):
            m.study(rows[:-1], contacts, ["A", "B"])
