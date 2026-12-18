"""Synthetic, offline checks for the ES and MES quote diagnostics."""

import hashlib
import unittest
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quant.m4_quotes import HEADER

RESEARCH = all(find_spec(module) for module in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools.m6_micro import (
        NS,
        TBBO,
        TICK,
        add_trades,
        capture,
        order_flow,
        seconds,
        summary,
        tbbo,
        ticks,
    )


@unittest.skipUnless(RESEARCH, "needs research extra")
class TestMicro(unittest.TestCase):
    def test_flow_across_sizes_improvements_and_retreats(self):
        # Same-price bid +3 and ask -2. Then both improve. Then both retreat.
        events = np.array(
            [
                [100, 104, 8, 7],
                [100, 104, 11, 5],
                [101, 103, 12, 20],
                [100, 104, 2, 6],
            ]
        )
        np.testing.assert_array_equal(order_flow(*events.T), [5, -8, 8])

    def test_file_order_strict_boundaries_prefix_and_gaps(self):
        times = np.array([1, 10, 10, 22, 43, 50]) * (NS // 10)
        sizes = np.array([10, 15, 13, 9, 12, 30])

        def panel(n):
            return seconds(times[:n], [100] * n, [101] * n, sizes[:n], [7] * n)

        frame = panel(6)
        self.assertEqual(frame.index.tolist(), [1, 2, 3, 5])
        self.assertAlmostEqual(frame.loc[1, "queue"], 3 / 17)
        self.assertAlmostEqual(frame.loc[2, "queue"], 6 / 20)
        self.assertEqual(frame.loc[2, "age_ms"], 1000)
        self.assertEqual(frame.loc[2, "ofi"], 3)
        self.assertEqual(frame.loc[3, "ofi"], -4)
        self.assertTrue(np.isnan(frame.loc[5, "ofi"]))
        self.assertEqual(summary(frame)["complete_windows"], 0)
        pd.testing.assert_frame_equal(panel(4), frame.loc[[1, 2]])

    def test_signed_volume_uses_all_ties_but_no_future_trades(self):
        frame = pd.DataFrame(index=[1, 2, 3])
        stats = add_trades(
            frame,
            np.array([NS - 1, NS, NS]),
            np.array([True, False, True]),
            np.array([2, 5, 3]),
            np.array([101, 99, 103]),
            np.full(3, 100),
            np.full(3, 101),
        )
        self.assertEqual(frame.signed_volume.tolist(), [2, -2, 0])
        self.assertEqual(stats["contracts_beyond_touch"], 8)
        self.assertEqual(stats["prints_beyond_touch"], 2)
        self.assertAlmostEqual(stats["volume_weighted_excess_ticks"], 1.1)

    def test_delay_and_half_spreads_for_both_directions(self):
        frame = seconds(
            np.arange(1, 6) * NS,
            [99, 100, 101, 103, 106],
            [100, 101, 104, 105, 108],
            [8] * 5,
            [2] * 5,
        )
        row = summary(frame)["queue"]
        self.assertEqual(row["compared"], 1)
        self.assertEqual(row["same_second_ticks"], 1)
        self.assertEqual(row["next_second_ticks"], 2)
        self.assertEqual(row["delay_touch_ticks"], 104 - 101)
        self.assertEqual(row["delayed_second_ticks"], 1.5)
        self.assertEqual(row["two_half_spreads_ticks"], 2.5)
        self.assertEqual(row["delayed_less_spreads_ticks"], 103 - 104)
        frame["queue"] *= -1
        row = summary(frame)["queue"]
        self.assertEqual(row["delay_touch_ticks"], 100 - 101)
        self.assertEqual(row["delayed_less_spreads_ticks"], 101 - 105)

    def test_six_seconds_requires_every_intermediate_observation(self):
        px = np.arange(100, 110)
        frame = seconds(np.arange(1, 11) * NS, px, px + 1, [3] * 10, [1] * 10)
        row = summary(frame, lag=6)["queue"]
        self.assertEqual(row["compared"], 1)
        self.assertEqual(row["delay_touch_ticks"], 6)
        self.assertEqual(row["delayed_second_ticks"], 1)
        self.assertEqual(row["delayed_less_spreads_ticks"], 0)
        self.assertEqual(summary(frame.drop(5), lag=6)["queue"]["compared"], 0)

    def test_capture_uses_mes_sizes_and_rejects_stale_second(self):
        rows = [HEADER]
        for s in range(6):
            wire = 0 if s == 3 else s
            rows.append(
                f"2025-01-10T15:00:{s:02}.000000Z,2025-01-10T15:00:{wire:02}Z,"
                f"MES,20250321,12,5000.25,5000.50,{s + 1},2,,"
            )
        # Give the stale event a nondecreasing wire clock.
        for s in (1, 2):
            rows[s + 1] = rows[s + 1].replace(f":{s:02}Z", ":00Z")
        rows.insert(
            1, "2025-01-10T15:00:00.000000Z,2025-01-10T15:00:00Z,ES,20250321,34,,,,,5000.25,8"
        )
        raw = "\n".join(rows)
        frame, meta = capture(StringIO(raw))
        self.assertEqual(meta["excluded_seconds"], 1)
        self.assertEqual(len(frame), 4)
        self.assertNotIn("signed_volume", frame.columns)
        self.assertEqual(frame.iloc[1].ofi, 1)
        self.assertTrue(np.isnan(frame.iloc[-1].ofi))
        with self.assertRaises(ValueError):
            capture(StringIO(raw.replace("5000.50", "5000.25")))

    @unittest.skipUnless(find_spec("zstandard"), "needs archive extra")
    def test_pinned_dbn_layout_and_bad_second(self):
        import zstandard

        meta = b"GLBX.MDP3\0ES.n.0\0"
        packet = b"DBN\x01" + len(meta).to_bytes(4, "little") + meta
        rows = np.zeros(5, dtype=TBBO)
        self.assertEqual(TBBO.itemsize, 80)
        rows["length"], rows["rtype"], rows["publisher"], rows["instrument"] = 20, 1, 1, 314863
        rows["action"], rows["side"], rows["size"] = b"T", b"A", 5
        rows["price"], rows["bid"], rows["ask"] = 100 * TICK, 100 * TICK, 101 * TICK
        rows["nb"], rows["na"] = 4, 5
        rows["recv"] = np.array([1, 2, 2, 3, 4]) * NS
        rows["side"][1], rows["bid"][1] = b"N", 102 * TICK
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.zst"
            data = zstandard.compress(packet + rows.tobytes())
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "Unexpected revision"):
                tbbo(path)
            with patch("tools.m6_micro.TBBO_SHA", hashlib.sha256(data).hexdigest()):
                frame, result = tbbo(path)
            self.assertEqual(result["unknown_crossed"], 1)
            self.assertEqual(frame.index.tolist(), [2, 4])
            self.assertEqual(frame.signed_volume.tolist(), [-5, -5])
            self.assertNotIn("ofi", frame.columns)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            ticks(np.array([100 * TICK + 1]))
        with self.assertRaises(ValueError):
            seconds([2, 1], [1, 1], [2, 2], [5, 5], [3, 3])
        for a, n in [(99, 8), (100, 8), (101, 0)]:
            with self.assertRaises(ValueError):
                seconds([1], [100], [a], [n], [5])
