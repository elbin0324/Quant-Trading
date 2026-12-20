"""Invented MES packets. No archive, connection or fitted model is required."""

import json
import unittest
from dataclasses import asdict

from quant.m19 import Frame, Watch
from quant.m19_account import replay
from quant.m19_signal import decide
from quant.m20 import Packet
from quant.m20_execution import audit

DAY = "2026-01-15"
PIVOT = 24028
ENTRY = 108
EXIT = 126


def book(d, s, offset, us=750000, age=2):
    # Offset is signed distance from the pivot to the liquidation side.
    bid = PIVOT + d * offset - int(d == -1)
    return Packet(s, us, age, "MES", bid, 5, bid + 1, 7)


def scenario(d=1, *, extra=(), gaps=(), stale=(), moves=None, last=701, unconfirmed=False):
    w = Watch(DAY, 100, d, PIVOT, 8)
    fs, packets = [], []
    for s in range(100, last + 1):
        es = PIVOT + d * {100: -1, 101: -8}.get(s, -6)
        packets.append(Packet(s, 0, 2, "ES", es, 3))
        shift = (moves if moves is not None else {120: 0}).get(s, -6)
        if s == 102 and unconfirmed:
            shift -= 1
        if s not in gaps:
            packets.append(book(d, s, shift, age=3 if s in stale else 2))
    packets = sorted([*extra, *packets], key=lambda x: x.received_us)
    last_book = {p.s: p for p in packets if p.symbol == "MES" and p.fresh}
    for p in packets:
        if p.symbol == "ES":
            q = last_book.get(p.s)
            fs.append(
                Frame(p.s, p.price, p.size, q.price, q.ask, q.size, q.ask_size)
                if q
                else Frame(p.s, p.price, p.size)
            )
    signal = decide(w, fs)
    report = dict(
        events=[dict(watch=asdict(w), signal=asdict(signal))],
        coverage={DAY: dict(last_s=last)},
        results={
            str(delay): {
                name: replay({DAY: fs}, [(w, signal)], confirmed=name == "challenger", delay=delay)
                for name in ("control", "challenger")
            }
            for delay in (6, 12)
        },
    )
    return report, {DAY: packets}


class QuoteAudit(unittest.TestCase):
    def test_both_directions_and_delays_reconcile_without_mutation(self):
        for d in (-1, 1):
            report, packets = scenario(d)
            snapshot = json.dumps(report, allow_nan=False)
            result = audit(report, packets)
            json.dumps(result, allow_nan=False)
            self.assertEqual(snapshot, json.dumps(report, allow_nan=False))
            self.assertEqual(len(result["orders"]), 2)
            for row in result["orders"]:
                self.assertEqual(row["arms"], ["control", "challenger"])
                self.assertEqual(row["samples"]["entry"]["boundary_age_us"], 250000)
                self.assertEqual(row["samples"]["entry"]["age"], 2)
                self.assertEqual(row["samples"]["trigger"]["s"], 120)
                self.assertEqual(row["comparison"], "same")
                self.assertEqual(row["packet_touch"]["reason"], "target")
                self.assertEqual(row["sampled_reason"], "target")
                self.assertEqual(row["first_after"]["adverse_ticks"], 0)
                self.assertTrue(row["first_after"]["entry_wire_before_arrival"])
                self.assertTrue(row["first_after"]["exit_wire_before_arrival"])
                self.assertIsNone(row["first_gap"])
            self.assertEqual(result["summary"]["6"]["after_prior_wire"], 1)
        row = audit(*scenario(unconfirmed=True))["orders"][0]
        self.assertEqual(row["arms"], ["control"])

    def test_first_packet_including_ties_and_thresholds(self):
        for d in (-1, 1):
            extra = [
                book(d, ENTRY + 1, -2, 0),
                book(d, ENTRY + 1, -4, 0),
                book(d, EXIT + 1, -9, 0),
                book(d, EXIT + 1, -1, 0),
            ]
            result = audit(*scenario(d, extra=extra))
            row = result["orders"][0]
            after = row["first_after"]
            self.assertEqual(after["entry"]["receipt_us"], ENTRY * 1_000_000)
            self.assertEqual(after["exit"]["receipt_us"], EXIT * 1_000_000)
            self.assertEqual(after["entry_adverse_ticks"], 4)
            self.assertEqual(after["exit_adverse_ticks"], 3)
            self.assertEqual(after["adverse_ticks"], 7)
            self.assertTrue(after["entry_price_tie"])
            self.assertTrue(after["exit_price_tie"])
            self.assertEqual(after["adverse_ticks_range"], [-3, 7])
            self.assertEqual(result["summary"]["6"]["after_tied_prices"], 1)
            self.assertEqual(row["packet_touch"]["reason"], "target")

    def test_intrasecond_stop_can_disappear_before_target(self):
        for d in (-1, 1):
            extra = [book(d, ENTRY + 1, -9, 0), book(d, ENTRY + 3, -15, 1000)]
            result = audit(*scenario(d, extra=extra))
            row = result["orders"][0]
            self.assertEqual(row["packet_touch"]["reason"], "stop")
            self.assertEqual(row["comparison"], "earlier")
            self.assertTrue(row["changed_barrier"])
            self.assertTrue(row["vanished_by_close"])
            self.assertEqual(row["worst_liquidation"]["s"], ENTRY + 3)
            self.assertEqual(result["summary"]["6"]["changed_barrier"], 1)
            self.assertEqual(result["orders"][1]["comparison"], "same")

    def test_receipt_tie_is_not_an_earlier_time(self):
        row = audit(*scenario(extra=[book(1, 120, -9)]))["orders"][0]
        self.assertTrue(row["changed_barrier"])
        self.assertTrue(row["opposing_touch_tie"])
        self.assertEqual(row["comparison"], "tied")

    def test_opposing_touches_can_disappear_in_one_receipt(self):
        # A later normal quote hides both tied touches before the sampled close.
        extra = [book(-1, 109, 0, 20), book(-1, 109, -9, 20)]
        result = audit(*scenario(-1, extra=extra))
        row = result["orders"][0]
        self.assertEqual(row["comparison"], "earlier")
        self.assertTrue(row["vanished_by_close"])
        self.assertTrue(row["opposing_touch_tie"])
        self.assertEqual(result["summary"]["6"]["opposing_touch_ties"], 1)

    def test_prearrival_sample_and_first_quote_at_exit_excluded_from_monitor(self):
        # A quote 1 us before entry and another exactly at exit do not count
        # as in-position packet touches. The former is still V19's mark.
        extra = [book(1, ENTRY, -9, 999999), book(1, ENTRY + 6 + 1, 0, 0)]
        row = audit(*scenario(extra=extra))["orders"][0]
        self.assertEqual(row["sampled_trigger_reason"], "stop")
        self.assertTrue(row["prearrival_trigger"])
        self.assertIsNone(row["packet_touch"])
        self.assertEqual(row["comparison"], "sample_only")
        self.assertEqual(row["first_after"]["exit"]["us"], 0)
        row = audit(*scenario(extra=extra + [book(1, ENTRY + 1, 0, 2000)]))["orders"][0]
        self.assertEqual(row["comparison"], "later")
        self.assertTrue(row["changed_barrier"])

    def test_deadline_only_and_deadline_tie(self):
        extra = [book(1, 700, -12, 1234)]
        row = audit(*scenario(extra=extra, moves={}))["orders"][0]
        self.assertEqual(row["comparison"], "packet_only")
        self.assertEqual(row["sampled_reason"], "time")
        self.assertEqual(row["exit_s"], 700)
        tie = audit(*scenario(moves={694: -9}))["orders"][0]
        self.assertEqual(tie["sampled_trigger_reason"], "stop")
        self.assertEqual(tie["sampled_reason"], "time")
        self.assertEqual(tie["comparison"], "same")

    def test_gap_preserves_order_and_withholds_sensitivity(self):
        for s, phase in ((105, "in_transit"), (ENTRY, "entry"), (109, "exposed"), (123, "exposed")):
            with self.subTest(s=s):
                row = audit(*scenario(gaps=[s]))["orders"][0]
                self.assertEqual(
                    row["first_gap"], dict(s=s, phase=phase, missing_cause="absent_unverified")
                )
                self.assertEqual(row["unknown"], s >= ENTRY)
                self.assertIsNone(row["first_after"]["adverse_ticks"])
                self.assertIsNone(row["first_after"]["entry_wire_before_arrival"])
                self.assertIsNone(row["first_after"]["exit_wire_before_arrival"])
                if s in (ENTRY, 109):
                    self.assertIsNone(row["packet_touch"])
                    self.assertEqual(row["comparison"], "unknown")
                if s == 123:
                    self.assertEqual(row["packet_touch"]["reason"], "target")
        stale = audit(*scenario(stale=[ENTRY]))["orders"][0]
        self.assertEqual(stale["missing_cause"], "stale_only")

    def test_no_filling_across_silence_or_truncated_recordings(self):
        for kwargs, cause in (
            (dict(stale=[EXIT + 1]), "stale_only"),
            (dict(gaps=[EXIT + 1]), "absent_unverified"),
            (dict(last=EXIT), "capture_end"),
        ):
            row = audit(*scenario(**kwargs))["orders"][0]
            self.assertFalse(row["unknown"])
            self.assertEqual(row["first_after"]["missing_cause"], cause)
            self.assertIsNone(row["first_after"]["exit"])
            self.assertIsNone(row["first_after"]["adverse_ticks"])
        report, packets = scenario(gaps=range(109, 150))
        segments = [dict(first_s=100, last_s=108), dict(first_s=150, last_s=701)]
        coverage = dict(days={DAY: dict(segments=segments)})
        row = audit(report, packets, coverage=coverage)["orders"][0]
        self.assertEqual(row["missing_cause"], "capture_end")

    def test_corrupt_settlements_and_raw_packet_disagreement(self):
        for field, value in (
            ("exit_s", EXIT + 1),
            ("reason", "time"),
            ("entry", 100),
            ("mae_cents", 0),
            ("trigger_s", 121),
        ):
            with self.subTest(field=field):
                report, packets = scenario()
                for arm in ("control", "challenger"):
                    report["results"]["6"][arm]["ledger"][0]["fill"][field] = value
                with self.assertRaises(ValueError):
                    audit(report, packets)
        report, _ = scenario()
        _, packets = scenario(gaps=[ENTRY + 1])
        with self.assertRaises(ValueError):
            audit(report, packets)


if __name__ == "__main__":
    unittest.main()
