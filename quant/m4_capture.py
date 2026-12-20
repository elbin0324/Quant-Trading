"""Record dated CME MES top-of-book and ES Last or ES top-of-book events on local IBKR paper."""

import argparse
import asyncio
import logging
import re
import sys
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .ibkr import FeedError
from .m4_quotes import HEADER, PRICE_MAX, PRICE_MIN
from .spy_ibkr import _Feed, _verify_config

_STREAMS = {"MES": ("BidAsk", 5), "ES": ("Last", 50)}
_UNVERIFIED = "Market data is frozen, delayed or unverified."
_HALTED = "Trading halted."


def _now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Settings:
    month: str
    output: Path
    port: int = 7497
    client_id: int = 76
    both_books: bool = False

    def __post_init__(self):
        if not re.fullmatch(r"20[0-9]{2}(03|06|09|12)", self.month):
            raise ValueError("Specify a quarterly CME month in YYYYMM format.")
        if type(self.both_books) is not bool:
            raise ValueError("Expected boolean book mode.")
        if self.port not in (7497, 4002):
            raise ValueError("Use paper TWS on 7497 or paper Gateway on 4002.")
        if type(self.client_id) is not int or not 1 <= self.client_id < 2**31:
            raise ValueError("Use a positive, unique 32-bit client ID.")


def _contract(details, symbol, month):
    if len(details) != 1 or details[0].contract is None:
        raise FeedError(f"Expected exactly one {symbol} future.")
    d = details[0]
    c = d.contract
    expiry = d.realExpirationDate or c.lastTradeDateOrContractMonth
    try:
        expires = datetime.strptime(expiry, "%Y%m%d").date()
        multiplier = float(c.multiplier)
    except (TypeError, ValueError) as exc:
        raise FeedError(f"Invalid {symbol} expiry or multiplier.") from exc
    if not (
        type(c.conId) is int
        and 0 < c.conId < 2**31 - 1
        and c.secType == "FUT"
        and c.exchange == "CME"
        and c.currency == "USD"
        and c.symbol == c.tradingClass == symbol
        and multiplier == _STREAMS[symbol][1]
        and d.minTick == 0.25
        and d.contractMonth in ("", month)
        and re.fullmatch(month + r"[0-9]{2}", expiry)
        and c.lastTradeDateOrContractMonth in (month, expiry)
        and expires > _now().date()
    ):
        raise FeedError(f"Invalid or expiring CME {symbol} contract.")
    return c, expires


async def _connect(feed, api, settings):
    ib = feed.ib
    await feed.wait(
        ib.connectAsync(
            "127.0.0.1",
            settings.port,
            clientId=settings.client_id,
            readonly=True,
            fetchFields=api.StartupFetchNONE,
            timeout=10,
        ),
        timeout=25,
    )
    accounts = ib.managedAccounts()
    if not accounts or not all(re.fullmatch(r"DU[0-9]+", name) for name in accounts):
        raise FeedError("A paper session with only DU accounts is required.")
    _verify_config(await feed.wait(ib.reqConfigAsync()), require_shares=False)
    server = await feed.wait(ib.reqCurrentTimeAsync())
    if not (
        isinstance(server, datetime)
        and server.utcoffset() is not None
        and abs((_now() - server).total_seconds()) <= 2
    ):
        raise FeedError("Synchronize the local clock with IBKR time.")
    contracts, expiries = {}, set()
    for symbol, (_, multiplier) in _STREAMS.items():
        query = api.Future(
            symbol=symbol,
            tradingClass=symbol,
            exchange="CME",
            currency="USD",
            lastTradeDateOrContractMonth=settings.month,
            multiplier=str(multiplier),
        )
        details = await feed.wait(ib.reqContractDetailsAsync(query))
        contracts[symbol], expires = _contract(details, symbol, settings.month)
        expiries.add(expires)
    if len(expiries) != 1 or contracts["ES"].conId == contracts["MES"].conId:
        raise FeedError("Require distinct MES and ES contracts with the same expiry.")
    return contracts, expiries.pop()


def _price(symbol, value):
    if not (type(value) in (float, int) and PRICE_MIN <= value <= PRICE_MAX and value % 0.25 == 0):
        raise FeedError(f"Invalid {symbol} price.")
    return f"{value:.2f}"


def _size(value):
    if not (type(value) in (float, int) and 0 < value < 2**31 - 1 and value == int(value)):
        raise FeedError("Invalid contract size.")
    return int(value)


def _fields(symbol, tick, both_books=False):
    if symbol == "ES" and not both_books:
        if tick.tickType != 1 or tick.tickAttribLast.unreported or tick.tickAttribLast.pastLimit:
            return None
        return f",,,,{_price('ES', tick.price)},{_size(tick.size)}"
    # Both E-mini and Micro E-mini trade in quarter points.
    bid, ask = _price(symbol, tick.bidPrice), _price(symbol, tick.askPrice)
    if tick.bidPrice >= tick.askPrice:
        raise FeedError(f"Locked or crossed {symbol} market.")
    return f"{bid},{ask},{_size(tick.bidSize)},{_size(tick.askSize)},,"


class _CaptureFeed(_Feed):
    """Watch each status message before ib_async 3.1.0 merges a TCP batch."""

    def guard(self, cleanup):
        self.starting = {}
        self.before_live = {}
        try:
            wrapper = self.ib.wrapper
            self.decoder = self.ib.client.decoder
            if self.decoder.wrapper is not wrapper:
                raise FeedError("Cannot verify IBKR decoder callbacks.")
            self._mode = wrapper.marketDataType
            self._generic = wrapper.tickGeneric
            if not callable(self._mode) or not callable(self._generic):
                raise FeedError("Cannot verify IBKR status callbacks.")
            # Only this recorder's wrapper. Leave library classes untouched.
            wrapper.marketDataType = self._market_data
            cleanup.callback(setattr, wrapper, "marketDataType", self._mode)
            wrapper.tickGeneric = self._tick
            cleanup.callback(setattr, wrapper, "tickGeneric", self._generic)
            # Emitted before pendingTickersEvent, even if there are no tickers.
            self.ib.updateEvent += self.check_decoder
            cleanup.callback(self.ib.updateEvent.disconnect, self.check_decoder)
        except (AttributeError, TypeError):
            raise FeedError("Cannot verify IBKR decoder callbacks.") from None
        self.check_decoder()
        self.check()

    def check_decoder(self):
        # An exception in a listener can itself be logged and swallowed.
        # Latch through _fail so every later callback sees the original failure.
        try:
            tally = self.decoder.tally
            if tally.decodeFailures != 0 or tally.unknownMessages != 0:
                self._fail("IBKR decoder failed or skipped an unknown message.")
        except Exception:
            self._fail("Cannot verify IBKR decoder counters.")

    def _market_data(self, reqId, marketDataId):
        if marketDataId != 1:
            self._fail(_UNVERIFIED)
        self._mode(reqId, marketDataId)
        if self.starting.keys() == _STREAMS.keys() and all(
            t.marketDataType == 1 for t in self.starting.values()
        ):
            # A first live declaration must not authorize earlier ticks in
            # this same batch. Counts preserve later ticks and their order.
            self.before_live = {s: len(t.tickByTicks) for s, t in self.starting.items()}
            self.starting.clear()

    def _tick(self, reqId, tickType, value):
        if tickType in (49, 90):  # HALTED and DELAYED_HALTED
            if value in (1, 2):
                self._fail(_HALTED)
            elif value != 0 or tickType == 90:
                self._fail(_UNVERIFIED)
        self._generic(reqId, tickType, value)


class _Tape:
    def __init__(self, ids, expires, start, both_books=False):
        self.both_books = both_books
        self.ids = ids
        self.expires = expires
        self.last = start
        self.receipts = dict.fromkeys(ids, start)
        self.sources = {}
        self.live = set()

    def check(self, now):
        if now < self.last:
            raise FeedError("Local clock moved backwards.")
        if now.date() >= self.expires:
            raise FeedError("Reached expiry date.")
        if any((now - stamp).total_seconds() >= 30 for stamp in self.receipts.values()):
            raise FeedError("Timed out waiting for both live tick streams.")
        self.last = now

    def packet(self, tickers, before_live=None):
        # ib_async sets one receipt timestamp per TCP batch. Validate both
        # streams' status before publishing any row from that batch.
        for ticker in tickers:
            c = ticker.contract
            if c.symbol not in self.ids or self.ids[c.symbol] != c.conId:
                raise FeedError("Unexpected contract identity.")
            if ticker.halted in (1, 2):
                raise FeedError(_HALTED)
            if ticker.marketDataType is None and c.symbol not in self.live:
                continue
            if ticker.marketDataType != 1:
                raise FeedError(_UNVERIFIED)
            self.live.add(c.symbol)
        if self.live != self.ids.keys():
            return ""
        rows = []
        for ticker in tickers:
            symbol = ticker.contract.symbol
            received = ticker.time
            if not isinstance(received, datetime) or received.utcoffset() is None:
                raise FeedError("Missing packet receipt time.")
            receipt = received.astimezone(UTC)
            self.check(receipt)
            # Validate the whole startup batch. Only the authorized suffix
            # can produce rows or refresh the per-stream watchdog.
            skip = before_live[symbol] if before_live else 0
            for i, tick in enumerate(ticker.tickByTicks):
                source = tick.time
                # A missing wire timestamp aliases the receipt in ib_async 3.1.0.
                if (
                    source is received
                    or not isinstance(source, datetime)
                    or source.utcoffset() is None
                ):
                    raise FeedError("Missing IBKR tick time.")
                source = source.astimezone(UTC)
                if (
                    source.microsecond
                    or not -1 <= (receipt - source).total_seconds() <= 3
                    or source < self.sources.get(symbol, source)
                ):
                    raise FeedError("Stale, future, fractional or out-of-order tick.")
                self.sources[symbol] = source
                fields = _fields(symbol, tick, self.both_books)
                if i >= skip and fields is not None:
                    self.receipts[symbol] = receipt
                    rows.append(
                        f"{receipt:%Y-%m-%dT%H:%M:%S.%fZ},{source:%Y-%m-%dT%H:%M:%SZ},"
                        f"{symbol},{self.expires:%Y%m%d},{self.ids[symbol]},{fields}\n"
                    )
        return "".join(rows)


async def capture(settings, api):
    path = settings.output
    if path.exists() or path.is_symlink():
        raise FileExistsError("Choose a new CSV file.")
    if not path.parent.is_dir():
        raise FileNotFoundError("Create the output directory first.")
    if api.__version__ != "3.1.0":
        raise FeedError("Install the pinned ib_async==3.1.0.")
    ib = api.IB()
    feed = _CaptureFeed(ib)
    with ExitStack() as cleanup:
        cleanup.callback(ib.disconnect)
        feed.guard(cleanup)
        contracts, expires = await _connect(feed, api, settings)
        ib.reqMarketDataType(1)
        for symbol, contract in contracts.items():
            status = ib.reqMktData(contract)
            ticks = ib.reqTickByTickData(
                contract,
                "BidAsk" if settings.both_books else _STREAMS[symbol][0],
                numberOfTicks=0,
                ignoreSize=False,
            )
            if status is not ticks:
                raise FeedError("Cannot verify the stream's live data status.")
            feed.starting[symbol] = status
        feed.check_decoder()
        feed.check()
        tape = _Tape(
            {s: c.conId for s, c in contracts.items()}, expires, _now(), settings.both_books
        )
        with path.open("x", encoding="ascii", newline="") as stream:
            stream.write(HEADER + "\n")
            stream.flush()

            def on_packet(tickers):
                feed.check_decoder()
                if feed.failure.done():
                    return
                try:
                    rows = tape.packet(tickers, feed.before_live)
                    feed.before_live.clear()
                    if rows:
                        stream.write(rows)
                        stream.flush()
                except FeedError as exc:
                    feed._fail(str(exc))
                except Exception:
                    # ib_async otherwise logs listener errors and continues.
                    feed._fail("Malformed IBKR event or CSV write failure.")

            ib.pendingTickersEvent += on_packet
            cleanup.callback(ib.pendingTickersEvent.disconnect, on_packet)
            print(f"Waiting for live MES and ES ticks expiring {expires}.", file=sys.stderr)
            while True:
                await feed.wait(asyncio.sleep(1), timeout=3)
                tape.check(_now())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, metavar="YYYYMM")
    parser.add_argument("--output", required=True, type=Path, help="new local CSV")
    parser.add_argument("--port", type=int, choices=(7497, 4002), default=Settings.port)
    parser.add_argument(
        "--both-books",
        action="store_true",
        help="Record BidAsk on both contracts for quant.m18_quotes. The default records ES Last.",
    )
    parser.add_argument("--client-id", type=int, default=Settings.client_id)
    try:
        settings = Settings(**vars(parser.parse_args(argv)))
    except ValueError as exc:
        parser.error(str(exc))
    try:
        import ib_async
    except ImportError:
        parser.error('Install the adapter with python -m pip install -e ".[ibkr]"')
    # Broker logs and raw exceptions can contain session-specific information.
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(capture(settings, ib_async))
    except KeyboardInterrupt:
        return 0
    except FeedError as exc:
        print(f"Capture stopped. {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Capture stopped. {type(exc).__name__}. Check settings and output.", file=sys.stderr)
        return 1
    finally:
        logging.disable(previous)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
