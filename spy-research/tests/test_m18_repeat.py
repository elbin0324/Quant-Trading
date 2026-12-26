"""Test the fixed-clock replication from derived first-visit inputs."""

import unittest
from types import SimpleNamespace

from quant import m18_repeat as m
from tools.m18_repeat import event_rows


def visit(s=1800):
    fields = dict(
        date="A",
        s=s,
        d=-1,
        quality="aligned",
        origin_s=s - 500,
        pivot_s=s - 400,
        turn_s=s - 100,
        excursion=4,
        visit=5000.25,
        level=5000.0,
        trigger=s + 80,
        rule=1,
        mark=5002.0,
    )
    for p, delay in (("n_", 6), ("z_", 12)):
        fields.update(
            {
                p + "entry_s": s + delay,
                p + "entry": 5000.0,
                p + "split_s": s + 80 + delay,
                p + "split": 5002.0,
                p + "split_reason": "time",
                p + "exit_s": s + 600,
                p + "exit": 4999.5,
                p + "reason": "time",
            }
        )
    return SimpleNamespace(**fields)


def coverage(n):
    return {"A": dict(status="included", marks=10100, first=n, instant=0, eligible=n)}


class Repeat(unittest.TestCase):
    def test_reserved_windows_same_contacts_both_legs(self):
        rows = event_rows("tbbo", [visit(), visit(1810), visit(2400)])
        table = m.sample(rows, coverage(3))
        self.assertEqual(table["contacts"], 3)
        row = table["normal"]["selected"]
        self.assertEqual(row["n"], 2)
        self.assertEqual((row["early_net"], row["fixed_net"], row["delta"]), (-27.44, -2.44, 25.0))
        self.assertEqual(table["stress"]["selected_stop"]["delta"], 25.0)
        self.assertEqual(table["stress"]["all"]["n"], 3)
        self.assertEqual(
            rows[0], m.decode({k: str(v) if v is not None else "" for k, v in rows[0].items()})
        )
        with self.assertRaises(ValueError):
            m.sample(rows[1:], coverage(3))
        with self.assertRaises(ValueError):
            m.sample(rows, coverage(2))

    def test_unresolved_fixed_path_never_becomes_a_zero_trade(self):
        v = visit()
        v.n_reason = "unresolved"
        v.n_exit = float("nan")
        v.n_exit_s = 82800
        rows = event_rows("july", [v])
        table = m.sample(rows, coverage(1))
        self.assertEqual(table["normal"]["all"]["paired"], 0)
        self.assertEqual(table["normal"]["all"]["fixed_reason"], {"unresolved": 1})
        self.assertIsNone(rows[0]["fixed_gross"])
        self.assertEqual(table["stress"]["all"]["paired"], 1)

    def test_bad_geometry_delay_and_lookahead_filter(self):
        rows = event_rows("tbbo", [visit()])
        for fields in (
            dict(offset_ticks=-8),
            dict(early_s=1801),
            dict(trigger_ticks=1),
            dict(trigger_s=1800),
            dict(selected=0),
            dict(kind="target"),
            dict(fixed_gross=5.0),
        ):
            with self.assertRaises(ValueError):
                m.sample([dict(rows[0], **fields), rows[1]], coverage(1))

    def test_calendar_exclusion_checked_and_copies_separate(self):
        tables = {k: coverage(1) for k in m.SOURCES}
        ticks = {
            k: dict(days={"A": dict(usable=10100, roll=False, scheduled=True)}) for k in m.SOURCES
        }
        rows = [r for k in m.SOURCES for r in event_rows(k, [visit()])]
        self.assertEqual(m.study(rows, tables, ticks)["july"]["contacts"], 1)
        ticks["tbbo"]["days"]["A"]["roll"] = True
        with self.assertRaises(ValueError):
            m.study(rows, tables, ticks)
