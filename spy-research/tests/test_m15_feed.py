"""Endpoint repricing and strict interior-minute checks on controlled ES paths."""

import unittest
from importlib.util import find_spec
from types import SimpleNamespace

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m15_feed as feed
    from tools import m15_conflicts as conflicts
    from tools import m15_feed as report


def order(day="2024-01-08", side=1, **kwargs):
    data = dict(
        date=day,
        s=22,
        d=1,
        stage=1,
        trigger=52,
        side=side,
        entry_s=60,
        exit_s=201,
        reason="time",
        entry=5000,
        exit=5002,
        cost=3.72,
        net=10 * side - 3.72,
    )
    return SimpleNamespace(**(data | kwargs))


def tape(lag=6):
    t = np.array([60, 120 + lag, 201, 242])
    return t, np.array([5000.0, 5000.50, 5002.0, 5001.75])


def visit(**kwargs):
    return SimpleNamespace(
        **(
            dict(
                date="2024-01-08",
                s=120,
                d=1,
                stage=1,
                visit_s=120,
                visit=5000,
                level=5000,
                excursion=3.25,
                quality="aligned",
                trigger=420,
                rule=1,
                n_entry_s=126,
                n_split_reason="time",
            )
            | kwargs
        )
    )


@unittest.skipUnless(RESEARCH, "research extra")
class EndpointAudit(unittest.TestCase):
    def setUp(self):
        self.annual = np.full(1380, 5000.0)
        self.annual[2] = 5000.75
        self.annual[4] = 5001.75
        self.es = self.annual + 2
        self.mes = self.es.copy()
        self.mes[4] -= 0.25
        self.dated = ("ESH4", self.es, self.mes)

    def test_strict_boundary_inclusive_lag_and_nested_expiry(self):
        a = feed.evidence(order(), tape(), self.annual, self.dated)
        self.assertEqual(a["status"], "matched")
        self.assertEqual((a["entry_minute"], a["exit_minute"]), (2, 4))
        self.assertEqual((a["snap_entry_lag"], a["snap_exit_lag"]), (6, 2))
        self.assertEqual((a["snap_entry_ticks"], a["annual_exit_ticks"]), (2, -1))
        self.assertEqual(a["annual_clock_same"], 2)
        self.assertEqual(a["annual_clock_prev"], 0)
        self.assertEqual(a["symbol"], "ESH4")
        self.assertEqual(a["dated_status"], "matched")

    def test_nested_missing_does_not_remove_primary_pair(self):
        self.mes[4] = np.nan
        a = feed.evidence(order(), tape(), self.annual, self.dated)
        self.assertEqual(a["status"], "matched")
        self.assertEqual(a["dated_status"], "dated_mes_missing")
        self.assertNotIn("dated_es_entry_ticks", a)
        self.annual[4] = np.nan
        b = feed.evidence(order(), tape(), self.annual, self.dated)
        self.assertEqual(b["status"], "annual_missing")

    def test_never_roll_delay_forward_or_cross_a_break(self):
        self.assertEqual(
            feed.evidence(order(), tape(7), self.annual, None)["status"], "snapshot_missing"
        )
        for row, expected in [
            (order(exit_s=90), "same_minute"),
            (order("2021-06-25", exit_s=80080), "segment_end"),
            (order("2021-06-28", exit_s=80080), "eligible"),
            (order(exit_s=82790), "segment_end"),
            (order("2026-08-03"), "outside_window"),
            (order(reason="cancel", entry_s=None), "cancel"),
            (order(reason="unresolved", exit_s=None), "unresolved"),
        ]:
            self.assertEqual(feed.boundaries(row)[0], expected)
        with self.assertRaises(ValueError):
            feed.evidence(order(entry_s=61), tape(), self.annual, self.dated)
        with self.assertRaises(ValueError):
            feed.opens(np.array([[1, 5000], [1, 5000]]))

    def test_paired_signed_prices_and_replay_checks(self):
        rows = [order(), order("2024-02-02"), order("2024-03-01", -1)]
        days = ["2023-12-01", *(r.date for r in rows)]
        orders = pd.DataFrame([vars(r) for r in rows])
        prices = pd.DataFrame([feed.evidence(r, tape(), self.annual, self.dated) for r in rows])
        r = report.study(orders, prices.iloc[::-1], days)
        self.assertEqual(r["dated"]["calendar_months"], 4)
        self.assertEqual(r["dated"]["per_trade"]["months"], 3)
        totals = r["dated"]["totals"]
        self.assertEqual(totals["retiming"], -3.75)
        self.assertEqual(totals["source"], -1.25)
        self.assertEqual(totals["combined"], -5)
        self.assertEqual(totals["dated_source"], 0)
        self.assertEqual(totals["micro"], -1.25)
        self.assertEqual(r["broad"]["within_tick"]["both"]["n"], 3)
        for key, value in [
            ("entry_minute", 1),
            ("snap_entry_lag", 7),
            ("annual_exit_ticks", 1.5),
            ("dated_status", "no_primary"),
            ("symbol", "MESH4"),
            ("annual_clock_same", 3),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                feed.validate(orders, prices.assign(**{key: value}))
        with self.assertRaises(ValueError):
            feed.validate(orders, prices.iloc[1:])

    @unittest.skipUnless(find_spec("duckdb"), "archive extra")
    def test_dst_sunday_reopening_and_previous_session_volume(self):
        raw = []
        for ts, esh, esm in [
            ("2024-03-08 21:00:00+00:00", 20, 1),
            ("2024-03-10 22:00:00+00:00", 5, 30),
            ("2024-03-11 22:00:00+00:00", 20, 1),
        ]:
            for i, (symbol, v) in enumerate(
                zip(["ESH4", "ESM4", "MESH4", "MESM4"], [esh, esm, 1, 100], strict=True)
            ):
                raw.append(
                    dict(
                        ts_event=ts,
                        symbol=symbol,
                        volume=v,
                        open=5000 + i,
                        high=5010,
                        low=4990,
                        close=5000,
                        publisher=1,
                        rtype=33,
                        instrument=i + 1,
                    )
                )
        bars = pd.DataFrame(raw)
        selected = feed.contracts(bars)
        self.assertEqual(list(selected), ["2024-03-11", "2024-03-12"])
        self.assertEqual(selected["2024-03-11"][0], "ESH4")
        self.assertEqual(selected["2024-03-11"][2][0], 5002)
        self.assertEqual(selected["2024-03-12"][0], "ESM4")
        self.assertEqual(selected["2024-03-12"][2][0], 5003)
        with self.assertRaises(ValueError):
            feed.contracts(pd.concat([bars, bars.tail(1)]))


@unittest.skipUnless(RESEARCH, "research extra")
class EarlierBarrier(unittest.TestCase):
    def setUp(self):
        self.bars = np.full((2, 12), 5000.0)
        self.bars[0, [2, 6]] = 5002  # touch minute and minute ending exactly at trigger
        self.bars[1, 4] = 4998.25  # round 1.625 point boundary out to 1.75

    def test_strictly_inside_and_opposite_first(self):
        v = visit()
        record = conflicts.evidence(v, self.bars)
        self.assertEqual(record["trace"], ".L.")
        self.assertEqual(record["deep_trace"], "...")
        self.assertEqual(record["hit_minute"], 4)
        both = SimpleNamespace(**(vars(v) | record))
        self.assertEqual(conflicts.classify(both), ("opposite", "lower", False))
        both.hit = "both"
        with self.assertRaises(ValueError):
            conflicts.classify(both)

    def test_post_fill_subset_and_timeouts(self):
        self.bars[1, 2] = 4997.5
        v = visit(visit_s=119, n_entry_s=125)
        row = SimpleNamespace(**(vars(v) | conflicts.evidence(v, self.bars)))
        self.assertEqual(conflicts.classify(row), ("ambiguous", "lower", True))
        v = visit(trigger=np.nan, rule=np.nan)
        row = SimpleNamespace(**(vars(v) | conflicts.evidence(v, self.bars)))
        self.assertEqual(conflicts.classify(row), ("timeout", "lower", True))

    def test_explicit_uncheckable_cases(self):
        self.bars[0, 3] = np.nan
        for change, expected in [
            (dict(trigger=126), "by_entry"),
            (dict(trigger=120, visit=5002), "at_contact"),
            (dict(trigger=240), "no_full_minute"),
            (dict(date="2026-08-03"), "outside_window"),
            (dict(n_split_reason="gap"), "interrupted"),
            ({}, "missing_minute"),
        ]:
            self.assertEqual(conflicts.evidence(visit(**change), self.bars)["status"], expected)
