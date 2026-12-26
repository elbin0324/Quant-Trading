"""Synthetic prefixes, order of ES prints and provenance of the frozen level."""

import io
import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from importlib.util import find_spec

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    from quant.m19 import Frame, study
    from quant.m20 import Packet
    from quant.m20_calendar import load
    from quant.m20_journal import journal
    from tools.m19_replay import fixture

DAY = "2026-01-15"
CONTACT, ADVERSE, DECISION = 59038, 59056, 59071


def _capture(streams):
    sessions, packets, coverage = load(streams, DAY, DAY)
    return sessions[DAY], packets[DAY], coverage["days"][DAY]["segments"]


def _audit(frames, packets, segments=None):
    report = study({DAY: frames}, synthetic=True)
    return journal(DAY, frames, packets, report["events"], segments=segments)


def _prefix(frames, packets, s):
    return frames[: s - frames[0].s + 1], [p for p in packets if p.s <= s]


def _index(packets, s, symbol):
    return next(i for i, p in enumerate(packets) if p.s == s and p.symbol == symbol)


def _blank(frames, packets, s, symbol, stale=False):
    i = s - frames[0].s
    if symbol == "ES":
        frames[i] = replace(frames[i], es=None, volume=0)
    else:
        frames[i] = replace(frames[i], bid=None, bid_size=0, ask=None, ask_size=0)
    j = _index(packets, s, symbol)
    if stale:
        # Hold the wire clock fixed across these two packets.
        k = _index(packets, s - 1, symbol)
        packets[k] = replace(packets[k], age=2)
        packets[j] = replace(packets[j], age=3)
    else:
        packets.pop(j)


def _shifted_capture(seconds):
    src = fixture()
    out = io.StringIO()
    out.write(next(src))
    for line in src:
        recv, wire, rest = line.split(",", 2)
        r, t = [datetime.fromisoformat(u) + timedelta(seconds=seconds) for u in (recv, wire)]
        out.write(f"{r:%Y-%m-%dT%H:%M:%S.%fZ},{t:%Y-%m-%dT%H:%M:%SZ},{rest}")
    out.seek(0)
    return out


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class JournalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames, cls.packets, _ = _capture([fixture()])

    def test_reflected_formation_and_prior_self_count(self):
        for d in (1, -1):
            frames, packets, segments = _capture([fixture(direction=d)])
            a, b = _audit(frames, packets, segments)
            self.assertEqual(json.loads(json.dumps(a, allow_nan=False)), a)
            self.assertEqual((a["s"], a["d"], a["pivot"]), (CONTACT, d, 24000 + d * 28))
            self.assertTrue(a["reserved"])
            self.assertFalse(b["reserved"])
            self.assertEqual((b["owner_s"], b["owner_d"]), (CONTACT, d))
            self.assertEqual(b["reserved_until_s"], CONTACT + 600)
            self.assertEqual((b["status"], b["terminal_s"]), ("expired", b["s"] + 575))
            formation = a["formation"]
            self.assertEqual(
                [formation[k] for k in ("origin_s", "pivot_s", "confirm_s", "turn_s")],
                [58801, 58941, 58977, 58990],
            )
            self.assertEqual((formation["band_ticks"], formation["height_ticks"]), (2, 16))
            self.assertEqual(formation["missing_since_pivot"], 0)
            prev = a["availability"]["previous"]
            self.assertTrue(prev["same_radius"] and prev["last_includes_pivot"])
            self.assertEqual(
                (prev["completed"], prev["overlaps_formation"], prev["after_confirmation"]),
                (1, 1, 0),
            )
            self.assertEqual(
                (a["adverse_s"], a["decision_s"], a["terminal_s"]), (ADVERSE, DECISION, DECISION)
            )
            path = a["packet_path"]
            self.assertEqual(path["decision_skew_us"], 0)
            self.assertFalse(path["first_touch"]["vanished"])
            self.assertFalse(path["first_recovery"]["vanished"])
            self.assertEqual(path["extra_adverse_ticks"], 0)
            self.assertEqual(packets[path["decision_es"]["index"]].s, DECISION)

    def test_prefix_invariance_and_capture_end(self):
        done = _audit(self.frames, self.packets)[0]
        for s in (CONTACT, ADVERSE - 1, ADVERSE, DECISION - 1, DECISION, DECISION + 1):
            item = _audit(*_prefix(self.frames, self.packets, s))[0]
            if s >= DECISION:
                self.assertEqual(done, item)
            else:
                self.assertEqual(item["formation"], done["formation"])
                self.assertEqual(item["status"], "missing")
                self.assertEqual(item["first_missing_s"], s + 1)
                self.assertEqual(item["missing_cause"], "capture_end")
                self.assertIsNone(item["terminal_s"])
                self.assertEqual(item["availability"]["reference"], "contact")
                self.assertIsNone(item["packet_path"]["first_recovery"])
                self.assertEqual(item["adverse_s"], ADVERSE if s >= ADVERSE else None)

    def test_gap_before_contact_breaks_context_without_loosening_detector(self):
        frames, packets = _prefix(self.frames, self.packets, DECISION)
        _blank(frames, packets, CONTACT - 20, "ES")
        a = _audit(frames, packets)[0]
        self.assertEqual(a["status"], "ready")
        self.assertEqual(a["formation"]["missing_since_confirm"], 1)
        context = a["availability"]
        self.assertFalse(context["previous"]["pivot_in_lookback"])
        self.assertEqual(context["previous"]["observed_seconds"], 19)
        self.assertFalse(context["short_bar"] or context["sma_5m"] or context["volume_ratio"])

    def test_floor_width_prior_episode_can_be_only_a_near_miss(self):
        # The second approach reaches 18, two ticks below the peak.
        # It misses the actual one-tick band. First true contact is 19.
        prices = [i % 2 for i in range(1300)] + [20, 8, 18, 12, 19]
        frames = [Frame(57601 + i, 24000 + x, 1) for i, x in enumerate(prices)]
        packets = [Packet(f.s, 1, 1, "ES", f.es, 1) for f in frames]
        (a,) = _audit(frames, packets)
        self.assertEqual((a["s"], a["b"], a["formation"]["band_ticks"]), (58905, 6, 1))
        prior = a["availability"]["previous"]
        self.assertEqual(
            (prior["completed"], prior["overlaps_formation"], prior["after_confirmation"]),
            (2, 1, 1),
        )
        self.assertTrue(prior["includes_pivot"])
        self.assertFalse(prior["same_radius"] or prior["last_includes_pivot"])

    def test_tied_raw_reversal_does_not_change_the_recovery_clock(self):
        frames, packets = _prefix(self.frames, self.packets, DECISION)
        s = CONTACT + 1
        k = _index(packets, s, "ES")
        packets.insert(k, Packet(s, 125000, 1, "ES", 24020, 1))
        j = s - frames[0].s
        frames[j] = replace(frames[j], volume=frames[j].volume + 1)
        path = _audit(frames, packets)[0]["packet_path"]
        self.assertTrue(
            path["raw_reversal"]["same_second"] and path["raw_reversal"]["tied_receipt"]
        )
        self.assertEqual((path["raw_reversal"]["s"], path["first_recovery"]["s"]), (s, DECISION))

    def test_earliest_required_missing_symbol_and_age(self):
        for side, s in (("ES", CONTACT + 1), ("ES", ADVERSE + 1), ("MES", DECISION)):
            for stale in (True, False):
                frames, packets = _prefix(self.frames, self.packets, DECISION + 1)
                _blank(frames, packets, s, side, stale)
                a = _audit(frames, packets)[0]
                self.assertEqual(a["status"], "missing")
                self.assertEqual(
                    (a["terminal_s"], a["first_missing_s"], a["missing_side"]), (s, s, side)
                )
                self.assertEqual(a["missing_cause"], "stale_only" if stale else "absent_unverified")
                self.assertEqual(a["decision_s"], DECISION if side == "MES" else None)
                self.assertIsNone(a["packet_path"]["decision_skew_us"])
        frames, packets = _prefix(self.frames, self.packets, DECISION + 1)
        _blank(frames, packets, ADVERSE, "MES")
        a = _audit(frames, packets)[0]
        self.assertIsNone(a["missing_cause"])
        self.assertEqual(a["status"], "ready")
        self.assertFalse(a["availability"]["depth_change"])

    def test_intra_second_opposite_boundary_reclaim_and_extreme(self):
        for d in (1, -1):
            frames, packets, segments = _capture([fixture(direction=d)])
            original = _audit(frames, packets, segments)[0]
            for s, move in (
                (CONTACT, 20),
                (CONTACT + 1, 36),
                (CONTACT + 2, 20),
                (ADVERSE + 1, 22),
                (ADVERSE + 2, 14),
            ):
                # An earlier print with a tied receipt must not replace the last.
                k = _index(packets, s, "ES")
                packets.insert(k, Packet(s, 125000, 1, "ES", 24000 + d * move, 1))
                j = s - frames[0].s
                frames[j] = replace(frames[j], volume=frames[j].volume + 1)
            a = _audit(frames, packets, segments)[0]
            path = a["packet_path"]
            self.assertEqual(path["contact_touch"]["side"], "adverse")
            self.assertEqual(path["first_touch"]["side"], "favorable")
            self.assertTrue(path["first_touch"]["vanished"])
            self.assertEqual(set(path["hidden_boundaries"]), {"favorable", "adverse"})
            self.assertEqual(path["boundary"], "adverse")
            self.assertEqual(path["first_recovery"]["s"], ADVERSE + 1)
            self.assertTrue(path["first_recovery"]["vanished"])
            self.assertEqual(path["extra_adverse_ticks"], 3)
            for k in ("status", "adverse_s", "decision_s", "reserved", "terminal_s"):
                self.assertEqual(a[k], original[k])

    def test_favorable_close_and_stale_first_packet(self):
        frames, packets = _prefix(self.frames, self.packets, DECISION)
        s = CONTACT + 1
        k = _index(packets, s, "ES")
        j = s - frames[0].s
        frames[j] = replace(frames[j], es=24036)
        packets[k] = replace(packets[k], price=24036)
        prev = _index(packets, s - 1, "ES")
        packets[prev] = replace(packets[prev], age=2)
        packets.insert(k, Packet(s, 120000, 3, "ES", 24020, 1))
        a = _audit(frames, packets)[0]
        self.assertEqual((a["status"], a["terminal_s"]), ("favorable", s))
        self.assertEqual(a["packet_path"]["first_touch"]["side"], "favorable")
        self.assertEqual(a["packet_path"]["stale_es_packets"], 1)
        self.assertIsNone(a["packet_path"]["worst_close"])

    def test_decision_skew_in_receipt_order(self):
        frames, packets = _prefix(self.frames, self.packets, DECISION)
        k = _index(packets, DECISION, "ES")
        packets[k : k + 2] = [
            replace(packets[k + 1], us=10000, age=2),
            replace(packets[k], us=990000, age=0),
        ]
        path = _audit(frames, packets)[0]["packet_path"]
        self.assertEqual(path["decision_skew_us"], -980000)
        self.assertEqual(path["decision_slack_us"], 10000)
        self.assertEqual((path["decision_es"]["age"], path["decision_mes"]["age"]), (0, 2))

    def test_restart_preserves_both_segments_and_reservations(self):
        # A final receipt closes ADVERSE exactly, leaving the ES search censored.
        data = fixture().readlines()
        prefix = "".join(data[: 2 + 2 * (ADVERSE - 57600)])
        a = _audit(*_capture([io.StringIO(prefix)]))[0]
        rows = _audit(*_capture([io.StringIO(prefix), _shifted_capture(1800)]))
        self.assertEqual(a, rows[0])
        self.assertEqual(a["missing_cause"], "capture_end")
        self.assertEqual(a["adverse_s"], ADVERSE)
        second = rows[1]
        self.assertTrue(second["reserved"])
        self.assertEqual((second["s"], second["decision_s"]), (CONTACT + 1800, DECISION + 1800))
        short = _shifted_capture(1800).readlines()[: 2 + 2 * (DECISION - 57600)]
        earlier = _audit(*_capture([io.StringIO(prefix), io.StringIO("".join(short))]))
        self.assertEqual(earlier, rows[:2])

    def test_reject_changed_watches_context_or_packet(self):
        self.assertEqual(journal(DAY, [], [], []), [])
        frames, packets = _prefix(self.frames, self.packets, DECISION)
        events = study({DAY: frames}, synthetic=True)["events"]
        with self.assertRaisesRegex(ValueError, "watches"):
            journal(DAY, frames, packets, [])
        with self.assertRaisesRegex(ValueError, "segment"):
            journal(DAY, frames, packets, events, segments=[])
        with self.assertRaisesRegex(ValueError, "Packet"):
            journal(DAY, frames, packets[:-1], events)
        events[0]["context"]["asof_s"] += 1
        with self.assertRaisesRegex(ValueError, "context"):
            journal(DAY, frames, packets, events)


if __name__ == "__main__":
    unittest.main()
