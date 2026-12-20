"""Exercise the pinned IB decoder and capture path with invented messages, offline."""

import csv
import io
import logging
import unittest
from contextlib import redirect_stderr
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from quant import m4_capture as rec

START = datetime(2026, 1, 15, 15, 0, 0, 125000, tzinfo=UTC)
EXPIRY = date(2026, 3, 20)
HAS_RESEARCH = all(find_spec(k) for k in ("numpy", "pandas", "exchange_calendars"))


def mode(req, code):
    from ib_async._pb.MarketDataType_pb2 import MarketDataType

    return 58, MarketDataType(reqId=req, marketDataType=code).SerializeToString()


def generic(req, value, kind=49):
    from ib_async._pb.TickGeneric_pb2 import TickGeneric

    return 45, TickGeneric(reqId=req, tickType=kind, value=value).SerializeToString()


def pair(second, price=6000, books=False):
    from ib_async._pb.TickByTickData_pb2 import TickByTickData

    stamp = int(START.timestamp()) + second
    quote = dict(time=stamp, priceBid=price, priceAsk=price + 0.25, sizeBid="2", sizeAsk="3")
    trade = dict(time=stamp, price=price, size="2")
    mes = TickByTickData(reqId=2, tickType=3, historicalTickBidAsk=quote)
    es = (
        TickByTickData(reqId=4, tickType=3, historicalTickBidAsk=quote)
        if books
        else TickByTickData(reqId=4, tickType=1, historicalTickLast=trade)
    )
    return (99, mes.SerializeToString()), (99, es.SerializeToString())


class PriceTests(unittest.TestCase):
    def test_recordable_range(self):
        for symbol in ("ES", "MES"):
            self.assertEqual(rec._price(symbol, 1000), "1000.00")
            self.assertEqual(rec._price(symbol, 100000), "100000.00")
            for value in (0.25, 999.75, 100000.25):
                with self.subTest(symbol=symbol, price=value), self.assertRaises(rec.FeedError):
                    rec._price(symbol, value)


@unittest.skipUnless(find_spec("ib_async"), "optional IBKR extra")
class GuardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import ib_async as api

        self.assertEqual(api.__version__, "3.1.0")
        self.api = api
        self.live = (mode(1, 1), mode(3, 1))
        self.first = (*self.live, *pair(0))
        self.addCleanup(logging.disable, logging.root.manager.disable)
        logging.disable(logging.CRITICAL)  # same as the recorder CLI

    async def capture(self, batches, reason, *, books=False, break_guard=None):
        ib = self.api.IB()
        ib.client.connectAsync = AsyncMock(side_effect=AssertionError("offline test"))
        ib.client.reqMarketDataType = Mock()
        ib.client.reqMktData = Mock()
        ib.client.reqTickByTickData = Mock()
        ib.client.getReqId = Mock(side_effect=range(1, 5))
        contracts = {
            symbol: self.api.Future(symbol, "20260320", "CME", conId=identity)
            for symbol, identity in (("MES", 110), ("ES", 120))
        }
        api = SimpleNamespace(IB=lambda: ib, __version__=self.api.__version__)
        wrapper = ib.wrapper
        originals = wrapper.marketDataType, wrapper.tickGeneric
        decoder = ib.client.decoder
        if break_guard:
            break_guard(ib)

        async def emit(_):
            # Send later good batches too, before the waiter can react.
            for i, batch in enumerate(batches):
                wrapper.tcpDataArrived()
                wrapper.lastTime = START + timedelta(seconds=i)
                for key, payload in batch:
                    decoder.processProtoBuf(key, payload)
                wrapper.tcpDataProcessed()
            ib.disconnectedEvent.emit()

        with (
            TemporaryDirectory() as directory,
            redirect_stderr(io.StringIO()) as err,
            patch.object(rec, "_now", return_value=START),
            patch.object(rec, "_connect", return_value=(contracts, EXPIRY)) as connect,
            patch.object(rec.asyncio, "sleep", emit),
        ):
            path = Path(directory) / "test.csv"
            settings = rec.Settings("202603", path, both_books=books)
            with self.assertRaisesRegex(rec.FeedError, reason) as failure:
                await rec.capture(settings, api)
            self.assertEqual(ib.client.tally.connectAttempts, 0)
            ib.client.connectAsync.assert_not_called()
            if break_guard:
                connect.assert_not_awaited()
                self.assertFalse(path.exists())
                return
            self.assertEqual((wrapper.marketDataType, wrapper.tickGeneric), originals)
            self.assertNotIn("private-marker", err.getvalue() + str(failure.exception))
            rows = list(csv.reader(path.read_text(encoding="ascii").splitlines()))
            self.assertEqual(rows.pop(0), rec.HEADER.split(","))
            return rows

    async def test_transient_status_quarantines_whole_batch_and_later_input(self):
        for req in (1, 3):
            for bad, recovery, reason in [
                (generic(req, 1), generic(req, 0), "Trading halted"),
                (generic(req, 2), generic(req, 0), "Trading halted"),
                (generic(req, 1, 90), generic(req, 0, 90), "Trading halted"),
                (generic(req, -1), generic(req, 0), "unverified"),
                (generic(req, None), generic(req, 0), "unverified"),
                *((mode(req, k), mode(req, 1), "unverified") for k in (2, 3, 4, 99, None)),
            ]:
                with self.subTest(req=req, bad=bad):
                    mes, es = pair(1)
                    dirty = (mes, bad, es, recovery)
                    rows = await self.capture([self.first, dirty, pair(2)], reason)
                    self.assertCountEqual([r[2] for r in rows], ["ES", "MES"])
                    self.assertTrue(all(r[0] == "2026-01-15T15:00:00.125000Z" for r in rows))

    async def test_decoder_failure_with_or_without_other_ticks(self):
        malformed = (99, b"\x0a\xffprivate-marker")
        for dirty in [(malformed,), (*pair(1), malformed), ((999, b"private-marker"),)]:
            with self.subTest(dirty=dirty):
                # No following batch. Even a dropped message with no pending
                # tickers must fail before the synthetic disconnect.
                rows = await self.capture([self.first, dirty], "decoder failed")
                self.assertCountEqual([r[2] for r in rows], ["ES", "MES"])
        rows = await self.capture([(malformed,), (*self.live, *pair(1))], "decoder failed")
        self.assertEqual(rows, [])

    async def test_startup_only_ticks_after_both_live_and_keep_repeated_ticks(self):
        first = (*pair(0, 6001), mode(1, 1), *pair(0, 6002), mode(3, 1), *pair(0))
        second = (generic(3, 0), generic(1, 1, 54), *pair(1), *pair(1))
        rows = await self.capture([first, second], "disconnected")
        self.assertCountEqual([r[2] for r in rows], ["ES", "MES"] * 3)
        self.assertTrue(all((r[5] or r[9]) == "6000.00" for r in rows))

    async def test_bad_preconfirmation_tick_still_invalidates_startup_batch(self):
        dirty = (*pair(0, 999), *self.live, *pair(0))
        self.assertEqual(await self.capture([dirty, pair(1)], "Invalid (ES|MES) price"), [])

    async def test_split_startup_and_dual_book_halt(self):
        first = (mode(1, 1), *pair(0, books=True))
        second = (*pair(1, 6002, True), mode(3, 1), *pair(1, books=True))
        dirty = (*pair(2, books=True), generic(3, 1), generic(3, 0))
        rows = await self.capture([first, second, dirty], "Trading halted", books=True)
        self.assertCountEqual([r[2] for r in rows], ["ES", "MES"])
        self.assertTrue(all(r[5] == "6000.00" for r in rows))

    async def test_failure_before_subscriptions(self):
        for change in (
            lambda ib: setattr(ib.client.decoder, "wrapper", None),
            lambda ib: setattr(ib.client.decoder, "tally", None),
            lambda ib: setattr(ib.wrapper, "marketDataType", None),
            lambda ib: setattr(ib.client.tally, "decodeFailures", 1),
        ):
            with self.subTest(change=change):
                await self.capture([], "decoder|status", break_guard=change)


@unittest.skipUnless(HAS_RESEARCH, "research dependencies")
class AvailabilityTests(unittest.TestCase):
    def test_zero_receipt_skew_does_not_prove_timely_confirmation(self):
        from quant.m19_context import describe
        from quant.m19_signal import decide
        from quant.m19_stream import watches
        from quant.m20_calendar import _frames, load
        from quant.m20_journal import journal
        from tools.m19_replay import fixture

        day, decision = "2026-01-15", 59071
        stamp = "2026-01-15T15:24:30."
        for d in (1, -1):
            for final in (True, False):
                with self.subTest(direction=d, final=final):
                    # Same trade price. The late batch moves both MES sides
                    # one tick, retaining a one-tick spread and enough room.
                    rows = fixture(direction=d, confirm=not final).readlines()
                    later = fixture(direction=d, confirm=final)
                    i = next(i for i, r in enumerate(rows) if r.startswith(stamp)) + 2
                    rows[i:i] = [
                        r.replace(".125000Z", ".999900Z") for r in later if r.startswith(stamp)
                    ]
                    _, raw, coverage = load([io.StringIO("".join(rows))], day, day)
                    self.assertEqual(coverage["days"][day]["paired"], 2200)
                    # Two possible validation times on the exact same receipt log.
                    for lag, expected in [(50, final), (150, not final)]:
                        packets = [
                            p for p in raw[day] if p.received_us + lag < decision * 1_000_000
                        ]
                        frames = _frames(packets, decision)
                        (w,) = watches(day, frames)
                        q = decide(w, frames)
                        self.assertEqual((q.status, q.decision_s), ("ready", decision))
                        self.assertEqual(q.confirmed, expected)
                        event = dict(
                            watch=asdict(w), signal=asdict(q), context=describe(w, q, frames)
                        )
                        (row,) = journal(day, frames, packets, [event])
                        path = row["packet_path"]
                        self.assertEqual(path["decision_skew_us"], 0)
                        self.assertEqual(path["decision_slack_us"], 100 if lag == 50 else 875000)
