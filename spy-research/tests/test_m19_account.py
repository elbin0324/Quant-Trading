"""Cash and lifecycle cases on wholly synthetic quotes. Never connect to a broker."""

import json
import unittest
from dataclasses import replace

from quant.m19 import Frame, Signal, Watch, _compare
from quant.m19_account import START, replay
from quant.m19_signal import decide

DAY = "2026-01-05"
NEXT = "2026-01-06"


def tape(start=100, end=2500):
    return [Frame(t, 998, 1, 991, 992, 2, 3) for t in range(start, end + 1)]


def quote(frames, t, bid, es=None):
    frames[t - frames[0].s] = Frame(t, bid if es is None else es, 1, bid, bid + 1, 2, 3)


def recovered(frames, t=100, day=DAY, *, confirmed=True, pivot=1000, terminal=None):
    w = Watch(day, t, 1, pivot, 12)
    quote(frames, t, pivot - 2)
    quote(frames, t + 1, pivot - 12)
    bid = pivot - 9 if confirmed else pivot - 10
    for i in range(2, 15):
        quote(frames, t + i, bid, es=pivot - 9)
    for i in range(15, 28):
        quote(frames, t + i, pivot if terminal is None else terminal)
    return w, decide(w, frames)


class Replay(unittest.TestCase):
    def test_side_and_paid_costs_in_cents(self):
        frames = tape()
        event = recovered(frames)
        for delay, net in ((6, 878), (12, 628)):
            result = replay({DAY: frames}, [event], confirmed=True, delay=delay)
            self.assertTrue(result["complete"])
            self.assertEqual(result["ledger"][0]["risk"], 997)
            self.assertEqual(result["ledger"][0]["fill"]["reason"], "target")
            self.assertEqual(result["net"], net)
            self.assertEqual(result["ending"], START + net)
            self.assertEqual(result["n"], 1)
            json.dumps(result, allow_nan=False)

    def test_same_reservations_both_policies_and_boundary(self):
        frames = tape()
        events = [
            recovered(frames, 100, confirmed=False),
            recovered(frames, 300),
            recovered(frames, 700),
        ]
        base = replay({DAY: frames}, events, confirmed=False, delay=6)
        strict = replay({DAY: frames}, events, confirmed=True, delay=6)
        for result in (base, strict):
            self.assertEqual(result["reserved"], 2)
            self.assertEqual(result["ready"], 2)
            self.assertEqual(result["ledger"][1]["status"], "overlap")
            self.assertIsNone(result["ledger"][1]["balance"])
            self.assertEqual(result["ledger"][2]["status"], "sent")
        self.assertEqual(base["n"], 2)
        self.assertEqual(strict["n"], 1)
        self.assertEqual(strict["ledger"][0]["status"], "unconfirmed")
        self.assertEqual(strict["ledger"][0]["funding_status"], "allowed")
        self.assertEqual(strict["ledger"][0]["risk"], base["ledger"][0]["risk"])
        self.assertIsNone(strict["ledger"][1]["funding_status"])
        self.assertEqual(_compare(base, strict)["missed_gains"], base["ledger"][0]["fill"]["net"])

    def test_confirmation_cannot_claim_a_trade_already_blocked_by_cash(self):
        # The control alone books +$28.78, both then lose $302.47. Only
        # the control can finance the final trade, regardless of the bid.
        for last_net in (-2122, 2878):
            with self.subTest(last_net=last_net):
                frames = tape()
                events = [
                    recovered(frames, 100, confirmed=False),
                    recovered(frames, 700),
                    recovered(frames, 1300, confirmed=False),
                ]
                quote(frames, 121, 1015)
                quote(frames, 721, 751)
                quote(frames, 1321, 991 + (last_net + 122) // 125)
                for confirm in (False, True):
                    # Vary only the final decision bid, holding the ask and risk fixed.
                    k = 1302 - frames[0].s
                    frames[k] = replace(frames[k], bid=990 + int(confirm), ask=992)
                    w, _ = events[-1]
                    events[-1] = w, decide(w, frames)
                    base, strict = (
                        replay({DAY: frames}, events, confirmed=b, delay=6) for b in (False, True)
                    )
                    row = strict["ledger"][-1]
                    self.assertEqual(row["funding_status"], "loss_budget")
                    self.assertEqual(row["status"], "loss_budget" if confirm else "unconfirmed")
                    self.assertEqual(row["risk"], base["ledger"][-1]["risk"])
                    self.assertEqual(strict["net"], -30247)
                    self.assertEqual(base["net"], 2878 - 30247 + last_net)
                    comp = _compare(base, strict)
                    self.assertEqual(comp["delta"], -2878 - last_net)
                    self.assertEqual(comp["avoided_losses"], 0)
                    self.assertEqual(comp["missed_gains"], 2878)
                    self.assertEqual(comp["joint_control_only"], 0 if confirm else last_net)
                    self.assertEqual(comp["other_control_only"], last_net if confirm else 0)

    def test_pass_still_reserves_first_watch(self):
        frames = tape()
        events = [(Watch(DAY, 100, -1, 990, 12), Signal("missing")), recovered(frames, 100)]
        out = replay({DAY: frames}, events, confirmed=False, delay=6)
        self.assertEqual(out["routing"], {"pass": 1, "overlap": 1})
        self.assertEqual(out["ending"], START)
        self.assertEqual(out["approvals"], 0)

    def test_loss_beyond_reserve_blocks_reentry_until_new_date(self):
        a, b = tape(), tape()
        events = [recovered(a, terminal=750), recovered(a, 700), recovered(b, day=NEXT)]
        out = replay({DAY: a, NEXT: b}, events, confirmed=True, delay=6)
        self.assertEqual(out["beyond_reserve"], 1)
        self.assertEqual(out["daily"][DAY]["net"], -30372)
        self.assertEqual([r["status"] for r in out["ledger"]], ["sent", "loss_budget", "sent"])
        self.assertEqual(out["net"], -30372 + 878)

    def test_severe_slippage_can_pass_the_floor(self):
        a, b = tape(), tape()
        events = [recovered(a, pivot=15000, terminal=3000), recovered(b, day=NEXT)]
        out = replay({DAY: a, NEXT: b}, events, confirmed=True, delay=6)
        self.assertLess(out["ending"], 2_000_000)
        self.assertEqual(out["ledger"][1]["status"], "floor")
        self.assertEqual(out["ledger"][1]["funding_status"], "floor")
        self.assertEqual(out["n"], 1)
        self.assertEqual(out["sessions_below_floor"], 2)

    def test_profitable_exit_can_hide_a_budget_breach(self):
        for trough, deficit, breaches in ((746, 29994, 0), (745, 30119, 1)):
            with self.subTest(trough=trough):
                frames = tape()
                events = [recovered(frames), recovered(frames, 700), recovered(frames, 1300)]
                # Price collapses during the exit delay and immediately recovers.
                quote(frames, 719, trough)
                out = replay({DAY: frames}, events, confirmed=True, delay=6)
                self.assertEqual(out["net"], 3 * 878)
                self.assertEqual(out["beyond_reserve"], 0)
                self.assertEqual(out["interim_beyond_reserve"], 1)
                self.assertEqual(out["over_order_risk"], 1)
                self.assertEqual(out["daily"][DAY]["peak_deficit"], deficit)
                self.assertEqual(out["sessions_beyond_budget"], breaches)
                self.assertEqual(out["sessions_below_floor"], 0)

    def test_stress_interim_floor_breach_affects_only_diagnostics(self):
        frames = tape()
        events = [recovered(frames, pivot=15000), recovered(frames, 700)]
        quote(frames, 119, 3000)
        out = replay({DAY: frames}, events, confirmed=True, delay=12)
        self.assertEqual(out["net"], 2 * 628)
        self.assertEqual(out["sessions_below_floor"], 1)
        self.assertEqual(out["daily"][DAY]["peak_deficit"], (14993 - 3000 + 1) * 125 + 122)

    def test_excessive_risk_skips_without_inspecting_future(self):
        frames = tape(100, 102)
        quote(frames, 102, 991)
        w = Watch(DAY, 100, 1, 1000, 12)
        q = Signal("ready", 101, 102, 800, True)
        out = replay({DAY: frames}, [(w, q)], confirmed=True, delay=6)
        self.assertEqual(out["routing"], {"loss_budget": 1})
        self.assertEqual(out["known_net"], 0)
        self.assertTrue(out["complete"])

    def test_gap_locks_future_cash_while_overlap_remains_overlap(self):
        a, b = tape(), tape()
        events = [
            recovered(a),
            (Watch(DAY, 109, 1, 1000, 12), Signal("expired")),
            recovered(a, 700),
            recovered(b, day=NEXT),
        ]
        intact = replay({DAY: a, NEXT: b}, events, confirmed=True, delay=6)
        a[117 - a[0].s] = Frame(117, 1000)
        out = replay({DAY: a, NEXT: b}, events, confirmed=True, delay=6)
        self.assertEqual(intact["ledger"][1], out["ledger"][1])
        self.assertEqual(out["routing"], {"sent": 1, "overlap": 1, "locked": 2})
        self.assertEqual(out["ledger"][0]["fill"]["missing_s"], 117)
        self.assertEqual(out["unknown"], 1)
        self.assertEqual(out["ledger"][-1]["funding_status"], "locked")
        self.assertIsNone(out["net"])
        self.assertIsNone(out["ending"])
        self.assertIsNone(out["activity"]["pass"])
        self.assertIsNone(out["daily"][NEXT]["balance"])
        self.assertIsNone(out["daily"][DAY]["peak_deficit"])
        self.assertIsNone(out["daily"][NEXT]["below_floor"])
        self.assertIsNone(out["sessions_beyond_budget"])
        self.assertIsNone(out["sessions_below_floor"])
        self.assertFalse(out["complete"])

    def test_idle_dates_no_trade_cap(self):
        frames = tape()
        events = [recovered(frames, t) for t in range(100, 2500, 600)]
        out = replay({NEXT: [], DAY: frames}, events, confirmed=True, delay=6)
        self.assertEqual(out["n"], 4)
        self.assertEqual(out["days"], [DAY, NEXT])
        self.assertEqual(out["activity"]["hist"], [1, 0, 0, 0, 1])
        self.assertFalse(out["activity"]["pass"])
        self.assertEqual(out["daily"][NEXT]["net"], 0)

    def test_half_of_dates_in_band_is_not_a_majority(self):
        frames = tape()
        events = [recovered(frames, t) for t in (100, 700)]
        out = replay({DAY: frames, NEXT: []}, events, confirmed=True, delay=6)
        self.assertEqual(out["activity"]["mean"], 1)
        self.assertFalse(out["activity"]["pass"])
        self.assertIsNone(replay({}, [], confirmed=False, delay=6)["activity"]["pass"])

    def test_input_order_and_explicit_gaps(self):
        a = tape()
        x, y = recovered(a), recovered(a, 700)
        for cases in ([y, x], [x, x]):
            with self.assertRaisesRegex(ValueError, "distinct contacts"):
                replay({DAY: a}, cases, confirmed=True, delay=6)
        with self.assertRaisesRegex(ValueError, "consecutive"):
            replay({DAY: a[:50] + a[51:]}, [], confirmed=True, delay=6)
        with self.assertRaisesRegex(ValueError, "delay"):
            replay({DAY: a}, [], confirmed=True, delay=8)


if __name__ == "__main__":
    unittest.main()
