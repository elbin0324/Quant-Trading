"""Offline checks for SPY historical bars, monitoring and IBKR data safeguards."""

import asyncio
import io
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from quant import spy_ibkr as spy
from quant.ibkr import FeedError

MINUTE = timedelta(minutes=1)
START = datetime(2026, 11, 25, 14, 30, tzinfo=UTC)
AFTER_THANKSGIVING = datetime(2026, 11, 27, 14, 30, tzinfo=UTC)
CLOSE = AFTER_THANKSGIVING + 210 * MINUTE
HEADER = "timestamp,open,high,low,close,volume"


def bar(stamp, **kwargs):
    fields = {
        "date": stamp,
        "open": Decimal("602.30"),
        "high": Decimal("602.50"),
        "low": Decimal("602.05"),
        "close": Decimal("602.3125"),
        "volume": Decimal("12034"),
    }
    return NS(**(fields | kwargs))


def details():
    return NS(
        contract=NS(
            symbol="SPY",
            localSymbol="SPY",
            secType="STK",
            conId=756733,
            currency="USD",
            exchange="SMART",
            primaryExchange="ARCA",
        )
    )


def config(read_only=True, lots=False, missing=None):
    settings = NS(
        readOnlyApi=read_only,
        sendMarketDataInLotsForUsStocks=lots,
        HasField=lambda field: field != missing,
    )
    return NS(api=NS(settings=settings))


class ValidationTests(unittest.TestCase):
    def test_invalid_options(self):
        settings = spy.Settings(Path("spy.csv"))
        for invalid in (
            {"days": 0},
            {"days": 2521},
            {"port": 4001},
            {"port": 7496},
            {"client_id": 0},
            {"client_id": -1},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replace(settings, **invalid)

    def test_exact_spy_contract(self):
        match = details()
        self.assertIs(spy._contract([match]), match.contract)
        for matches in ([], [match, match]):
            with self.assertRaises(FeedError):
                spy._contract(matches)
        for key, val in (
            ("symbol", "SPX"),
            ("primaryExchange", "NYSE"),
            ("exchange", "ARCA"),
            ("secType", "IND"),
            ("currency", "CAD"),
            ("conId", 318),
            ("localSymbol", "SPY2"),
        ):
            wrong = details()
            setattr(wrong.contract, key, val)
            with self.subTest(key=key), self.assertRaises(FeedError):
                spy._contract([wrong])

    def test_verify_read_only_and_share_units(self):
        spy._verify_config(config())
        for invalid in (
            None,
            config(False),
            config(lots=True),
            config(missing="readOnlyApi"),
            config(missing="sendMarketDataInLotsForUsStocks"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(FeedError):
                spy._verify_config(invalid)

    def test_sorted_complete_deduplicated_bars(self):
        end = START + 2 * MINUTE
        raw = [bar(START + MINUTE), bar(START), bar(START), bar(end, volume=0)]
        rows = spy._rows(raw, [(START, end)])
        self.assertEqual(list(rows), [START, START + MINUTE])
        self.assertEqual(rows[START], "2026-11-25 09:30:00,602.30,602.50,602.05,602.3125,12034\n")
        summer = datetime(2026, 7, 6, 13, 30, tzinfo=UTC)
        self.assertTrue(spy._line(summer, bar(summer)).startswith("2026-07-06 09:30:00,"))

    def test_duplicate_conflicts_and_gaps(self):
        end = START + 2 * MINUTE
        for raw, error in (
            ([bar(START), bar(START, volume=1)], "duplicate"),
            ([bar(START + MINUTE)], "Missing"),
            ([bar(START.replace(second=1))], "Unexpected"),
            ([bar(START.replace(tzinfo=None))], "timezone"),
            ([bar(end + MINUTE)], "Unexpected"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(FeedError, error):
                spy._rows(raw, [(START, end)])
        saved = spy._rows([bar(START)], [(START, START + MINUTE)])
        with self.assertRaisesRegex(FeedError, "revised"):
            spy._rows([bar(START, volume=5)], [(START + MINUTE, end)], saved)
        with self.assertRaisesRegex(FeedError, "outside"):
            spy._rows(
                [bar(START), bar(START + MINUTE), bar(AFTER_THANKSGIVING)],
                [(START, START + MINUTE), (AFTER_THANKSGIVING, AFTER_THANKSGIVING + MINUTE)],
            )

    def test_ohlc_and_share_counts(self):
        for bad in (
            {"volume": 0},
            {"volume": 0.3},
            {"volume": -1},
            {"close": 0},
            {"open": "NaN"},
            {"high": "Infinity"},
            {"volume": None},
            {"high": 1},
            {"low": 700},
            {"close": 603},
        ):
            with self.subTest(bad=bad), self.assertRaises(FeedError):
                spy._line(START, bar(START, **bad))

    @unittest.skipUnless(find_spec("exchange_calendars"), "requires the research extra")
    def test_nyse_sessions_include_early_closes_and_exclude_holidays(self):
        import exchange_calendars as xcals

        schedule = xcals.get_calendar("XNYS").schedule
        settings = spy.Settings(Path("unused"), follow=True)
        prior, active = spy._sessions(schedule, settings, CLOSE - MINUTE)
        self.assertEqual(len(prior), 30)
        self.assertEqual(prior[-1], (START, START + 390 * MINUTE))
        self.assertEqual(active, (AFTER_THANKSGIVING, CLOSE))
        for now in (START + timedelta(days=1), CLOSE, CLOSE + timedelta(days=1)):
            with self.assertRaisesRegex(FeedError, "open NYSE"):
                spy._sessions(schedule, settings, now)
        after, _ = spy._sessions(
            schedule, replace(settings, follow=False), CLOSE + timedelta(seconds=10)
        )
        self.assertEqual(after[-1], active)

    @unittest.skipUnless(find_spec("exchange_calendars"), "requires the research extra")
    def test_thirty_synthetic_sessions_feed_the_spy_monitor(self):
        import exchange_calendars as xcals

        from quant.sp_setup import context, read_bars

        with TemporaryDirectory() as folder:
            path = Path(folder) / "spy.csv"
            windows, _ = spy._sessions(
                xcals.get_calendar("XNYS").schedule,
                spy.Settings(path),
                CLOSE + timedelta(minutes=1),
            )
            raw = (
                bar(begin + i * MINUTE)
                for begin, end in windows
                for i in range((end - begin) // MINUTE)
            )
            path.write_text(HEADER + "\n" + "".join(spy._rows(raw, windows).values()))
            sessions, audit = read_bars(path, end="2026-11-27", live=True)
        self.assertGreaterEqual(len(sessions), 20)
        self.assertFalse(audit["incomplete"])
        self.assertEqual(audit["invalid_rows"], 0)
        self.assertIsNotNone(context(list(sessions.values())))


class Event:
    def __iadd__(self, callback):
        self.emit = callback
        return self


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(redirect_stderr(io.StringIO()))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "bars.csv"
        self.settings = spy.Settings(self.path, days=1, follow=True)
        self.now = CLOSE - timedelta(seconds=40)
        self.enterContext(patch.object(spy, "_now", lambda: self.now))
        self.enterContext(patch.object(spy.asyncio, "sleep", self.sleep))
        self.prior = [(START, START + 3 * MINUTE)]
        self.active = (CLOSE - 3 * MINUTE, CLOSE)
        self.plan = self.enterContext(
            patch.object(spy, "_sessions", return_value=(self.prior, self.active))
        )
        self.ticker = NS(marketDataType=1, halted=0, lastTimestamp=self.now, updateEvent=Event())
        self.ib = NS(
            disconnectedEvent=Event(),
            errorEvent=Event(),
            connectAsync=AsyncMock(),
            managedAccounts=Mock(return_value=["DU1234"]),
            reqConfigAsync=AsyncMock(return_value=config()),
            reqCurrentTimeAsync=AsyncMock(side_effect=lambda: self.now),
            reqContractDetailsAsync=AsyncMock(return_value=[details()]),
            reqMarketDataType=Mock(),
            reqMktData=Mock(side_effect=self.subscribe),
            reqHistoricalDataAsync=AsyncMock(side_effect=self.history),
            disconnect=Mock(),
        )
        self.api = NS(IB=Mock(return_value=self.ib), Stock=Mock(), StartupFetchNONE=object())
        self.before_update = []

    def subscribe(self, contract):
        asyncio.get_running_loop().call_soon(lambda: self.ticker.updateEvent.emit(self.ticker))
        return self.ticker

    async def sleep(self, delay):
        self.before_update.append(self.path.read_text())
        self.now += timedelta(seconds=delay)
        self.ticker.lastTimestamp = min(self.now, CLOSE - timedelta(seconds=1))
        self.ticker.updateEvent.emit(self.ticker)

    def history(self, contract, **kwargs):
        end = kwargs["endDateTime"]
        if end == self.prior[-1][1]:
            start = START
        else:
            start = end - timedelta(seconds=int(kwargs["durationStr"].split()[0]))
        raw = [bar(start + i * MINUTE) for i in range((end - start) // MINUTE)]
        return [*reversed(raw), raw[0], bar(end, volume=None)]

    async def run_capture(self):
        await spy.capture(self.settings, self.api, None)

    async def test_follow_writes_final_minute_at_early_close(self):
        await self.run_capture()
        self.ib.connectAsync.assert_awaited_once_with(
            "127.0.0.1",
            7497,
            clientId=72,
            timeout=10,
            readonly=True,
            fetchFields=self.api.StartupFetchNONE,
        )
        self.api.Stock.assert_called_once_with("SPY", "SMART", "USD", primaryExchange="ARCA")
        self.ib.reqMarketDataType.assert_called_once_with(1)
        calls = self.ib.reqHistoricalDataAsync.await_args_list
        self.assertEqual([c.kwargs["durationStr"] for c in calls], ["1 D", "120 S", "60 S"])
        for call in calls:
            self.assertEqual(call.kwargs["whatToShow"], "TRADES")
            self.assertEqual(call.kwargs["barSizeSetting"], "1 min")
            self.assertTrue(call.kwargs["useRTH"])
            self.assertFalse(call.kwargs["keepUpToDate"])
            self.assertEqual(call.kwargs["formatDate"], 2)
        lines = self.path.read_text().splitlines()
        self.assertEqual(lines[0], HEADER)
        self.assertEqual(len(lines), 7)
        self.assertEqual(lines[1:], sorted(set(lines[1:])))
        self.assertEqual(self.before_update[0].splitlines(), lines[:-1])
        self.assertTrue(lines[-1].startswith("2026-11-27 12:59:00,"))
        self.assertEqual(self.now, CLOSE + timedelta(seconds=10))
        self.ib.disconnect.assert_called_once()

    async def test_history_only_never_needs_a_live_stream(self):
        self.settings = replace(self.settings, follow=False, port=4002)
        self.plan.return_value = self.prior, None
        await self.run_capture()
        self.assertEqual(len(self.path.read_text().splitlines()), 4)
        self.ib.reqMktData.assert_not_called()
        self.ib.disconnect.assert_called_once()

    async def test_no_publication_on_missing_history(self):
        self.ib.reqHistoricalDataAsync.side_effect = lambda *_a, **_kw: []
        with self.assertRaisesRegex(FeedError, "Missing"):
            await self.run_capture()
        self.assertFalse(self.path.exists())
        self.ib.disconnect.assert_called_once()

    async def test_exclusive_path_and_paper_gate(self):
        self.ib.managedAccounts.return_value = ["DU123", "U999"]
        with self.assertRaisesRegex(FeedError, "DU"):
            await self.run_capture()
        self.ib.reqConfigAsync.assert_not_called()
        self.ib.reqHistoricalDataAsync.assert_not_called()
        self.path.write_text("old")
        with self.assertRaises(FileExistsError):
            await self.run_capture()
        self.assertEqual(self.path.read_text(), "old")
        self.assertEqual(self.ib.connectAsync.await_count, 1)

    async def test_clock_mismatch_aborts(self):
        self.ib.reqCurrentTimeAsync.side_effect = lambda: self.now - MINUTE
        with self.assertRaisesRegex(FeedError, "clock"):
            await self.run_capture()
        self.assertFalse(self.path.exists())

    async def test_reject_delayed_frozen_and_halted(self):
        for mode, halt in ((2, 0), (3, 0), (4, 0), (1, 1)):
            self.ticker.marketDataType, self.ticker.halted = mode, halt
            with self.subTest(mode=mode), self.assertRaisesRegex(FeedError, "frozen|halted"):
                await self.run_capture()
        self.ib.reqHistoricalDataAsync.assert_not_called()
        self.assertFalse(self.path.exists())

    async def test_error_event_cancels_an_outstanding_request(self):
        async def fault(*_args, **_kwargs):
            self.ib.errorEvent.emit(12, 10167, "delayed", None)
            await asyncio.Future()

        self.ib.reqHistoricalDataAsync.side_effect = fault
        with self.assertRaisesRegex(FeedError, "10167"):
            await asyncio.wait_for(self.run_capture(), timeout=1)
        self.assertFalse(self.path.exists())
        self.ib.disconnect.assert_called_once()

    async def test_stale_trade_stops_before_next_write(self):
        async def stale(delay):
            self.now += timedelta(seconds=delay)

        with patch.object(spy.asyncio, "sleep", stale), self.assertRaisesRegex(FeedError, "stale"):
            await self.run_capture()
        self.assertEqual(len(self.path.read_text().splitlines()), 6)
        self.ib.disconnect.assert_called_once()

    async def test_disconnect_while_waiting_for_bar(self):
        async def disconnect(delay):
            self.ib.disconnectedEvent.emit()

        with (
            patch.object(spy.asyncio, "sleep", disconnect),
            self.assertRaisesRegex(FeedError, "disconnected"),
        ):
            await self.run_capture()
        self.assertEqual(len(self.path.read_text().splitlines()), 6)
        self.ib.disconnect.assert_called_once()

    @unittest.skipUnless(find_spec("ib_async"), "requires the IBKR extra")
    async def test_real_library_parses_ib_epoch_bars_without_a_socket(self):
        import ib_async as api

        if api.__version__ != "3.1.0":
            self.skipTest("Requires the pinned IBKR extra.")
        from ib_async._pb.ConfigResponse_pb2 import ConfigResponse

        ib = api.IB()
        ib.connectAsync = AsyncMock()
        ib.managedAccounts = self.ib.managedAccounts
        settings = ConfigResponse()
        settings.api.settings.readOnlyApi = True
        settings.api.settings.sendMarketDataInLotsForUsStocks = False
        ib.reqConfigAsync = AsyncMock(return_value=settings)
        ib.reqCurrentTimeAsync = self.ib.reqCurrentTimeAsync
        ib.reqContractDetailsAsync = self.ib.reqContractDetailsAsync
        ib.client.reqMarketDataType = Mock()
        ib.client.getReqId = Mock(return_value=41)

        def respond(req_id, *_args):
            for i in range(3):
                stamp = str(int((START + i * MINUTE).timestamp()))
                ib.wrapper.historicalData(req_id, api.BarData(**vars(bar(stamp))))
            ib.wrapper.historicalDataEnd(req_id, "", "")

        ib.client.reqHistoricalData = Mock(side_effect=respond)
        self.plan.return_value = self.prior, None
        with patch.object(api, "IB", return_value=ib):
            await spy.capture(replace(self.settings, follow=False), api, None)
        self.assertIn("2026-11-25 09:32:00", self.path.read_text())
