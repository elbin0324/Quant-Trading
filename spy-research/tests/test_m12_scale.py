"""Three-MES comparison on a controlled decision stream."""

import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

RESEARCH = find_spec("pandas") is not None
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant.m12_execution import paths
    from tools.m12_scale import _Book, _replay, study

DAY = "2024-02-07"
DAYS = [DAY, "2024-02-08"]
S = 55800


def panel(data, q, proposed):
    t = S + np.arange(len(q)) * 3
    raw = np.column_stack((t, 5000 + np.array(q), t * 0 + 17000, t * 0 + 2000, t * 0 + 15))
    np.save(data / f"{DAY}.npy", raw)
    orders = pd.DataFrame(
        [
            dict(
                date=DAY,
                s=S + parent,
                trigger=S + trigger,
                stage=int(trigger != parent),
                d=side,
                mark=raw[trigger // 3, 1],
                atr=width / 2,
                v12_side=side,
            )
            for parent, trigger, side, width in proposed
        ]
    )
    return pd.concat([orders, paths(DAY, raw, orders)], axis=1)


@unittest.skipUnless(RESEARCH, "research extra")
class Scale(unittest.TestCase):
    def test_original_entries_versus_earlier_release(self):
        # The ratchet can reenter at second 15. The other routes are busy.
        q = [0, 0, 0, 2, 0.75, 0.25, 0, 0, 0, 0, -3, -4, 0]
        with TemporaryDirectory() as root:
            data = Path(root)
            rows = panel(data, q, [(15, 15, 1, 3), (0, 0, 1, 3)])
            result = study(rows, DAYS, data=data)
        json.dumps(result, allow_nan=False)
        r = result["normal"]
        self.assertEqual(r["base"]["account"]["net"], -71.16)
        self.assertEqual(r["ladder"]["account"]["net"], -47.41)
        self.assertEqual(r["ratchet"]["fixed"]["net"], -4.91)
        self.assertEqual(r["ratchet"]["account"]["net"], -76.07)
        self.assertEqual(r["ratchet"]["fixed_change"]["change"], 66.25)
        self.assertEqual(r["ratchet"]["availability_change"], -71.16)
        self.assertEqual(r["ratchet"]["routed_change"]["change"], -4.91)
        self.assertEqual(r["ratchet"]["account"]["n"], 2)
        self.assertEqual(r["ratchet"]["fixed"]["earlier_stops"], 2)
        self.assertEqual(r["ratchet"]["fixed"]["marked_drawdown"], 23.75)
        self.assertEqual(r["ratchet"]["shared_fills"], 1)
        self.assertEqual(result["both"]["base"]["account"]["net"], -29.91)

    def test_budget_rounding_session_lock_and_floor(self):
        r = SimpleNamespace(date=DAY, trigger=S, pts=15.25)
        book = _Book()
        self.assertTrue(book.accepts(r, 372))
        self.assertFalse(book.accepts(r, 622))
        book.record(dict(reason="stop", exit_s=S + 15, net=-60.10))
        r.trigger += 15
        self.assertFalse(book.accepts(r, 372))
        r.pts = 15
        self.assertTrue(book.accepts(r, 372))
        book.record(dict(reason="gap", exit_s=S + 30, net=50))
        r.trigger += 60
        self.assertFalse(book.accepts(r, 372))
        r.date = DAYS[1]
        self.assertTrue(book.accepts(r, 372))
        self.assertEqual(book.cash, 2_998_990)
        self.assertFalse(_Book(cash=2_023_615).accepts(r, 372))
        self.assertTrue(_Book(cash=2_023_616).accepts(r, 372))

    def test_actual_trigger_priority_and_no_fill_lookup_before_dispatch(self):
        q = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -3, -4, 0]
        with TemporaryDirectory() as root:
            data = Path(root)
            rows = panel(data, q, [(0, 24, 1, 3), (6, 6, 1, 3)])
            # A busy account cannot dispatch the earlier parent's later offer.
            rows.loc[0, "n_long_reason"] = "unseen"
            routed, _ = _replay(rows, DAYS, data)
            self.assertEqual(list(routed["normal"]["base"].trigger), [S + 6])
            rows.loc[1, "n_long_reason"] = "corrupt"
            with self.assertRaises(ValueError):
                _replay(rows, DAYS, data)

    def test_secondary_streams_use_their_own_stage_and_side(self):
        with TemporaryDirectory() as root:
            data = Path(root)
            rows = panel(data, [0] * 20, [(0, 0, 1, 3), (0, 24, 1, 3)])
            rows["v12_side"] = 0
            rows["best_side"] = 1
            rows["research_side"] = [0, -1]
            for policy, expected in (("v12", []), ("always", [(0, 1)]), ("research", [(1, -1)])):
                routed, _ = _replay(rows, DAYS, data, policy)
                selected = routed["normal"]["base"]
                self.assertEqual(list(zip(selected.stage, selected.side)), expected)
            with self.assertRaises(ValueError):
                _replay(rows, DAYS, data, "unknown")

    def test_cancel_unresolved_and_empty_selection(self):
        with TemporaryDirectory() as root:
            data = Path(root)
            rows = panel(data, [0, 0, 0], [(0, 0, 1, 3)])
            result = study(rows, DAYS, data=data)
            self.assertEqual(result["normal"]["base"]["account"]["unresolved"], 1)
            self.assertIsNone(result["normal"]["ladder"]["fixed_change"]["change"])
            self.assertEqual(result["both"]["base"]["account"]["canceled"], 1)
            rows["v12_side"] = 0
            result = study(rows, DAYS, data=data)
            self.assertEqual(result["normal"]["base"]["account"]["n"], 0)
            self.assertEqual(result["both"]["ratchet"]["account"]["sessions"], 2)
            json.dumps(result, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
