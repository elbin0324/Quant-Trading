"""Offline option discovery, quote handling and snapshot coverage tests."""

import asyncio
import csv
import io
import json
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from quant import spy_options_ibkr as opt
from quant.ibkr import FeedError

NOW = datetime(2026, 11, 25, 16, 0, tzinfo=UTC)
EXPIRY = date(2026, 11, 27)


class Event:
    def __iadd__(self, callback):
        self.emit = callback
        return self


def option(cid=1, right="C", strike=602, expiry=EXPIRY):
    return NS(
        conId=cid,
        secType="OPT",
        symbol="SPY",
        currency="USD",
        right=right,
        strike=strike,
        tradingClass="SPY",
        exchange="SMART",
        multiplier="100",
        localSymbol=f"SPY   {expiry:%y%m%d}{right}{int(strike * 1000):08d}",
        lastTradeDateOrContractMonth=expiry.strftime("%Y%m%d"),
    )


def ticker():
    return NS(
        updateEvent=Event(),
        marketDataType=1,
        halted=0,
        time=NOW,
        callOpenInterest=0,
        putOpenInterest=315.0,
        modelGreeks=NS(impliedVol=0.20, gamma=0.012, undPrice=602.14),
    )


def config(path):
    return opt.Settings(path, (EXPIRY,), Decimal("602"), Decimal("604.50"))


class OptionTests(unittest.TestCase):
    def setUp(self):
        self.settings = config(Path("sample.csv"))

    def test_limits_and_port(self):
        for args in (
            {"expiries": ()},
            {"expiries": (EXPIRY, EXPIRY)},
            {"strike_min": Decimal("NaN")},
            {"strike_max": 600},
            {"strike_min": 0},
            {"batch_size": 21},
            {"max_days": 31},
            {"port": 7496},
            {"port": 4001},
            {"client_id": 0},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                replace(self.settings, **args)
        for outside in (NOW.date() - timedelta(days=1), NOW.date() + timedelta(days=31)):
            with self.assertRaisesRegex(ValueError, "calendar-day"):
                opt._window(None, replace(self.settings, expiries=(outside,)), NOW)

    @unittest.skipUnless(find_spec("exchange_calendars"), "requires the research extra")
    def test_regular_hours_and_zero_dte(self):
        import exchange_calendars as xcals

        schedule = xcals.get_calendar("XNYS").schedule
        short_day = NOW + timedelta(days=2)
        end = opt._window(schedule, replace(self.settings, max_days=0), short_day)
        self.assertEqual(end, short_day.replace(hour=18))
        with self.assertRaisesRegex(FeedError, "core trading"):
            opt._window(schedule, self.settings, end)

    def test_only_standard_qualified_contracts(self):
        strikes = {Decimal(602), Decimal(603)}

        def check(c, under_id=756733):
            return opt._listing(NS(contract=c, underConId=under_id), EXPIRY, self.settings, strikes)

        self.assertEqual(check(option()), (EXPIRY, Decimal(602), "C"))
        self.assertIsNone(check(option(), 2))
        self.assertIsNone(check(option(strike=604)))
        for field, wrong in (
            ("symbol", "SPX"),
            ("tradingClass", "SPY1"),
            ("multiplier", "10"),
            ("exchange", "CBOE"),
            ("right", "B"),
            ("currency", "CAD"),
            ("conId", 0),
            ("secType", "FOP"),
            ("lastTradeDateOrContractMonth", "20261130"),
            ("localSymbol", "2SPY  261127C00602000"),
        ):
            altered = option()
            setattr(altered, field, wrong)
            with self.subTest(field=field):
                self.assertIsNone(check(altered))

    def test_model_age_independent_of_unrelated_updates(self):
        reading = opt._Reading(option())
        data = ticker()
        reading.update(data)
        data.time += timedelta(seconds=61)
        reading.update(data)
        fields, audit = reading.values(data.time, set())
        self.assertEqual(fields, ("0", "", ""))
        self.assertIn("stale_model", audit["flags"])
        self.assertEqual(audit["model_received"], opt._iso(NOW))
        data.modelGreeks = NS(impliedVol=0.20, gamma=0, undPrice=602.15)
        reading.update(data)
        self.assertEqual(reading.values(data.time, set())[0], ("0", "0.2", "0"))

    def test_invalid_values_are_blank(self):
        for oi in (None, -1, 1.5, float("inf"), float("nan")):
            reading = opt._Reading(option())
            data = ticker()
            data.callOpenInterest = oi
            data.modelGreeks = NS(impliedVol=-1, gamma=-2, undPrice=None)
            reading.update(data)
            fields, audit = reading.values(NOW, set())
            self.assertEqual(fields, ("", "", ""))
            self.assertIn("missing_open_interest", audit["flags"])

    def test_unverified_prices_never_exported(self):
        for mode, halted, errors in (
            (None, 0, set()),
            (2, 0, set()),
            (3, 0, set()),
            (4, 0, set()),
            (1, 1, set()),
            (1, 0, {354}),
        ):
            reading = opt._Reading(option())
            data = ticker()
            data.marketDataType, data.halted = mode, halted
            reading.update(data)
            fields, audit = reading.values(NOW, errors)
            self.assertEqual(fields, ("", "", ""))
            self.assertTrue(audit["flags"])


class SnapshotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "chain.csv"
        self.enterContext(redirect_stderr(io.StringIO()))
        self.settings = replace(config(self.path), batch_size=2)
        self.now = NOW
        self.enterContext(patch.object(opt.spy, "_now", lambda: self.now))
        self.window = self.enterContext(
            patch.object(opt, "_window", return_value=NOW + timedelta(hours=1))
        )
        self.enterContext(patch.object(opt, "_pause", self.pause))
        self.underlying = NS(
            conId=756733,
            symbol="SPY",
            localSymbol="SPY",
            secType="STK",
            exchange="SMART",
            primaryExchange="ARCA",
            currency="USD",
        )
        self.spot = NS(
            last=602.17, lastTimestamp=NOW, marketDataType=1, halted=0, updateEvent=Event()
        )
        self.chain = NS(
            exchange="SMART",
            tradingClass="SPY",
            multiplier="100",
            underlyingConId=756733,
            expirations=["20261127"],
            strikes=[602, 603, 604],
        )
        self.options = [option(1), option(2, "P"), option(3, "C", 603), option(4, "P", 603)]
        self.quotes = {c.conId: ticker() for c in self.options}
        self.subscribed = set()
        self.max_subscribed = 0
        self.starts = []
        settings = NS(readOnlyApi=True, HasField=lambda field: field == "readOnlyApi")
        self.ib = NS(
            connectAsync=AsyncMock(),
            disconnectedEvent=Event(),
            errorEvent=Event(),
            managedAccounts=Mock(return_value=["DU555"]),
            reqConfigAsync=AsyncMock(return_value=NS(api=NS(settings=settings))),
            reqCurrentTimeAsync=AsyncMock(return_value=NOW),
            reqMarketDataType=Mock(),
            reqMktData=Mock(side_effect=self.subscribe),
            reqContractDetailsAsync=AsyncMock(side_effect=self.details),
            reqSecDefOptParamsAsync=AsyncMock(return_value=[self.chain]),
            cancelMktData=Mock(side_effect=lambda c: self.subscribed.remove(c.conId)),
            disconnect=Mock(),
        )
        self.api = NS(
            IB=Mock(return_value=self.ib),
            StartupFetchNONE=object(),
            Stock=Mock(return_value=self.underlying),
            Option=Mock(side_effect=NS),
        )

    async def pause(self, feed, seconds):
        self.now += timedelta(seconds=seconds)
        self.spot.lastTimestamp = self.now
        await feed.wait(asyncio.sleep(0))

    def details(self, query):
        if query is self.underlying:
            return [NS(contract=query)]
        return [NS(contract=c, underConId=756733) for c in self.options]

    def subscribe(self, contract, **kwargs):
        if contract is self.underlying:
            data = self.spot
        else:
            self.subscribed.add(contract.conId)
            self.max_subscribed = max(self.max_subscribed, len(self.subscribed))
            self.starts.append(self.now)
            data = self.quotes[contract.conId]
            data.time = self.now
        asyncio.get_running_loop().call_soon(lambda: data.updateEvent.emit(data))
        return data

    async def take(self):
        return await opt.capture(self.settings, self.api, None)

    def rows(self):
        with self.path.open() as stream:
            return list(csv.DictReader(stream))

    async def test_live_fields_batches_and_consistent_publication(self):
        report = await self.take()
        self.ib.connectAsync.assert_awaited_once_with(
            "127.0.0.1",
            7497,
            clientId=73,
            timeout=10,
            readonly=True,
            fetchFields=self.api.StartupFetchNONE,
        )
        self.ib.reqSecDefOptParamsAsync.assert_awaited_once_with("SPY", "", "STK", 756733)
        self.assertEqual(
            self.api.Option.call_args.kwargs["lastTradeDateOrContractMonth"], "20261127"
        )
        for call in self.ib.reqMktData.call_args_list[1:]:
            self.assertEqual(
                call.kwargs,
                {"genericTickList": "101", "snapshot": False, "regulatorySnapshot": False},
            )
        self.assertTrue(
            all((b - a).total_seconds() >= 0.1 for a, b in zip(self.starts, self.starts[1:]))
        )
        self.assertEqual(self.max_subscribed, 2)
        self.assertFalse(self.subscribed)
        self.ib.disconnect.assert_called_once()
        rows = self.rows()
        self.assertEqual(
            list(rows[0]), "asof,expiry,right,strike,open_interest,iv,gamma,spot".split(",")
        )
        self.assertEqual(len(rows), 4)
        self.assertEqual({r["asof"] for r in rows}, {opt._iso(self.now)})
        self.assertEqual({r["spot"] for r in rows}, {"602.17"})
        self.assertEqual([r["open_interest"] for r in rows], ["0", "315", "0", "315"])
        self.assertEqual([rows[0]["iv"], rows[0]["gamma"]], ["0.2", "0.012"])
        self.assertEqual(json.loads(self.path.with_suffix(".audit.json").read_text()), report)
        self.assertEqual(report["status"], "all_selected_fields_received")
        self.assertIsNone(report["open_interest_effective_date"])
        self.assertEqual(report["contracts"][0]["model_underlying_price"], "602.14")

    async def test_partial_coverage_and_absent_counterpart(self):
        self.options.pop()
        self.quotes[2].marketDataType = 3
        self.quotes[1].modelGreeks = None
        report = await self.take()
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["contracts_with_data"], {"open_interest": 2, "iv": 1, "gamma": 1})
        self.assertEqual(
            report["missing_counterparts"],
            [{"expiry": "2026-11-27", "right": "P", "strike": "603"}],
        )
        self.assertEqual(self.rows()[1]["open_interest"], "")
        self.assertEqual(self.rows()[0]["gamma"], "")

    async def test_option_permission_failure_is_reported_per_contract(self):
        def denied(contract, **kwargs):
            if contract.conId == 2:
                self.ib.errorEvent.emit(25, 354, "subscription unavailable", contract)
            return self.subscribe(contract, **kwargs)

        self.ib.reqMktData.side_effect = denied
        report = await self.take()
        self.assertEqual(report["contracts"][1]["ibkr_errors"], [354])
        self.assertEqual(self.rows()[1]["open_interest"], "")
        self.assertEqual(self.rows()[3]["open_interest"], "315")

    async def test_no_open_interest_data(self):
        for data in self.quotes.values():
            data.callOpenInterest = data.putOpenInterest = None
        report = await self.take()
        self.assertEqual(report["status"], "no_open_interest_data")
        self.assertTrue(all(row["open_interest"] == "" for row in self.rows()))

    async def test_existing_audit_refuses_connection(self):
        self.settings.audit.write_text("preserve")
        with self.assertRaises(FileExistsError):
            await self.take()
        self.api.IB.assert_not_called()
        self.assertEqual(self.settings.audit.read_text(), "preserve")

    async def test_ambiguous_or_unlisted_options_abort(self):
        self.chain.expirations = []
        with self.assertRaisesRegex(FeedError, "did not list"):
            await self.take()
        self.chain.expirations = ["20261127"]
        self.options.append(option(9))
        with self.assertRaisesRegex(FeedError, "Conflicting"):
            await self.take()
        self.assertFalse(self.path.exists())
        self.assertFalse(self.settings.audit.exists())

    async def test_delayed_underlying_aborts_snapshot(self):
        self.spot.marketDataType = 3
        with self.assertRaisesRegex(FeedError, "delayed"):
            await self.take()
        self.assertFalse(self.path.exists())
        self.ib.disconnect.assert_called_once()

    async def test_close_during_capture_aborts_snapshot(self):
        self.window.return_value = NOW + timedelta(seconds=1.5)
        with self.assertRaisesRegex(FeedError, "session ended"):
            await self.take()
        self.assertFalse(self.path.exists())
        self.ib.disconnect.assert_called_once()

    @unittest.skipUnless(find_spec("ib_async"), "requires the IBKR extra")
    async def test_real_wrapper_oi_and_model_ticks_offline(self):
        import ib_async as api

        if api.__version__ != "3.1.0":
            self.skipTest("Requires the pinned IBKR extra.")
        ib = api.IB()
        ib.client.getReqId = Mock(return_value=87)
        ib.client.reqMktData = Mock()
        ib.client.cancelMktData = Mock()
        fields = vars(option(7, "P")).copy()
        fields.pop("secType")
        contract = api.Option(**fields)
        data = ib.reqMktData(contract, genericTickList="101")
        reading = opt._Reading(contract)
        data.updateEvent += reading.update
        ib.wrapper.tcpDataArrived()
        ib.wrapper.marketDataType(87, 1)
        ib.wrapper.tickSize(87, 27, 100)
        ib.wrapper.tickSize(87, 28, 0)
        ib.wrapper.tickOptionComputation(87, 13, 0, 0.2, -0.45, 2.1, 0, 0.012, 0.01, -0.1, 602.4)
        ib.wrapper.tcpDataProcessed()
        ib.cancelMktData(contract)
        values, audit = reading.values(datetime.now(UTC), set())
        self.assertEqual(values, ("0", "0.2", "0.012"))
        self.assertFalse(audit["flags"])
