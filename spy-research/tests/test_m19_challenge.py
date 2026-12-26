"""Adversarial synthetic scenarios spanning receipt, decision, execution and cash."""

import csv
import io
import unittest
from dataclasses import replace
from importlib.util import find_spec

from quant.m19 import Frame, study
from tools.m19_replay import fixture

HAS_RESEARCH = all(find_spec(key) for key in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    from quant.m19_stream import load

DAY = "2026-01-15"
NEXT = "2026-01-16"


def stale_short():
    """The second MES quote with the repeated wire time is too old by its boundary."""
    rows = list(csv.reader(fixture(DAY, -1, confirm=False)))
    book = [r for r in rows if r[2] == "MES"]
    # One-second and two-second delays in consecutive packets. Both are
    # valid at receipt, but at the second boundary the latter is 3s old.
    book[1476][1] = book[1477][1] = book[1475][1]
    altered = io.StringIO()
    csv.writer(altered).writerows(rows)
    altered.seek(0)
    return load(altered)


def late_recovery(d, touch):
    """Keep a real detector prefix from the invented tape, then force a late decision."""
    tape = load(fixture(DAY, d))[DAY]
    contact = 59038
    frames = tape[: contact - tape[0].s + 1]
    pivot = 24000 + d * 28
    for i in range(1, 601):
        offset = -1 - i % 2 if i < 573 else -6
        if i >= touch:
            offset = 0
        offset = {573: -8, 574: -10, 598: -113}.get(i, offset)
        price = pivot + d * offset
        # At reclaim the displayed liquidation side just confirms. Three
        # ticks of spread leave exactly three ticks of room at entry.
        bid = price if d == 1 else price - 3
        frames.append(Frame(contact + i, price, 1, bid, bid + 3, 2, 2))
    return study({DAY: frames}, synthetic=True)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class Challenge(unittest.TestCase):
    def test_stale_packet_changes_only_the_exposed_account(self):
        fresh = load(fixture(DAY, -1, confirm=False))
        stale = stale_short()
        following = load(fixture(NEXT))
        a = study(fresh | following, synthetic=True)
        b = study(stale | following, synthetic=True)
        self.assertEqual(b["coverage"][DAY]["missing_mes"], 1)
        self.assertEqual(a["events"], b["events"])
        self.assertEqual(a["results"]["12"], b["results"]["12"])
        affected = b["results"]["6"]
        self.assertEqual(a["results"]["6"]["challenger"], affected["challenger"])
        self.assertIsNone(affected["comparison"]["delta"])
        control = affected["control"]
        self.assertIsNone(control["net"])
        self.assertIsNone(control["daily"][NEXT]["balance"])
        self.assertEqual(control["ledger"][0]["fill"]["missing_s"], 59078)
        self.assertEqual(control["routing"], {"sent": 1, "overlap": 2, "locked": 1})

    def test_avoided_loss_and_restored_capacity_are_separate(self):
        # A short misses confirmation. Force a severe delayed stop on the
        # control only and append a confirmed long on the same session.
        first = load(fixture(DAY, -1, confirm=False))[DAY]
        for s in range(59078, 59085):
            i = s - first[0].s
            ask = 23984 + (s - 59078) * 40
            first[i] = replace(first[i], bid=ask - 1, ask=ask)
        second = [replace(f, s=f.s + len(first)) for f in load(fixture(DAY))[DAY]]
        result = study({DAY: first + second}, synthetic=True)["results"]["6"]
        self.assertEqual(result["control"]["routing"]["loss_budget"], 1)
        self.assertEqual(result["challenger"]["routing"]["unconfirmed"], 1)
        comparison = result["comparison"]
        # Short from 23976 to 24224, then three ticks earned by the long.
        self.assertEqual(comparison["avoided_losses"], 248 * 125 + 122)
        self.assertEqual(comparison["other_challenger_only"], 3 * 125 - 122)
        self.assertEqual(comparison["delta"], 251 * 125)

    def test_last_decision_second_interim_loss_and_time_exit_tie(self):
        for d in (-1, 1):
            for delay in (6, 12):
                for lead, reason in ((1, "target"), (0, "time")):
                    with self.subTest(side=d, delay=delay, reason=reason):
                        case = late_recovery(d, 600 - delay - lead)
                        event = case["events"][0]
                        self.assertEqual(event["signal"]["decision_s"], 59038 + 575)
                        self.assertEqual(event["context"]["mes"]["entry_room_ticks"], 3)
                        result = case["results"][str(delay)]
                        self.assertEqual(result["comparison"]["delta"], 0)
                        for arm in ("control", "challenger"):
                            trade = result[arm]["ledger"][0]["fill"]
                            self.assertEqual(trade["exit_s"], 59038 + 600 - lead)
                            self.assertEqual(trade["trigger_reason"], "target")
                            self.assertEqual(trade["reason"], reason)
                            self.assertGreater(trade["mae_cents"], 12000)
                            # At +587s the stressed order arrives. A target hit
                            # on that same tick puts its entry beyond the pivot.
                            arrival_hit = delay == 12 and lead == 1
                            self.assertEqual(trade["trigger_s"] == trade["entry_s"], arrival_hit)
                            net = -747 if arrival_hit else 3 if delay == 12 else 253
                            self.assertEqual(trade["net"], net)
