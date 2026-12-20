"""Offline registration, synchronization and paired replay."""

import json
import unittest
from copy import deepcopy
from datetime import datetime

from quant.m15_map import CLOCKS, freeze, replay
from tools.m15_map import example, fixture

NOW = datetime.fromisoformat("2025-02-03T14:25:00Z")
AFTER = datetime.fromisoformat("2025-02-03T16:00:00Z")


class MapTest(unittest.TestCase):
    def test_fixture_spread_latency_dormancy(self):
        f = fixture()
        self.assertTrue(f["synthetic"])
        json.dumps(f, allow_nan=False)
        normal = f["result"]["normal"]
        self.assertEqual(normal["exposure_net"], 0)
        self.assertEqual(normal["price_net"], -2.47)
        self.assertEqual(normal["delta"], 2.47)
        self.assertEqual(normal["windows"][0]["price"]["entry_s"], 55837)
        self.assertEqual(f["result"]["stress"]["price_net"], -4.97)

    def test_future_receipt_or_publication_and_changed_plan(self):
        for patch in [
            {"received": "2025-02-03T14:25:01Z"},
            {"published": "2025-02-03T14:21:00Z"},
            {"levels": [4980, 4980, 5000]},
            {"source": "fixture-price"},
        ]:
            plan, _ = example()
            plan[0]["exposure"].update(patch)
            with self.assertRaises(ValueError):
                freeze(plan, now=NOW)
        plan, tapes = example()
        with self.assertRaises(ValueError):
            freeze(plan, now=AFTER)
        receipt = freeze(plan, now=NOW)
        with self.assertRaises(ValueError):
            replay(receipt, tapes, now=NOW)
        receipt["windows"][0]["price"]["levels"][0] -= 1
        with self.assertRaises(ValueError):
            replay(receipt, tapes, now=AFTER)

    def test_bad_quote_order_stale_fill_and_roll(self):
        for patch in [{"mes_s": 55836}, {"es_received_s": 55838}, {"ask": 4980}, {"es": 4999.1}]:
            plan, tapes = example()
            tapes[0]["quotes"][37].update(patch)
            with self.assertRaises(ValueError):
                replay(freeze(plan, now=NOW), tapes, now=AFTER)
        plan, tapes = example()
        tapes[0]["mes_contract"] = "MESM2025"
        with self.assertRaises(ValueError):
            replay(freeze(plan, now=NOW), tapes, now=AFTER)
        plan[0]["mes_contract"] = "MESM2025"
        with self.assertRaises(ValueError):
            freeze(plan, now=NOW)
        plan, tapes = example()
        tapes[0]["quotes"].reverse()
        with self.assertRaises(ValueError):
            replay(freeze(plan, now=NOW), tapes, now=AFTER)

    def test_disjoint_windows_same_date_share_capital(self):
        plan, tapes = example()
        plan += deepcopy(plan)
        tapes += deepcopy(tapes)
        with self.assertRaises(ValueError):
            freeze(plan, now=NOW)
        for item in [plan[1], tapes[1]]:
            item["start_s"] += 120
            item["end_s"] += 120
        for row in tapes[1]["quotes"]:
            for key in CLOCKS:
                row[key] += 120
        receipt = freeze(plan, now=NOW)
        result = replay(receipt, tapes, now=AFTER)["normal"]
        self.assertEqual((result["n"], result["known"], result["delta"]), (1, 1, 4.94))
        self.assertEqual(result["windows"][1]["price"]["balance"], 29995.06)
        # Independently received maps may be combined without resetting capital.
        blocks = [freeze([w], now=NOW) for w in plan]
        self.assertEqual(replay(blocks, tapes, now=AFTER)["normal"], result)
        with self.assertRaises(ValueError):
            replay(blocks[::-1], tapes[::-1], now=AFTER)
        # Remove just the submission-to-fill observation. A later quote cannot repair it.
        del tapes[0]["quotes"][37]
        result = replay(receipt, tapes, now=AFTER)["normal"]
        self.assertIsNone(result["delta"])
        self.assertEqual(
            [r["price"]["status"] for r in result["windows"]], ["unresolved", "locked"]
        )

    def test_overnight_futures_session_and_closed_hour(self):
        plan, tapes = example()
        for item in [plan[0], tapes[0]]:
            item["start_s"] -= 55800
            item["end_s"] -= 55800
        for row in tapes[0]["quotes"]:
            for key in CLOCKS:
                row[key] -= 55800
        for source in ["price", "exposure"]:
            plan[0][source].update(
                published="2025-02-02T22:00:00Z", received="2025-02-02T22:01:00Z"
            )
        sunday = datetime.fromisoformat("2025-02-02T22:55:00Z")
        receipt = freeze(plan, now=sunday)
        result = replay(receipt, tapes, now=AFTER)["normal"]
        self.assertEqual(result["windows"][0]["price"]["entry_s"], 37)
        with self.assertRaises(ValueError):
            freeze(plan, now=datetime.fromisoformat("2025-02-02T23:00:00Z"))
        for start, end in [(-1, 30), (82799, 82800), (82800, 86399)]:
            plan[0].update(start_s=start, end_s=end)
            with self.assertRaises(ValueError):
                freeze(plan, now=sunday)

    def test_dropped_day_never_becomes_dormant(self):
        plan, tapes = example()
        receipt = freeze(plan, now=NOW)
        with self.assertRaises(ValueError):
            replay(receipt, [], now=AFTER)
        tapes[0]["quotes"] = []
        result = replay(receipt, tapes, now=AFTER)["normal"]
        self.assertEqual((result["n"], result["known"]), (1, 0))
        self.assertIsNone(result["delta"])
