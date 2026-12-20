"""Synthetic exact-clock MES fills, mirrored paths, irreversible stops and gaps."""

import json
import unittest
from dataclasses import replace

from quant.m19 import Frame, Signal, Watch
from quant.m19_fill import reserve, settle

P = 20000
T = 1000
DECISION = T + 5
END = T + 600


def scenario(d=1, *, bids=None, missing=(), last=END):
    """Mirror a one-tick MES book and ES path around the pivot."""
    watch = Watch("2026-04-06", T, d, P, 20)
    signal = Signal("ready", T + 2, DECISION, P - 23 * d, True)
    frames = []
    for s in range(T, last + 1):
        es = {
            T: 19996,
            T + 1: 19990,
            T + 2: 19978,
            T + 3: 19981,
            T + 4: 19984,
            DECISION: 19985,
        }.get(s)
        if es is not None:
            es = P + d * (es - P)
        b = (bids or {}).get(s, 19985)
        bid, ask = (b, b + 1) if d == 1 else (2 * P - b - 1, 2 * P - b)
        if s in missing:
            bid = ask = None
        frames.append(Frame(s, es, bid=bid, ask=ask))
    return watch, signal, frames


class Committed(unittest.TestCase):
    def test_both_sides_spread_paid_once_and_stress_charged_in_prices(self):
        for d in (-1, 1):
            w, s, f = scenario(d)
            self.assertEqual(reserve(w, s, f[:6]), 1497)
            for lag, haircut in [(6, 0), (12, 1)]:
                r = settle(w, s, f, lag)
                json.dumps(r, allow_nan=False)
                self.assertEqual(
                    (r["reason"], r["entry_s"], r["exit_s"]), ("time", DECISION + lag, END)
                )
                self.assertEqual(r["entry"], P + d * (-14 + haircut))
                self.assertEqual(r["exit"], P + d * (-15 - haircut))
                self.assertEqual(
                    (r["gross_cents"], r["fee_cents"], r["net"]),
                    (-125 - 250 * haircut, 122, -247 - 250 * haircut),
                )
                self.assertEqual(r["unearned_ticks"], 7)
                self.assertEqual(
                    (r["entry_slippage_ticks"], r["exit_slippage_ticks"]), (haircut, haircut)
                )
                self.assertEqual(
                    (r["mae_ticks"], r["mae_cents"]), (1 + haircut, 247 + 250 * haircut)
                )

    def test_first_trigger_wins_even_with_later_stop_and_gap_after_exit(self):
        for d in (-1, 1):
            f = DECISION + 6
            bids = {f: 19987, f + 1: 19999, f + 2: 20000, f + 3: 19970, f + 8: 19976}
            w, s, frames = scenario(d, bids=bids, missing=(f + 9,), last=f + 9)
            r = settle(w, s, frames, 6)
            self.assertEqual((r["reason"], r["trigger_s"], r["exit_s"]), ("target", f + 2, f + 8))
            self.assertEqual((r["entry_slippage_ticks"], r["exit_slippage_ticks"]), (2, 24))
            self.assertEqual((r["mae_ticks"], r["net"]), (18, -1622))
            self.assertEqual(r, settle(w, s, frames[:-1], 6))

    def test_arrival_through_stop_or_target_remains_committed(self):
        for d in (-1, 1):
            for lag in (6, 12):
                f = DECISION + lag
                bids = {f: 19977, f + lag: 19700}
                w, s, frames = scenario(d, bids=bids, missing=(f - 1,), last=f + lag)
                r = settle(w, s, frames, lag)
                self.assertEqual((r["reason"], r["trigger_s"], r["exit_s"]), ("stop", f, f + lag))
                self.assertLess(r["net"], -30000)
                self.assertGreater(r["mae_cents"], reserve(w, s, frames))
                w, s, frames = scenario(d, bids={f: 20001}, last=f + lag)
                r = settle(w, s, frames, lag)
                self.assertEqual((r["reason"], r["trigger_s"], r["exit_s"]), ("target", f, f + lag))
                self.assertLess(r["net"], 0)

    def test_missing_entry_active_in_transit_exit_and_short_tail(self):
        f = DECISION + 6
        for gap in [f, f + 1, f + 3, f + 8]:
            w, s, frames = scenario(bids={f + 2: 20001}, missing=(gap,))
            r = settle(w, s, frames, 6)
            self.assertEqual((r["reason"], r["missing_s"], r["net"]), ("unknown", gap, None))
            self.assertEqual(r["entry"] is None, gap == f)
            self.assertIsNone(r["exit"])
            self.assertIsNone(r["exit_s"])
            if gap > f + 2:
                self.assertEqual(r["trigger_reason"], "target")
        w, s, frames = scenario(last=END - 1)
        r = settle(w, s, frames, 6)
        self.assertEqual((r["reason"], r["missing_s"]), ("unknown", END))

    def test_prequeued_deadline_and_displayed_trigger_side(self):
        for t in (END - 12, END - 4, END):
            r = settle(*scenario(bids={DECISION + 12: 19978, t: 19977}), 12)
            self.assertEqual((r["reason"], r["exit_s"]), ("time", END))
            self.assertEqual((r["trigger_reason"], r["trigger_s"]), ("stop", t))
        # 19,999 bid and 20,000 ask on a long cannot take profit at the bid.
        r = settle(*scenario(bids={DECISION + 12: 19999}), 12)
        self.assertIsNone(r["trigger_s"])

    def test_no_unsafe_or_late_commitment_and_no_favorable_skip(self):
        for bad in (19977, 19976, 19997):
            with self.assertRaises(ValueError):
                reserve(*scenario(bids={DECISION: bad}))
        w, s, frames = scenario()
        for bad in (
            replace(s, status="missing"),
            replace(s, decision_s=T + 576),
            replace(s, stop=None),
        ):
            with self.assertRaises(ValueError):
                settle(w, bad, frames, 6)
        with self.assertRaises(ValueError):
            settle(w, s, frames, 7)
        with self.assertRaises(ValueError):
            reserve(*scenario(missing=(DECISION,)))
        self.assertEqual(settle(w, replace(s, confirmed=False), frames, 6)["net"], -247)
