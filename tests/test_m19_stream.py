"""Receipt clock and swing tests using synthetic ES and MES packets only."""

import io
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))
if HAS_RESEARCH:
    import numpy as np

    from quant.m4_quotes import HEADER
    from quant.m15_learn import initial_visits
    from quant.m15_timing import visits
    from quant.m19 import Frame, Watch
    from quant.m19_stream import load, watches
    from tools.m19_replay import fixture

DAY = "2026-01-15"
START = datetime(2026, 1, 15, 15, tzinfo=UTC)


def packet(s, symbol="ES", *, stamp=None, start=START, price=100, size=1, expiry="20260320"):
    recv = start + timedelta(seconds=s)
    wire = recv if stamp is None else start + timedelta(seconds=stamp)
    times = f"{recv:%Y-%m-%dT%H:%M:%S.%fZ},{wire:%Y-%m-%dT%H:%M:%SZ}"
    if symbol == "ES":
        return f"{times},ES,{expiry},11,,,,,{price},{size}"
    return f"{times},MES,{expiry},12,{price},{price + 0.25},{size},3,,"


def stream(*rows):
    return io.StringIO("\n".join((HEADER, *rows)) + "\n")


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class ReceiptTest(unittest.TestCase):
    def test_last_trade_volume_and_latest_quote_with_same_receipt(self):
        rows = [
            packet(0.125),
            packet(0.5, "MES"),
            packet(0.5, "MES", price=101, size=8),
            packet(0.5, price=100.5, size=4),
            packet(1.0, price=102),
            packet(1.0, "MES", price=102, size=5),
            packet(2.0, price=98),
        ]
        self.assertEqual(
            load(stream(*rows))[DAY],
            [Frame(57601, 402, 5, 404, 405, 8, 3), Frame(57602, 408, 1, 408, 409, 5, 3)],
        )
        # Later packets never enter a previously completed interval.
        self.assertEqual(load(stream(*rows[:5]))[DAY], load(stream(*rows))[DAY][:1])
        self.assertEqual(load(stream(*rows[:4])), {})

    def test_explicit_missing_idle_seconds_no_carry(self):
        rows = [packet(0), packet(2, "MES"), packet(5)]
        self.assertEqual(
            load(stream(*rows))[DAY],
            [
                Frame(57601, 400, 1),
                Frame(57602),
                Frame(57603, bid=400, ask=401, bid_size=1, ask_size=3),
                Frame(57604),
                Frame(57605),
            ],
        )

    def test_wire_age_at_boundary_and_invalid_stamps(self):
        rows = [
            packet(0.25, stamp=-2),
            packet(0.5, stamp=-1, size=7),
            packet(0.5, "MES", stamp=-2),
            packet(1.0, stamp=-1),
            packet(2),
        ]
        self.assertEqual(load(stream(*rows))[DAY], [Frame(57601, 400, 7), Frame(57602)])
        with self.assertRaises(ValueError):
            load(stream(packet(0.5, stamp=-3)))

    def test_reject_malformed_batches_before_processing(self):
        for rows in [
            [packet(0), packet(1, "MES", expiry="20260619")],
            [packet(0, price=100.1)],
            [packet(0, size=0)],
            [packet(0, "MES", size=0)],
            [packet(0, "MES").replace("100.25", "100.00")],
            [packet(0, "MES").replace(",MES,", ",ES,")],
            [packet(0, "MES").replace(",12,", ",11,"), packet(1)],
            [packet(1), packet(0.5)],
            [packet(0.5), packet(0.75, stamp=-1)],
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                load(stream(*rows))

    def test_summer_clock_pause_and_overnight(self):
        start = datetime(2026, 7, 1, 20, 59, 58, tzinfo=UTC)
        rows = [packet(s, start=start, expiry="20260918") for s in (0, 1, 2, 3602, 3603)]
        self.assertEqual(
            load(stream(*rows)),
            {
                "2026-07-01": [Frame(82799, 400, 1)],
                "2026-07-02": [Frame(1, 400, 1)],
            },
        )


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class FrozenDetector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = load(fixture())[DAY]
        cls.ref = [Watch(DAY, 59038, 1, 24028, 8), Watch(DAY, 59122, -1, 24006, 9)]

    def test_full_and_truncated_v15_parity_on_reflections(self):
        data = Path(self.enterContext(TemporaryDirectory()))
        for sign in (1, -1):
            frames = self.frames if sign == 1 else load(fixture(direction=-1))[DAY]
            ref = [
                replace(w, d=w.d * sign, pivot=24000 + sign * (w.pivot - 24000)) for w in self.ref
            ]
            self.assertEqual(watches(DAY, frames), ref)
            for n in (1437, 1438, 1521, 1522, 2200):
                a = np.array([[f.s, f.es / 4] for f in frames[:n]])
                v = initial_visits(visits(DAY, a, data=data, seconds=True))
                expected = [
                    Watch(DAY, int(r.s), int(r.d), int(r.level * 4), int(np.ceil(r.excursion * 2)))
                    for r in v.itertuples()
                ]
                self.assertEqual(watches(DAY, frames[:n]), expected)
                self.assertEqual(expected, [w for w in ref if w.s <= frames[n - 1].s])

    def test_local_checks_no_archive_and_unknown_quotes(self):
        frames = [Frame(f.s, f.es) for f in self.frames]
        with patch("numpy.load", side_effect=AssertionError("Historical price read")):
            self.assertEqual(watches(DAY, frames), self.ref)
            self.assertFalse(watches("2026-01-17", frames))
            self.assertFalse(watches("2026-03-13", frames))
            self.assertFalse(watches(DAY, [Frame(10)]))
        # A long outage restarts history, leaving no time for a new warmup.
        frames[1200:1210] = [Frame(f.s) for f in frames[1200:1210]]
        self.assertEqual(watches(DAY, frames), [])

    def test_late_contacts_and_already_crossed_pivots(self):
        shifted = [replace(f, s=f.s + 22000) for f in self.frames]
        self.assertEqual(watches(DAY, shifted), [])
        first = self.frames[:1438]
        first[-1] = replace(first[-1], es=24036)
        self.assertEqual(watches(DAY, first), [])

    def test_bad_frame_grid_and_price(self):
        for frames in (
            [Frame(1), Frame(3)],
            [Frame(0)],
            [Frame(82800)],
            [Frame(1, 0)],
            [Frame(1, 100.5)],
            [Frame(1, True)],
        ):
            with self.assertRaises(ValueError):
                watches(DAY, frames)


if __name__ == "__main__":
    unittest.main()
