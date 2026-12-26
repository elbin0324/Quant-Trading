"""Artificial quotes only. Exercise attribution separately from contact discovery."""

import json
import unittest
from dataclasses import asdict

from quant.m19 import Frame, Watch, _compare
from quant.m19_account import replay
from quant.m19_signal import decide
from quant.m20_economics import analyze

DAY, NEXT, P = "2026-01-15", "2026-01-16", 24000


def case(*paths, side=1, idle=False, overlap=False):
    """Synthetic first contacts with independent widths, triggers and adverse excursions."""
    frames, watches = [], []
    for path in paths:
        s = len(frames) + 1
        b, width = path.get("b", 8), path.get("width", 1)
        w = Watch(DAY, s, side, P, b)
        watches.append(w)
        for offset in range(600):
            move = {0: -1, 1: -b - path.get("deep", 0), 2: -b + (b + 3) // 4}.get(offset, -5)
            bid, ask = -5, -4
            if offset == 2:
                bid = move - int(path.get("skip", False))
                ask = bid + width
            elif offset >= 20 and path.get("exit", 0) is not None:
                bid = path.get("exit", 0)
                ask = bid + path.get("exit_width", 1)
            if side == -1:
                bid, ask = -ask, -bid
            if offset == path.get("hole"):
                frames.append(Frame(s + offset, P + side * move))
            else:
                frames.append(Frame(s + offset, P + side * move, 1, P + bid, P + ask, 1, 2))
    if overlap:
        watches.insert(1, Watch(DAY, 5, side, P, 8))
    frames.append(Frame(len(frames) + 1, P - 5, 1, P - 5, P - 4, 1, 2))
    sessions = {DAY: frames}
    if idle:
        sessions[NEXT] = []
    events = [(w, decide(w, frames)) for w in watches]
    report = {"events": [dict(watch=asdict(w), signal=asdict(q)) for w, q in events], "results": {}}
    for delay in (6, 12):
        control, challenger = [
            replay(sessions, events, confirmed=x, delay=delay) for x in (False, True)
        ]
        report["results"][str(delay)] = dict(
            control=control, challenger=challenger, comparison=_compare(control, challenger)
        )
    return report, sessions


class Economics(unittest.TestCase):
    def test_mirrored_widths_and_stress(self):
        for side in (-1, 1):
            report, sessions = case({"exit_width": 2}, side=side)
            before = json.dumps(report)
            audit = analyze(report, sessions)
            self.assertEqual(json.dumps(report), before)
            json.dumps(audit, allow_nan=False)
            for delay, net, stress in [("6", 378, 0), ("12", 128, 2)]:
                s = audit["scenarios"][delay]
                (t,) = s["settlements"]
                self.assertEqual(t["prefill_mid_half_ticks"], 2)
                self.assertEqual(t["postfill_mid_half_ticks"], 11)
                self.assertEqual(t["spread_half_ticks"], 3)
                self.assertEqual(t["stress_ticks"], stress)
                self.assertEqual(t["fees_cents"], 122)
                self.assertEqual(t["net_cents"], net)
                self.assertEqual(s["paired"]["groups"]["shared"]["n"], 1)
                self.assertFalse(s["paired"]["filter_only_observed"])

    def test_positive_difference_can_be_avoided_friction_alone(self):
        audit = analyze(*case({"skip": True, "exit": None}))
        for delay, net in (("6", 247), ("12", 497)):
            s = audit["scenarios"][delay]
            diff = s["paired"]["challenger_minus_control"]
            self.assertEqual(diff["postfill_mid_half_ticks"], 0)
            self.assertEqual(diff["net_cents"], net)
            self.assertEqual(s["challenger"]["settled_subtotal"]["net_cents"], 0)
            self.assertTrue(s["paired"]["filter_only_observed"])

    def test_fixed_geometry_and_minimum_reserve(self):
        audit = analyze(*case({}, {"skip": True}, {"b": 6, "width": 2}, {"deep": 100}))
        a, b, c, d = audit["geometry"]["rows"]
        self.assertEqual((a["room_ticks"], b["room_ticks"]), (5, 6))
        self.assertEqual((a["confirmation_slack_ticks"], b["confirmation_slack_ticks"]), (0, -1))
        self.assertEqual((a["es_recovery_excess_ticks"], b["es_recovery_excess_ticks"]), (0, 0))
        self.assertEqual((a["es_to_liquidation_ticks"], b["es_to_liquidation_ticks"]), (0, 1))
        self.assertEqual(a["minimum_confirmed_reserve_cents"], 872)
        self.assertEqual(a["minimum_confirmed_reserve_cents"], b["minimum_confirmed_reserve_cents"])
        self.assertEqual(c["status"], "room")
        self.assertEqual(c["max_confirmed_room_ticks"], 2)
        self.assertIsNone(c["minimum_confirmed_reserve_cents"])
        self.assertGreater(d["minimum_confirmed_reserve_cents"], 12000)
        self.assertEqual(audit["geometry"]["infeasible_at_observed_width"], 1)
        self.assertEqual(audit["activity_bounds"]["control"]["order_ceiling"], 3)
        self.assertEqual(audit["scenarios"]["6"]["control"]["settled_subtotal"]["n"], 2)

    def test_displaced_joint_and_restored_are_separate(self):
        for skip, group in [(True, "joint_control_only"), (False, "other_control_only")]:
            result = analyze(*case({"skip": True, "exit": 100}, {"exit": -250}, {"skip": skip}))
            paired = result["scenarios"]["6"]["paired"]
            self.assertEqual(paired["groups"][group]["n"], 1)
            self.assertEqual(paired["groups"]["filter_only"]["n"], 1)
        restored = analyze(*case({"skip": True, "exit": -250}, {}))
        groups = restored["scenarios"]["6"]["paired"]["groups"]
        self.assertEqual(groups["other_challenger_only"]["n"], 1)

    def test_partial_calendar_and_unknown_order(self):
        report, sessions = case({}, {"hole": 10}, {}, idle=True, overlap=True)
        result = analyze(report, sessions)
        bounds = result["activity_bounds"]
        self.assertEqual(bounds["dates_without_frames"], 1)
        self.assertEqual(bounds["dates_with_82799_paired_seconds"], 0)
        self.assertEqual(bounds["reserved"], 3)
        self.assertEqual(bounds["control"]["active_date_ceiling"], 1)
        self.assertIsNone(bounds["period_cadence"])
        self.assertIsNone(result["period_net_cents"])
        table = result["scenarios"]
        self.assertIsNone(table["6"]["paired"])
        self.assertEqual(table["6"]["control"]["unknown_event"], 2)
        self.assertEqual(table["6"]["control"]["settled_subtotal"]["n"], 1)
        self.assertIsNotNone(table["12"]["paired"])
        original = report["results"]["6"]["control"]["ledger"][2]["fill"]
        original["gross_cents"] = 0
        with self.assertRaisesRegex(ArithmeticError, "Unpriced exposure"):
            analyze(report, sessions)
        original["gross_cents"] = None
        report["results"]["6"]["control"]["daily"][NEXT]["net"] = 0
        with self.assertRaisesRegex(ArithmeticError, "Daily cash"):
            analyze(report, sessions)

    def test_reconciliation_rejects_mutations(self):
        for key in ["entry", "exit", "fee_cents", "net"]:
            report, sessions = case({})
            report["results"]["6"]["control"]["ledger"][0]["fill"][key] += 1
            with self.assertRaisesRegex(ArithmeticError, "reconcile"):
                analyze(report, sessions)
        report, sessions = case({})
        sessions[DAY][14] = Frame(15, P)
        with self.assertRaisesRegex(ValueError, "quoted sides"):
            analyze(report, sessions)
        report, sessions = case({"skip": True})
        report["results"]["6"]["comparison"]["missed_gains"] += 1
        with self.assertRaisesRegex(ArithmeticError, "attribution"):
            analyze(report, sessions)
        report, sessions = case({})
        report["results"]["6"]["control"]["daily"][DAY]["peak_deficit"] += 1
        with self.assertRaisesRegex(ArithmeticError, "Daily cash"):
            analyze(report, sessions)


if __name__ == "__main__":
    unittest.main()
