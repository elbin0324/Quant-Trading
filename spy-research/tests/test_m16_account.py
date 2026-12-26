"""Portfolio invariants for the registered V16 and V17 policy contrasts."""

import unittest

import numpy as np
import pandas as pd

from quant import m16_account as events
from quant import m17_account as clocks

DAY = "2025-08-18"


def event(**kw):
    row = dict(
        date=DAY,
        s=500,
        d=1,
        visit=100,
        level=100,
        b=2,
        hit_side=1,
        hit_gross=5,
        full_reject=0.3,
        geometry_reject=0.3,
        n_entry_s=506,
        n_entry=100,
        n_split=102,
        n_split_s=521,
        n_split_reason="time",
        trigger=515,
        wide_full_direction=-3,
        wide_full_common=1,
        wide_full_side=-1,
        wide_n_follow_reason="unresolved",
        wide_n_follow_exit=np.nan,
        wide_n_follow_exit_s=900,
        wide_n_follow_trigger=800,
        wide_n_fade_reason="target",
        wide_n_fade_exit=96,
        wide_n_fade_exit_s=531,
        wide_n_fade_trigger=525,
    )
    return dict(row, **kw)


def slot(s=59400, **kw):
    cash = int(59400 <= s <= 77400)
    r = dict(
        date=DAY,
        s=s,
        pts=7,
        mark=100,
        cash=cash,
        es_return=0.5,
        all_side=1,
        all_common=1,
        all_direction=4,
        breadth_side=-cash,
        breadth_common=0 if cash else np.nan,
        breadth_direction=-4 if cash else np.nan,
        n_entry_s=s + 6,
        n_entry=100,
        n_long_exit_s=s + 100,
        n_long_exit=93,
        n_long_trigger=s + 94,
        n_long_reason="stop",
        n_short_exit_s=s + 1790,
        n_short_exit=95,
        n_short_trigger=np.nan,
        n_short_reason="time",
    )
    return dict(r, **kw)


class EventAccount(unittest.TestCase):
    def test_keep_veto_ties_and_charge_all_paths(self):
        q = pd.DataFrame([event(), event(s=510, full_reject=0.30001)])
        v = events.route(q, "v15_veto", "normal")
        self.assertEqual(len(v), 1)
        self.assertEqual(v.net.item(), 6.28)
        self.assertEqual(events.route(q, "v15", "normal").status.tolist(), ["sent", "occupied"])

    def test_common_forecast_and_missing_opposite(self):
        q = pd.DataFrame([event()])
        leg = events.route(q, "wide_full", "normal")
        self.assertEqual(leg.forecast.item(), 4)
        self.assertEqual(leg.reason.item(), "target")
        self.assertEqual(leg.net.item(), 16.28)
        self.assertEqual(events.route(q, "v15_wide", "normal").reason.item(), "unresolved")
        with self.assertRaises(ValueError):
            events.route(q.assign(wide_full_common=0), "wide_full", "normal")

    def test_coverage_and_empty_pass(self):
        q = pd.DataFrame([event(full_reject=0.31)])
        blank = events.route(q, "v15_veto", "normal")
        self.assertEqual(events.summary(blank, [DAY])["n"], 0)
        with self.assertRaises(ValueError):
            events.join(q, q.iloc[:0][events.ID])
        with self.assertRaises(ValueError):
            events.proposals(q.assign(full_reject=np.nan), "v15_veto")

    def test_paired_idle_dates(self):
        q = pd.DataFrame([event()])
        v = events.route(q, "v15", "normal")
        d = events.difference(v, v.iloc[:0], [DAY, "2025-08-19"])
        self.assertEqual(d["per_day"], 3.14)
        self.assertEqual(d["ci"], [3.14, 3.14])


class ClockAccount(unittest.TestCase):
    def test_switch_to_cash_model_and_funding(self):
        q = pd.DataFrame([slot(57600), slot(), slot(79200)])
        log = clocks.route(q, "combined", "normal")
        self.assertEqual(log.side.tolist(), [1, -1, 1])
        self.assertEqual(log.risk.tolist(), [38.72] * 3)
        self.assertEqual(log.net.tolist(), [-38.72, 21.28, -38.72])
        self.assertEqual(log.balance.iloc[-1], 29943.84)
        self.assertEqual(clocks.describe(log, [DAY])["cash_net"], 21.28)
        self.assertEqual(len(clocks.route(q, "breadth", "normal")), 1)

    def test_cash_forecast_outside_hours_forbidden(self):
        q = pd.DataFrame([slot(3600, breadth_side=1)])
        with self.assertRaises(ValueError):
            clocks.projections(q, "breadth")

    def test_scheduled_release_and_rollover(self):
        q = pd.DataFrame(
            [
                slot(n_long_reason="gap", n_long_exit_s=61500),
                slot(61200),
                slot(63000),
                slot(date="2025-08-19"),
            ]
        )
        r = clocks.route(q, "all", "normal")
        self.assertEqual(r.status.tolist(), ["sent", "occupied", "halt", "sent"])

    def test_omitted_anchor_rejected(self):
        q = pd.DataFrame([slot()])
        k = q[clocks.KEY]
        self.assertEqual(len(clocks.join(q, k, k)), 1)
        for other in (k.iloc[:0], k.assign(s=60000), pd.concat([k, k])):
            with self.assertRaises(ValueError):
                clocks.join(q, k, other)


class SupplementalWeek(unittest.TestCase):
    def test_empty_date_cannot_acquire_predictions(self):
        from tools.m17_week import DAYS, SHA, validate_coverage

        v = pd.DataFrame([dict(date=DAYS[1], s=60000, d=1)])
        c = v.drop(columns="d")
        source = {
            "sha256": SHA,
            "rows": {
                DAYS[0]: dict(first=None, last=None, n=0),
                DAYS[1]: dict(first=52000, last=68000, n=1500),
            },
        }
        validate_coverage(source, v, c)
        for invalid in (v.assign(date=DAYS[0]), v.assign(s=50000), pd.concat([v, v])):
            with self.assertRaises(ValueError):
                validate_coverage(source, invalid, c)
        with self.assertRaises(ValueError):
            validate_coverage(dict(source, sha256="not-pinned"), v, c)
