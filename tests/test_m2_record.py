import io
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from quant import m2_record as recorder
from quant.ibkr import FeedError

START = datetime(2026, 1, 20, 1, 2, 3, tzinfo=UTC)
PRICE = {"ES": 6021.25, "NQ": 21321.75, "RTY": 2000.1, "VIX": 17.89}


def at(seconds):
    return START + timedelta(seconds=seconds)


def details(symbol):
    c = NS(
        symbol=symbol,
        currency="USD",
        exchange="CME",
        secType="FUT",
        conId=list(PRICE).index(symbol) + 1,
        tradingClass=symbol,
        lastTradeDateOrContractMonth="20260320",
        multiplier="20" if symbol == "NQ" else "50",
    )
    if symbol == "VIX":
        c.conId, c.secType, c.exchange = 13455763, "IND", "CBOE"
    return NS(
        contract=c,
        realExpirationDate="20260320",
        contractMonth="202603",
        minTick=0.1 if symbol == "RTY" else 0.25,
    )


class Event:
    def __iadd__(self, callback):
        self.emit = callback
        return self


def packet(symbol, second=0.7):
    source = at(second).replace(microsecond=0)
    tick = NS(
        time=source,
        price=PRICE[symbol],
        size=1,
        tickType=1,
        tickAttribLast=NS(unreported=False, pastLimit=False),
    )
    return NS(
        contract=details(symbol).contract,
        marketDataType=1,
        halted=0,
        time=at(second),
        lastTimestamp=source,
        ticks=[NS(tickType=4, price=PRICE[symbol])],
        tickByTicks=[tick],
        updateEvent=Event(),
    )


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(recorder, "_now", return_value=START))
        self.stream = recorder._Seconds(START)

    def test_paper_options(self):
        valid = recorder.Settings("202603", Path("unused.csv"))
        for bad in (
            dict(month="202611"),
            dict(month="20260320"),
            dict(port=7496),
            dict(port=4001),
            dict(client_id=0),
            dict(client_id=2**31),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace(valid, **bad)

    def test_contract_checks(self):
        for symbol in PRICE:
            match = details(symbol)
            self.assertIs(recorder._contract([match], symbol, "202603")[0], match.contract)
            for bad in ([], [match, match]):
                with self.assertRaises(FeedError):
                    recorder._contract(bad, symbol, "202603")
        for key, value in (
            ("symbol", "MES"),
            ("tradingClass", "MES"),
            ("conId", -2),
            ("lastTradeDateOrContractMonth", "202606"),
            ("exchange", "SMART"),
            ("currency", "EUR"),
            ("multiplier", "5"),
            ("secType", "CONTFUT"),
        ):
            bad = details("ES")
            setattr(bad.contract, key, value)
            with self.subTest(key=key), self.assertRaises(FeedError):
                recorder._contract([bad], "ES", "202603")
        for key, value in (
            ("minTick", 0.1),
            ("contractMonth", "202606"),
            ("realExpirationDate", "20260340"),
        ):
            bad = details("NQ")
            setattr(bad, key, value)
            with self.assertRaises(FeedError):
                recorder._contract([bad], "NQ", "202603")
        with (
            patch.object(recorder, "_now", return_value=START.replace(month=3, day=20)),
            self.assertRaises(FeedError),
        ):
            recorder._contract([details("ES")], "ES", "202603")
        wrong = details("VIX")
        wrong.contract.secType = "FUT"
        with self.assertRaises(FeedError):
            recorder._contract([wrong], "VIX", "202603")

    def test_last_trade_in_completed_second_and_timer_race(self):
        self.stream.update(packet("ES", 0.1))
        self.stream.update(packet("NQ", 0.2))
        self.assertIsNone(self.stream.close(at(0.9)))
        later = packet("ES", 0.999999)
        later.tickByTicks[0].price = 6022.5
        self.stream.update(later)
        self.stream.update(packet("ES", 1.0))
        self.stream.update(packet("VIX", 1.001))
        self.assertEqual(self.stream.close(at(1.01)), "2026-01-20T01:02:04Z,6022.50,21321.75,,\n")
        self.assertIsNone(self.stream.close(at(1.02)))
        self.stream.update(packet("NQ", 1.05))
        self.assertEqual(self.stream.close(at(2)), "2026-01-20T01:02:05Z,6021.25,21321.75,,17.89\n")
        self.assertIsNone(self.stream.close(at(3)))

    def test_skip_late_or_unpaired_seconds(self):
        self.stream.update(packet("ES"))
        self.stream.update(packet("NQ"))
        self.assertIsNone(self.stream.close(at(2)))
        self.stream.update(packet("ES", 2.05))
        self.stream.update(packet("NQ", 3.05))
        self.assertIsNone(self.stream.close(at(3.5)))
        self.assertIsNone(self.stream.close(at(4)))
        with self.assertRaisesRegex(FeedError, "backwards"):
            self.stream.update(packet("ES", 3.99))
        with self.assertRaisesRegex(FeedError, "backwards"):
            self.stream.close(at(3.9))

    def test_optional_expiry_and_nontrade_packets(self):
        self.stream.update(packet("RTY"))
        self.stream.update(packet("VIX"))
        for s, expected in ((1, "2000.1,17.89"), (6, ",17.89"), (31, ",")):
            for symbol in ("ES", "NQ"):
                self.stream.update(packet(symbol, s - 0.2))
            quote = packet("VIX", s - 0.1)
            quote.ticks[0].tickType = 1
            self.stream.update(quote)
            self.assertTrue(self.stream.close(at(s)).endswith(f",{expected}\n"))
        unreported = packet("ES", 31.4)
        unreported.tickByTicks[0].tickAttribLast.unreported = True
        self.stream.update(unreported)
        self.stream.update(packet("NQ", 31.5))
        self.assertIsNone(self.stream.close(at(32)))

    def test_stale_unverified_or_bad_data(self):
        for mode, halt in ((2, 0), (3, 0), (4, 0), (1, 1), (1, 2)):
            event = packet("ES")
            event.marketDataType, event.halted = mode, halt
            with self.assertRaises(FeedError):
                self.stream.update(event)
        for field, value in (
            ("price", 6021.11),
            ("price", float("inf")),
            ("price", 0),
            ("size", 0),
            ("size", 0.5),
            ("time", at(-5)),
            ("time", at(3)),
            ("time", None),
            ("time", START.replace(tzinfo=None)),
        ):
            event = packet("NQ")
            setattr(event.tickByTicks[0], field, value)
            with self.subTest(field=field, value=value), self.assertRaises(FeedError):
                self.stream.update(event)
        event = packet("NQ")
        event.tickByTicks[0].time = event.time
        with self.assertRaisesRegex(FeedError, "Missing"):
            self.stream.update(event)

    def test_no_preverification_ticks_and_no_stale_trade_at_publication(self):
        p = packet("ES")
        p.marketDataType = None
        self.stream.update(p)
        self.stream.update(packet("NQ"))
        self.assertIsNone(self.stream.close(at(1)))
        stale = packet("ES", 1.9)
        stale.tickByTicks[0].time = at(-1)
        self.stream.update(stale)
        self.stream.update(packet("NQ", 1.9))
        self.assertIsNone(self.stream.close(at(2.01)))


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(redirect_stderr(io.StringIO()))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "watch.csv"
        self.settings = recorder.Settings("202603", self.path)
        self.time = START
        self.enterContext(patch.object(recorder, "_now", lambda: self.time))
        self.enterContext(patch.object(recorder.asyncio, "sleep", self.sleep))
        self.tickers = {}
        self.config = NS(readOnlyApi=True, HasField=lambda name: name == "readOnlyApi")
        self.ib = NS(
            connectAsync=AsyncMock(),
            managedAccounts=Mock(return_value=["DU0001"]),
            reqConfigAsync=AsyncMock(return_value=NS(api=NS(settings=self.config))),
            reqCurrentTimeAsync=AsyncMock(return_value=START),
            reqContractDetailsAsync=AsyncMock(side_effect=lambda q: [details(q.symbol)]),
            reqMarketDataType=Mock(),
            reqMktData=Mock(side_effect=self.subscribe),
            reqTickByTickData=Mock(side_effect=lambda c, *a, **kw: self.tickers[c.symbol]),
            errorEvent=Event(),
            disconnectedEvent=Event(),
            disconnect=Mock(),
        )
        self.api = NS(
            IB=Mock(return_value=self.ib),
            StartupFetchNONE=object(),
            Future=NS,
            Index=lambda symbol, *_: NS(symbol=symbol),
        )
        self.before = []

    def subscribe(self, contract):
        self.tickers[contract.symbol] = packet(contract.symbol)
        return self.tickers[contract.symbol]

    async def sleep(self, delay):
        self.before.append(self.path.read_text())
        self.time += timedelta(seconds=delay)
        if len(self.before) == 1:
            for ticker in self.tickers.values():
                ticker.updateEvent.emit(ticker)
        else:
            self.ib.disconnectedEvent.emit()

    async def test_full_paper_record_and_disconnect(self):
        with self.assertRaisesRegex(FeedError, "disconnected"):
            await recorder.capture(replace(self.settings, rty=True, vix=True), self.api)
        self.ib.connectAsync.assert_awaited_once_with(
            "127.0.0.1",
            7497,
            clientId=75,
            timeout=10,
            readonly=True,
            fetchFields=self.api.StartupFetchNONE,
        )
        self.ib.reqMarketDataType.assert_called_once_with(1)
        self.assertEqual(
            [c.args[0].symbol for c in self.ib.reqTickByTickData.call_args_list],
            ["ES", "NQ", "RTY"],
        )
        self.assertTrue(
            all(
                c.args[1] == "Last" and c.kwargs["numberOfTicks"] == 0
                for c in self.ib.reqTickByTickData.call_args_list
            )
        )
        header = "timestamp,es,nq,rty,vix\n"
        expected = header + "2026-01-20T01:02:04Z,6021.25,21321.75,2000.1,17.89\n"
        self.assertEqual(self.before, [header, expected])
        self.assertEqual(self.path.read_text(), expected)
        self.ib.disconnect.assert_called_once()
        with self.assertRaises(FileExistsError):
            await recorder.capture(self.settings, self.api)
        self.api.IB.assert_called_once()

    async def test_paper_readonly_clock_and_shared_ticker_required(self):
        async def reject(pattern):
            with self.assertRaisesRegex(FeedError, pattern):
                await recorder.capture(self.settings, self.api)
            self.assertFalse(self.path.exists())

        self.ib.managedAccounts.return_value = ["DU123", "U456"]
        await reject("DU")
        self.ib.managedAccounts.return_value = ["DU123"]
        self.config.readOnlyApi = False
        await reject("Read-Only")
        self.config.readOnlyApi = True
        self.ib.reqCurrentTimeAsync.return_value = at(-10)
        await reject("clock")
        self.ib.reqCurrentTimeAsync.return_value = START
        self.ib.reqTickByTickData = Mock(return_value=packet("ES"))
        await reject("verify")

    async def test_frozen_error_before_publication(self):
        async def freeze(delay):
            self.time += timedelta(seconds=delay)
            for ticker in self.tickers.values():
                ticker.updateEvent.emit(ticker)
            ticker.marketDataType = 2
            ticker.updateEvent.emit(ticker)

        with (
            patch.object(recorder.asyncio, "sleep", freeze),
            self.assertRaisesRegex(FeedError, "frozen"),
        ):
            await recorder.capture(self.settings, self.api)
        self.assertEqual(self.path.read_text(), recorder.HEADER + "\n")
        self.ib.disconnect.assert_called_once()

    async def test_broker_error_stops_before_new_file(self):
        async def problem(_):
            self.ib.errorEvent.emit(3, 10167, "delayed", None)
            return []

        self.ib.reqContractDetailsAsync.side_effect = problem
        with self.assertRaisesRegex(FeedError, "10167"):
            await recorder.capture(self.settings, self.api)
        self.assertFalse(self.path.exists())
        self.ib.disconnect.assert_called_once()

    @unittest.skipUnless(find_spec("ib_async"), "requires the IBKR extra")
    async def test_pinned_wrapper_decodes_last_without_a_socket(self):
        import ib_async as api

        if api.__version__ != "3.1.0":
            self.skipTest("Requires the pinned IBKR extra.")
        ib = api.IB()
        ib.client.reqMktData = Mock()
        ib.client.reqTickByTickData = Mock()
        ib.client.getReqId = Mock(side_effect=range(1, 5))
        stream = recorder._Seconds(START)
        ib.wrapper.tcpDataArrived()
        ib.wrapper.lastTime = at(0.9)
        for key, symbol in ((1, "ES"), (3, "NQ")):
            contract = api.Future(symbol, "20260320", "CME", conId=key)
            ticker = ib.reqMktData(contract)
            self.assertIs(ticker, ib.reqTickByTickData(contract, "Last"))
            ticker.updateEvent += stream.update
            ib.wrapper.marketDataType(key, 1)
            ib.wrapper.tickByTickAllLast(
                key + 1,
                1,
                int(START.timestamp()),
                PRICE[symbol],
                2,
                api.TickAttribLast(),
                "CME",
                "",
            )
        ib.wrapper.tcpDataProcessed()
        self.assertEqual(stream.close(at(1)), "2026-01-20T01:02:04Z,6021.25,21321.75,,\n")
