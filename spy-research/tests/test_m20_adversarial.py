"""Attack the complete offline V20 replay using invented ES trades and MES quotes."""

import csv
import json
import unittest
from importlib.util import find_spec
from io import StringIO

from quant.m4_quotes import HEADER
from quant.m20 import run
from tools.m19_replay import fixture

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
DAY = "2026-01-15"
NEXT = "2026-01-16"
# The first synthetic swing. All indices below refer to *ending* receipt seconds.
CONTACT, ADVERSE, DECISION = 59038, 59056, 59071
ENTRY, DEADLINE = DECISION + 6, CONTACT + 600


def tape(direction=1):
    reader = csv.reader(fixture(DAY, direction))
    next(reader)
    return {s: [es, mes] for s, (es, mes) in enumerate(zip(reader, reader, strict=True), 57601)}


def source(records, *, start=0, end=82800):
    stream = StringIO()
    stream.write(HEADER + "\n")
    writer = csv.writer(stream)
    for s, rows in records.items():
        if start <= s <= end:
            writer.writerows(rows)
    stream.seek(0)
    return stream


def book(row, bid, ask):
    row[5:7] = (str(bid / 4), str(ask / 4))


def quote(records, s, us, bid):
    row = records[s][-1].copy()
    row[0] = row[0].split(".")[0] + f".{us:06d}Z"
    book(row, bid, bid + 1)
    return row


def order(report, delay):
    rows = report["execution"]["orders"]
    return next(r for r in rows if r["day"] == DAY and r["delay"] == delay)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class SystemChallenge(unittest.TestCase):
    def replay(self, *sources, start=DAY, end=DAY):
        report = run(list(sources), start, end, synthetic=True)
        self.assertFalse(report["live_eligible"])
        self.assertIsNone(report["economics"]["period_net_cents"])
        self.assertIsNone(report["economics"]["activity_bounds"]["period_cadence"])
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        return report

    def test_invalid_numeric_packets_fail_before_replay(self):
        records = tape()
        for field, value in ((5, "6000.00000000000000000000000000001"), (8, "1e-99999999")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                row = records[57601][1]
                original, row[field] = row[field], value
                try:
                    self.replay(source(records, end=57603))
                finally:
                    row[field] = original

    def test_tied_es_prints_change_audit_without_rewriting_decision(self):
        records = tape()
        # Opposing prints arrive in the same batch as each sampled ES close.
        for s, prices in (
            (CONTACT, [24020]),
            (ADVERSE, [24036]),
            (ADVERSE + 1, [24022, 24009]),
        ):
            for price in reversed(prices):
                row = records[s][0].copy()
                row[9] = str(price / 4)
                records[s].insert(0, row)
        full = self.replay(source(records))
        # The last interval is discarded. Nothing after the decision is available here.
        cut = self.replay(source(records, end=DECISION + 1))
        item = full["journal"][0]
        self.assertEqual(cut["journal"][0], item)
        self.assertEqual((item["status"], item["decision_s"]), ("ready", DECISION))
        self.assertEqual(full["baseline"]["events"][0]["signal"]["stop"], 24016)
        path = item["packet_path"]
        self.assertEqual(path["contact_touch"]["side"], "adverse")
        self.assertEqual(path["boundary"], "adverse")
        self.assertEqual(path["first_touch"]["side"], "favorable")
        self.assertEqual(path["first_touch"]["receipt_us"], path["boundary_es"]["receipt_us"])
        self.assertLess(path["first_touch"]["index"], path["boundary_es"]["index"])
        self.assertTrue(path["first_touch"]["vanished"])
        self.assertTrue(path["first_recovery"]["vanished"])
        self.assertEqual(path["extra_adverse_ticks"], 8)
        self.assertTrue(order(cut, 6)["unknown"])
        self.assertFalse(order(full, 6)["unknown"])

    def test_touch_interval_includes_arrival_and_excludes_settlement(self):
        records = tape()
        for s in range(ENTRY, DEADLINE + 2):
            book(records[s][1], 24024, 24025)
        # A deep stop just before entry vanishes within its own receipt batch.
        records[ENTRY].extend(quote(records, ENTRY, 999999, b) for b in (23900, 24024))
        # The exact exit boundary can inform subsequent price sensitivity only.
        records[DEADLINE + 1].insert(0, quote(records, DEADLINE + 1, 0, 23900))
        records[ENTRY + 1].insert(0, quote(records, ENTRY + 1, 0, 24024))
        before = self.replay(source(records))
        self.assertIsNone(order(before, 6)["packet_touch"])
        book(records[ENTRY + 1][0], 24016, 24017)
        after = self.replay(source(records))
        self.assertEqual(before["baseline"], after["baseline"])
        self.assertEqual(before["coverage"], after["coverage"])
        self.assertEqual(before["economics"], after["economics"])
        audit = order(after, 6)
        self.assertEqual(audit["sampled_reason"], "time")
        self.assertEqual(audit["comparison"], "packet_only")
        self.assertEqual(audit["samples"]["entry"]["receipt_us"], ENTRY * 1_000_000 - 1)
        self.assertEqual(audit["packet_touch"]["receipt_us"], ENTRY * 1_000_000)
        self.assertEqual(audit["packet_touch"]["reason"], "stop")
        self.assertEqual(audit["worst_liquidation"]["bid"], 24016)
        self.assertEqual(audit["first_after"]["exit"]["receipt_us"], DEADLINE * 1_000_000)
        self.assertEqual(audit["first_after"]["adverse_ticks"], -8 + 124)
        self.assertEqual(after["baseline"]["results"]["6"]["control"]["net"], -247)

    def test_same_stale_second_locks_one_delay_and_invalidates_other_sensitivity(self):
        records = tape()
        # First MES stamp is two seconds old at entry. The next is three seconds old.
        for s in (ENTRY, ENTRY + 1):
            records[s][1][1] = records[ENTRY - 1][1][1]
        report = self.replay(source(records), fixture(NEXT, -1), end=NEXT)
        for delay, phase in ((6, "exposed"), (12, "in_transit")):
            audit = order(report, delay)
            self.assertEqual(audit["unknown"], delay == 6)
            self.assertEqual(
                audit["first_gap"], dict(s=ENTRY + 1, phase=phase, missing_cause="stale_only")
            )
            self.assertIsNone(audit["first_after"]["adverse_ticks"])
        self.assertEqual(order(report, 6)["samples"]["entry"]["age"], 2)
        for arm in ("control", "challenger"):
            early = report["baseline"]["results"]["6"][arm]
            self.assertIsNone(early["daily"][NEXT]["balance"])
            self.assertEqual(early["daily"][NEXT]["sent"], 0)
            late = report["baseline"]["results"]["12"][arm]
            self.assertTrue(late["complete"])
            self.assertEqual(late["daily"][NEXT]["sent"], 1)
        self.assertIsNone(report["economics"]["scenarios"]["6"]["paired"])

    def test_first_receipt_after_arrival_can_have_a_prior_source_stamp(self):
        records = tape()
        reference = self.replay(source(records))
        original = order(reference, 6)
        # Keep both arrivals, all receipt timestamps, prices and quantities unchanged.
        # The same wire second as the preceding quote remains fresh under V19.
        for s in (original["entry_s"], original["exit_s"]):
            records[s + 1][1][1] = records[s][1][1]
        delayed = self.replay(source(records))
        self.assertEqual(reference["baseline"], delayed["baseline"])
        self.assertEqual(reference["coverage"], delayed["coverage"])
        current = order(delayed, 6)
        first = current["first_after"]
        self.assertEqual(first["adverse_ticks"], original["first_after"]["adverse_ticks"])
        for side in ("entry", "exit"):
            arrival = current[side + "_s"]
            p = first[side]
            self.assertEqual(p["receipt_us"], arrival * 1_000_000 + 125000)
            self.assertEqual(p["s"] - p["age"], arrival - 1)
            self.assertFalse(original["first_after"][side + "_wire_before_arrival"])
            self.assertTrue(first[side + "_wire_before_arrival"])

    def test_restart_cannot_complete_a_tail_or_clear_exposure(self):
        records = tape()
        # Source one ends inside ENTRY+1. Source two starts after 12 missing boundaries.
        report = self.replay(
            source(records, end=ENTRY + 1), source(records, start=ENTRY + 13), end=NEXT
        )
        self.assertEqual(report["coverage"]["missing"], [NEXT])
        gap = report["coverage"]["days"][DAY]["restart_gaps"][0]
        self.assertEqual((gap["first_s"], gap["last_s"]), (ENTRY + 1, ENTRY + 12))
        for delay in (6, 12):
            self.assertTrue(order(report, delay)["unknown"])
            pair = report["baseline"]["results"][str(delay)]
            self.assertIsNone(pair["comparison"]["delta"])
            self.assertIsNone(pair["control"]["ending"])
        self.assertEqual(order(report, 6)["missing_s"], ENTRY + 1)
        self.assertEqual(order(report, 12)["missing_s"], ENTRY + 6)

    def test_spread_alone_can_create_an_apparent_confirmation_benefit(self):
        for d in (-1, 1):
            records = tape(d)
            liquidation = 24000 + d * 22
            entry = liquidation + d
            for s, (_, mes) in records.items():
                if s >= DECISION:
                    book(mes, min(entry, liquidation), max(entry, liquidation))
            shared = self.replay(source(records))
            # Hold the displayed entry and all future quotes fixed. Widen the
            # decision spread by one tick on the liquidation side only.
            decision = records[DECISION][1]
            book(decision, min(entry, liquidation - d), max(entry, liquidation - d))
            filtered = self.replay(source(records))
            geometry = filtered["economics"]["geometry"]["rows"][0]
            self.assertEqual(geometry["room_ticks"], 5)
            self.assertEqual(geometry["confirmation_slack_ticks"], -1)
            for delay, friction in (("6", 247), ("12", 497)):
                with self.subTest(d=d, delay=delay):
                    initial = shared["baseline"]["results"][delay]
                    case = filtered["baseline"]["results"][delay]
                    self.assertEqual(initial["comparison"]["delta"], 0)
                    for key in ("risk", "fill"):
                        self.assertEqual(
                            case["control"]["ledger"][0][key], initial["control"]["ledger"][0][key]
                        )
                    self.assertEqual(case["challenger"]["sent"], 0)
                    self.assertEqual(case["comparison"]["delta"], friction)
                    paired = filtered["economics"]["scenarios"][delay]["paired"]
                    skipped = paired["groups"]["filter_only"]
                    self.assertEqual(skipped["postfill_mid_half_ticks"], 0)
                    self.assertEqual(skipped["spread_half_ticks"], 2)
                    self.assertEqual(skipped["net_cents"], -friction)
            # Preserve the confirming liquidation side but leave two ticks to target.
            far = liquidation + 4 * d
            book(decision, min(far, liquidation), max(far, liquidation))
            blocked = self.replay(source(records))
            self.assertEqual(blocked["journal"][0]["status"], "room")
            self.assertEqual(blocked["execution"]["orders"], [])
