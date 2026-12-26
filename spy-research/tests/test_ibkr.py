"""Offline tests. All network calls are replaced, including with ib_async installed."""

import asyncio
import io
import sys
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from quant.ibkr import FeedError, Settings, _contract, _Recorder, capture, main
from quant.quotes import HEADER, read_quotes

MONTH = "209912"
RECEIVED = datetime(2026, 3, 4, 15, 25, 40, 123456, tzinfo=UTC)
SOURCE = RECEIVED.replace(microsecond=0)


def details(month=MONTH):
    contract = NS(
        conId=12345,
        secType="FUT",
        symbol="MNQ",
        tradingClass="MNQ",
        currency="USD",
        multiplier="2",
        exchange="CME",
        localSymbol="MNQZ9",
        lastTradeDateOrContractMonth=month + "18",
    )
    return NS(contract=contract, contractMonth=month, realExpirationDate=month + "18", minTick=0.25)


def tick(**changes):
    attrs = {
        "time": SOURCE,
        "bidPrice": 21000.25,
        "askPrice": 21000.5,
        "bidSize": 2.0,
        "askSize": 3.0,
    }
    return NS(**(attrs | changes))


def packet(*ticks, mode=1, received=RECEIVED):
    return NS(time=received, marketDataType=mode, halted=None, tickByTicks=ticks)


class ValidationTests(unittest.TestCase):
    def test_settings(self):
        settings = Settings(MONTH, Path("mnq.csv"), port=4002)
        for changes in (
            {"month": "202602"},
            {"month": "20260319"},
            {"month": "MNQ"},
            {"port": 7496},
            {"port": 4001},
            {"client_id": 0},
            {"client_id": -1},
            {"max_age": 999},
            {"max_age": float("nan")},
            {"idle_timeout": 0},
            {"idle_timeout": float("inf")},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(settings, **changes)

    def test_single_matching_unexpired_contract(self):
        valid = details()
        self.assertIs(_contract([valid], MONTH), valid.contract)
        for replies, month in (
            ([], MONTH),
            ([valid, valid], MONTH),
            ([details("209909")], MONTH),
            ([details("200003")], "200003"),
        ):
            with self.subTest(replies=replies), self.assertRaises(FeedError):
                _contract(replies, month)
        for key, value in (
            ("conId", 0),
            ("secType", "CONTFUT"),
            ("symbol", "NQ"),
            ("tradingClass", "NQ"),
            ("multiplier", "20"),
            ("currency", "CAD"),
            ("exchange", "SMART"),
            ("lastTradeDateOrContractMonth", "20990918"),
            ("minTick", 0.5),
            ("contractMonth", "209909"),
            ("realExpirationDate", "20991232"),
        ):
            invalid = details()
            setattr(invalid if hasattr(invalid, key) else invalid.contract, key, value)
            with self.subTest(key=key), self.assertRaises(FeedError):
                _contract([invalid], MONTH)

    def setUp(self):
        self.stream = io.StringIO()
        self.recorder = _Recorder(self.stream, 5)

    def test_explicit_live_status_required(self):
        self.assertFalse(self.recorder.record(packet(tick(), mode=None)))
        self.assertFalse(self.recorder.record(packet()))
        for mode in (None, 2, 3, 4, 999):
            with self.subTest(mode=mode), self.assertRaises(FeedError):
                self.recorder.record(packet(tick(), mode=mode))
        halted = packet(tick())
        halted.halted = 1
        with self.assertRaisesRegex(FeedError, "halted"):
            self.recorder.record(halted)
        self.assertEqual(self.stream.getvalue(), HEADER + "\n")

    def test_invalid_ticks(self):
        for bad in (
            tick(bidPrice=0),
            tick(askPrice=float("nan")),
            tick(bidPrice=21000.1),
            tick(askPrice=float("inf")),
            tick(askPrice=21000.25),
            tick(bidPrice=21001),
            tick(bidSize=-1),
            tick(askSize=0),
            tick(bidSize=1.5),
            tick(askSize=float("nan")),
            tick(time=SOURCE - timedelta(seconds=5)),
            tick(time=SOURCE + timedelta(seconds=2)),
            tick(time=RECEIVED),
            tick(time=None),
            tick(time=SOURCE.replace(tzinfo=None)),
        ):
            with self.subTest(bad=bad), self.assertRaises(FeedError):
                self.recorder.record(packet(bad))
        self.assertEqual(self.stream.getvalue(), HEADER + "\n")

    def test_reversals_in_either_clock_fail(self):
        self.assertTrue(self.recorder.record(packet(tick())))
        with self.assertRaisesRegex(FeedError, "Out-of-order"):
            self.recorder.record(packet(tick(time=SOURCE - timedelta(seconds=1))))
        with self.assertRaisesRegex(FeedError, "backwards"):
            self.recorder.record(packet(tick(), received=RECEIVED - timedelta(microseconds=1)))

    def test_sigint_is_a_clean_cli_exit(self):
        with (
            patch.dict(sys.modules, {"ib_async": NS(__version__="3.1.0")}),
            patch("quant.ibkr.capture", side_effect=KeyboardInterrupt),
        ):
            self.assertEqual(main(["--month", MONTH, "--output", "unused"]), 0)


class Event:
    def __iadd__(self, handler):
        self.emit = handler
        return self


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(redirect_stderr(io.StringIO()))
        self.path = Path(folder) / "ticks.csv"
        self.settings = Settings(MONTH, self.path, idle_timeout=1)
        self.details = details()
        self.ticker = packet(tick(), tick(askSize=1))
        self.ticker.updateEvent = Event()
        self.ready = asyncio.Event()
        self.ib = NS(
            errorEvent=Event(),
            disconnectedEvent=Event(),
            connectAsync=AsyncMock(),
            managedAccounts=Mock(return_value=["DU123"]),
            reqContractDetailsAsync=AsyncMock(return_value=[self.details]),
            reqMarketDataType=Mock(),
            reqMktData=Mock(return_value=self.ticker),
            reqTickByTickData=Mock(side_effect=self.subscribe),
            disconnect=Mock(),
        )
        self.api = NS(IB=Mock(return_value=self.ib), Future=NS, StartupFetchNONE=object())

    def subscribe(self, *args, **kwargs):
        self.ready.set()
        return self.ticker

    async def start(self):
        task = asyncio.create_task(capture(self.settings, self.api))
        self.addAsyncCleanup(self.cancel, task)
        await asyncio.wait_for(self.ready.wait(), timeout=1)
        return task

    @staticmethod
    async def cancel(task):
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_offline_capture_to_reader_and_disconnect(self):
        task = await self.start()
        self.ib.connectAsync.assert_awaited_once_with(
            "127.0.0.1",
            7497,
            clientId=71,
            timeout=10,
            readonly=True,
            fetchFields=self.api.StartupFetchNONE,
        )
        query = self.ib.reqContractDetailsAsync.await_args.args[0]
        self.assertEqual(query.lastTradeDateOrContractMonth, MONTH)
        self.assertEqual((query.symbol, query.exchange, query.currency), ("MNQ", "CME", "USD"))
        self.ib.reqMarketDataType.assert_called_once_with(1)
        self.ib.reqMktData.assert_called_once_with(self.details.contract)
        self.ib.reqTickByTickData.assert_called_once_with(
            self.details.contract,
            "BidAsk",
            numberOfTicks=0,
            ignoreSize=False,
        )
        self.ib.errorEvent.emit(-1, 2104, "farm OK", None)
        self.assertEqual(self.path.read_text(), HEADER + "\n")
        self.ticker.updateEvent.emit(self.ticker)
        # The tailing process can read both rows while capture is still running.
        rows = list(read_quotes(self.path))
        self.assertEqual([row.ts for row in rows], [RECEIVED, RECEIVED])
        self.assertEqual([row.ask_size for row in rows], [3, 1])
        self.assertIn("2026-03-04T15:25:40.123456Z,21000.25,21000.50,2,3", self.path.read_text())
        self.ib.disconnectedEvent.emit()
        self.ticker.updateEvent.emit(self.ticker)
        with self.assertRaisesRegex(FeedError, "disconnected"):
            await task
        self.ib.disconnect.assert_called_once()
        self.assertEqual(list(read_quotes(self.path)), rows)

    async def test_subscription_error_stops_before_next_packet(self):
        task = await self.start()
        self.ib.errorEvent.emit(11, 10167, "delayed data", None)
        self.ticker.updateEvent.emit(self.ticker)
        with self.assertRaisesRegex(FeedError, "10167"):
            await task
        self.assertEqual(self.path.read_text(), HEADER + "\n")

    async def test_invalid_ticks_reach_owner(self):
        task = await self.start()
        self.ticker.updateEvent.emit(packet(tick(bidSize=0)))
        self.ticker.updateEvent.emit(self.ticker)
        with self.assertRaisesRegex(FeedError, "Invalid MNQ"):
            await task
        self.assertEqual(self.path.read_text(), HEADER + "\n")
        self.ib.disconnect.assert_called_once()

    async def test_idle_timeout(self):
        with self.assertRaisesRegex(FeedError, "Timed out"):
            await capture(replace(self.settings, idle_timeout=0.005), self.api)
        self.ib.disconnect.assert_called_once()

    async def test_cancel_releases_session(self):
        task = await self.start()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.ib.disconnect.assert_called_once()

    async def test_unknown_or_mixed_accounts_refused(self):
        for accounts in ([], ["U123"], ["DU123", "U456"], ["DU"]):
            self.ib.managedAccounts.return_value = accounts
            with self.subTest(accounts=accounts), self.assertRaisesRegex(FeedError, "DU"):
                await capture(self.settings, self.api)
        self.ib.reqContractDetailsAsync.assert_not_called()
        self.assertFalse(self.path.exists())

    async def test_existing_file_refused_before_connect(self):
        self.path.write_text("preserve me")
        with self.assertRaises(FileExistsError):
            await capture(self.settings, self.api)
        self.assertEqual(self.path.read_text(), "preserve me")
        self.api.IB.assert_not_called()

    async def test_ib_async_real_wrapper_offline(self):
        try:
            import ib_async as api
        except ImportError:
            self.skipTest("Install the IBKR extra for the offline wrapper integration test.")
        if api.__version__ != "3.1.0":
            self.skipTest("Requires ib_async 3.1.0.")
        ib = api.IB()
        ib.connectAsync = AsyncMock()
        ib.managedAccounts = Mock(return_value=["DU123"])
        fields = vars(self.details.contract).copy()
        fields.pop("secType")
        self.details.contract = api.Future(**fields)
        ib.reqContractDetailsAsync = AsyncMock(return_value=[self.details])
        ib.client.reqMarketDataType = Mock()
        ib.client.reqMktData = Mock()
        ib.client.getReqId = Mock(side_effect=[11, 12])

        def emit_packets():
            wrapper = ib.wrapper
            wrapper.tcpDataArrived()
            wrapper.marketDataType(11, 1)
            for size in (2, 1):
                wrapper.tickByTickBidAsk(
                    12,
                    int(wrapper.lastTime.timestamp()),
                    21000.25,
                    21000.5,
                    size,
                    3.0,
                    api.TickAttribBidAsk(),
                )
            wrapper.tcpDataProcessed()
            wrapper.tcpDataArrived()
            wrapper.tickByTickBidAsk(12, 0, 21000.25, 21000.5, 4, 3, api.TickAttribBidAsk())
            wrapper.tcpDataProcessed()

        ib.client.reqTickByTickData = Mock(
            side_effect=lambda *_: asyncio.get_running_loop().call_soon(emit_packets)
        )
        with (
            patch.object(api, "IB", return_value=ib),
            self.assertRaisesRegex(FeedError, "Missing IBKR"),
        ):
            await capture(self.settings, api)
        self.assertEqual([row.bid_size for row in read_quotes(self.path)], [2, 1])
