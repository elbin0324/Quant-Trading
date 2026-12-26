"""Offline paper recorder tests. All requests terminate in local doubles."""

import io
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from quant import m4_capture as rec
from quant.ibkr import FeedError
from quant.m4_quotes import summarize

START = datetime(2026, 1, 20, 15, 2, 3, tzinfo=UTC)
EXPIRY = date(2026, 3, 20)
IDS = {"MES": 110, "ES": 120}
STAMP = "2026-01-20T15:02:03.123456Z,2026-01-20T15:02:03Z,"


def details(symbol):
    c = NS(
        symbol=symbol,
        conId=IDS[symbol],
        exchange="CME",
        tradingClass=symbol,
        currency="USD",
        secType="FUT",
        multiplier="5" if symbol == "MES" else "50",
        lastTradeDateOrContractMonth="20260320",
    )
    return NS(contract=c, minTick=0.25, realExpirationDate="20260320", contractMonth="202603")


def ticker(symbol):
    if symbol == "MES":
        tick = NS(time=START, bidPrice=6015.25, askPrice=6015.5, bidSize=3, askSize=4)
    else:
        tick = NS(
            time=START,
            tickType=1,
            price=6015.5,
            size=2,
            tickAttribLast=NS(unreported=False, pastLimit=False),
        )
    return NS(
        contract=details(symbol).contract,
        time=START.replace(microsecond=123456),
        marketDataType=1,
        halted=0,
        tickByTicks=[tick],
    )


class TapeTests(unittest.TestCase):
    def setUp(self):
        self.tape = rec._Tape(IDS, EXPIRY, START)
        self.mes, self.es = ticker("MES"), ticker("ES")

    def test_wait_for_both_and_keep_size_only_updates_and_duplicates(self):
        self.assertEqual(self.tape.packet([self.mes]), "")
        self.mes.tickByTicks.append(ticker("MES").tickByTicks[0])
        self.mes.tickByTicks[1].askSize = 5
        self.es.tickByTicks *= 2
        self.assertEqual(
            self.tape.packet([self.mes, self.es]),
            STAMP
            + "MES,20260320,110,6015.25,6015.50,3,4,,\n"
            + STAMP
            + "MES,20260320,110,6015.25,6015.50,3,5,,\n"
            + (STAMP + "ES,20260320,120,,,,,6015.50,2\n") * 2,
        )
        self.es.tickByTicks[0].tickAttribLast.pastLimit = True
        self.assertEqual(self.tape.packet([self.es]), "")
        self.es.tickByTicks[0].tickAttribLast = NS(pastLimit=False, unreported=True)
        self.assertEqual(self.tape.packet([self.es]), "")

    def test_invalid_tick(self):
        for symbol, field, bad in [
            ("MES", "bidPrice", 6015.5),
            ("MES", "askPrice", 6014.0),
            ("MES", "bidPrice", 6015.18),
            ("MES", "askSize", 0),
            ("MES", "bidSize", 1.5),
            ("ES", "size", 2**31 - 1),
            ("ES", "price", float("nan")),
            ("ES", "time", START.replace(tzinfo=None)),
            ("MES", "time", None),
            ("MES", "time", START + timedelta(seconds=2)),
            ("ES", "time", START - timedelta(seconds=3)),
            ("MES", "time", START.replace(microsecond=1)),
        ]:
            item = ticker(symbol)
            setattr(item.tickByTicks[0], field, bad)
            with self.subTest(symbol=symbol, field=field, bad=bad), self.assertRaises(FeedError):
                rec._Tape(IDS, EXPIRY, START).packet([self.mes, self.es, item])

    def test_source_and_receipt_order_silence_and_expiry(self):
        self.tape.packet([self.mes, self.es])
        self.mes.tickByTicks[0].time = START - timedelta(seconds=1)
        with self.assertRaisesRegex(FeedError, "out-of-order"):
            self.tape.packet([self.mes])
        self.es.time = START
        with self.assertRaisesRegex(FeedError, "backwards"):
            self.tape.packet([self.es])
        with self.assertRaisesRegex(FeedError, "Timed out"):
            self.tape.check(START + timedelta(seconds=31))
        with self.assertRaisesRegex(FeedError, "expiry"):
            self.tape.check(START.replace(month=3))

    def test_status_and_identity(self):
        self.tape.packet([self.es, self.mes])
        for field, bad in [("marketDataType", mode) for mode in (None, 2, 3, 4)] + [
            ("halted", 1),
            ("halted", 2),
            ("time", None),
            ("contract", NS(symbol="ES", conId=110)),
        ]:
            event = ticker("ES")
            setattr(event, field, bad)
            with self.subTest(field=field, bad=bad), self.assertRaises(FeedError):
                self.tape.packet([event])


class Event:
    def __iadd__(self, callback):
        self.emit = callback
        return self

    def disconnect(self, callback):
        if self.emit == callback:
            del self.emit


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.err = self.enterContext(redirect_stderr(io.StringIO()))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "capture.csv"
        self.settings = rec.Settings("202603", self.path)
        self.enterContext(patch.object(rec, "_now", return_value=START))
        self.config = NS(readOnlyApi=True, HasField=lambda k: k == "readOnlyApi")
        self.tickers = {s: ticker(s) for s in IDS}
        wrapper = NS(marketDataType=Mock(), tickGeneric=Mock())
        decoder = NS(wrapper=wrapper, tally=NS(decodeFailures=0, unknownMessages=0))
        self.ib = NS(
            wrapper=wrapper,
            client=NS(decoder=decoder),
            updateEvent=Event(),
            connectAsync=AsyncMock(),
            managedAccounts=Mock(return_value=["DU123456"]),
            reqConfigAsync=AsyncMock(return_value=NS(api=NS(settings=self.config))),
            reqCurrentTimeAsync=AsyncMock(return_value=START),
            reqContractDetailsAsync=AsyncMock(side_effect=lambda c: [details(c.symbol)]),
            reqMarketDataType=Mock(),
            reqMktData=Mock(side_effect=lambda c: self.tickers[c.symbol]),
            reqTickByTickData=Mock(side_effect=lambda c, *a, **kw: self.tickers[c.symbol]),
            errorEvent=Event(),
            pendingTickersEvent=Event(),
            disconnectedEvent=Event(),
            disconnect=Mock(),
        )
        self.api = NS(
            IB=Mock(return_value=self.ib), __version__="3.1.0", StartupFetchNONE=object(), Future=NS
        )

    async def test_readonly_capture_and_exclusive_create(self):
        async def emit(_):
            self.ib.pendingTickersEvent.emit(self.tickers.values())
            self.ib.disconnectedEvent.emit()
            self.ib.pendingTickersEvent.emit(self.tickers.values())

        with (
            patch.object(rec.asyncio, "sleep", emit),
            self.assertRaisesRegex(FeedError, "disconnected"),
        ):
            await rec.capture(self.settings, self.api)
        self.ib.disconnect.assert_called_once()
        self.ib.connectAsync.assert_awaited_once_with(
            "127.0.0.1",
            7497,
            clientId=76,
            readonly=True,
            fetchFields=self.api.StartupFetchNONE,
            timeout=10,
        )
        self.ib.reqMarketDataType.assert_called_once_with(1)
        self.assertEqual(
            [
                (c.args[0].symbol, c.args[1], c.kwargs)
                for c in self.ib.reqTickByTickData.call_args_list
            ],
            [
                (s, k, dict(numberOfTicks=0, ignoreSize=False))
                for s, k in [("MES", "BidAsk"), ("ES", "Last")]
            ],
        )
        self.assertEqual(
            self.path.read_text(),
            rec.HEADER
            + "\n"
            + STAMP
            + "MES,20260320,110,6015.25,6015.50,3,4,,\n"
            + STAMP
            + "ES,20260320,120,,,,,6015.50,2\n",
        )
        self.assertNotIn("DU123456", self.err.getvalue())
        with self.assertRaises(FileExistsError):
            await rec.capture(self.settings, self.api)
        self.api.IB.assert_called_once()

    async def test_capture_round_trip_through_offline_summary(self):
        async def emit(_):
            self.ib.pendingTickersEvent.emit(self.tickers.values())
            later = ticker("MES")
            later.time += timedelta(seconds=1)
            later.tickByTicks[0].time += timedelta(seconds=1)
            later.tickByTicks[0].askPrice += 0.25
            self.ib.pendingTickersEvent.emit([later])
            self.ib.disconnectedEvent.emit()

        with (
            patch.object(rec.asyncio, "sleep", emit),
            self.assertRaisesRegex(FeedError, "disconnected"),
        ):
            await rec.capture(self.settings, self.api)
        with self.path.open(encoding="ascii", newline="") as stream:
            result = summarize(stream)
        self.assertEqual(result["rows"], {"MES": 2, "ES": 1})
        self.assertEqual(result["paired"], 1)
        self.assertEqual(result["ticks"]["spread"]["mean"], 1)

    async def test_both_books_opt_in(self):
        from quant.m18_quotes import summarize as inspect_books

        async def emit(_):
            for i in (0, 1):
                for item in self.tickers.values():
                    tick = ticker("MES").tickByTicks[0]
                    tick.time += timedelta(seconds=i)
                    item.time += timedelta(seconds=i)
                    item.tickByTicks = [tick]
                self.ib.pendingTickersEvent.emit(self.tickers.values())
            self.ib.disconnectedEvent.emit()

        with (
            patch.object(rec.asyncio, "sleep", emit),
            self.assertRaisesRegex(FeedError, "disconnected"),
        ):
            await rec.capture(replace(self.settings, both_books=True), self.api)
        self.assertEqual(
            [c.args[1] for c in self.ib.reqTickByTickData.call_args_list], ["BidAsk"] * 2
        )
        with self.path.open() as stream:
            self.assertEqual(inspect_books(stream)["seconds"]["fresh"], 1)
        with self.path.open() as stream, self.assertRaises(ValueError):
            summarize(stream)

    async def test_invalid_batch_not_published(self):
        async def emit(_):
            self.tickers["ES"].tickByTicks[0].time = self.tickers["ES"].time
            self.ib.pendingTickersEvent.emit(self.tickers.values())

        with patch.object(rec.asyncio, "sleep", emit), self.assertRaisesRegex(FeedError, "Missing"):
            await rec.capture(self.settings, self.api)
        self.assertEqual(self.path.read_text(), rec.HEADER + "\n")

    async def test_guards_before_recording(self):
        for bad in [dict(port=7496), dict(port=4001), dict(client_id=0), dict(month="202604")]:
            with self.assertRaises(ValueError):
                replace(self.settings, **bad)

        async def reject(pattern):
            with self.assertRaisesRegex(FeedError, pattern):
                await rec.capture(self.settings, self.api)
            self.assertFalse(self.path.exists())

        self.api.__version__ = "3.0.0"
        await reject("pinned")
        self.api.IB.assert_not_called()
        self.api.__version__ = "3.1.0"
        self.ib.managedAccounts.return_value = ["DU1", "U123"]
        await reject("DU")
        self.ib.managedAccounts.return_value = ["DU1"]
        self.config.readOnlyApi = False
        await reject("Read-Only")
        self.config.readOnlyApi = True
        self.ib.reqCurrentTimeAsync.return_value = START + timedelta(seconds=3)
        await reject("clock")
        self.ib.reqCurrentTimeAsync.return_value = START
        self.ib.reqTickByTickData.side_effect = None
        await reject("verify")

    async def test_contract_validation(self):
        for field, bad in [
            ("symbol", "ES"),
            ("exchange", "SMART"),
            ("multiplier", "50"),
            ("currency", "EUR"),
            ("secType", "CONTFUT"),
            ("conId", 0),
            ("tradingClass", "ES"),
        ]:
            d = details("MES")
            setattr(d.contract, field, bad)
            with self.subTest(field=field), self.assertRaises(FeedError):
                rec._contract([d], "MES", "202603")
        d = details("MES")
        d.realExpirationDate = d.contract.lastTradeDateOrContractMonth = "20260319"
        self.ib.reqContractDetailsAsync.side_effect = [[d], [details("ES")]]
        with self.assertRaisesRegex(FeedError, "same expiry"):
            await rec.capture(self.settings, self.api)
        self.ib.reqMktData.assert_not_called()

    @unittest.skipUnless(find_spec("ib_async"), "optional IBKR extra")
    async def test_pinned_wrapper_wire_time_and_absent_time_without_socket(self):
        import ib_async as api

        self.assertEqual(api.__version__, "3.1.0")
        ib = api.IB()
        ib.client.reqMktData = Mock()
        ib.client.reqTickByTickData = Mock()
        ib.client.getReqId = Mock(side_effect=range(1, 5))
        tape = rec._Tape(IDS, EXPIRY, START)
        batches = []
        ib.pendingTickersEvent += lambda tickers: batches.append(list(tickers))
        w = ib.wrapper
        w.tcpDataArrived()
        w.lastTime = START.replace(microsecond=123456)
        for key, symbol, kind in [(1, "MES", "BidAsk"), (3, "ES", "Last")]:
            c = api.Future(symbol, "20260320", "CME", conId=IDS[symbol])
            self.assertIs(ib.reqMktData(c), ib.reqTickByTickData(c, kind))
            w.marketDataType(key, 1)
        w.tickByTickBidAsk(2, int(START.timestamp()), 6015.25, 6015.5, 3, 4, api.TickAttribBidAsk())
        w.tickByTickAllLast(
            4, 1, int(START.timestamp()), 6015.5, 2, api.TickAttribLast(), "CME", ""
        )
        w.tcpDataProcessed()
        self.assertEqual(
            sorted(tape.packet(batches.pop()).splitlines()),
            [
                STAMP + "ES,20260320,120,,,,,6015.50,2",
                STAMP + "MES,20260320,110,6015.25,6015.50,3,4,,",
            ],
        )
        w.tcpDataArrived()
        w.lastTime = START + timedelta(seconds=1)
        w.tickByTickBidAsk(2, 0, 6015.25, 6015.5, 4, 4, api.TickAttribBidAsk())
        w.tcpDataProcessed()
        with self.assertRaisesRegex(FeedError, "Missing"):
            tape.packet(batches.pop())
