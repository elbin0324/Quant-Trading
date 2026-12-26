"""Record one-second Model 2 observations from a local read-only IBKR paper session."""

import argparse
import asyncio
import math
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .ibkr import FeedError
from .spy_ibkr import _Feed, _verify_config

HEADER = "timestamp,es,nq,rty,vix"
_SECOND = timedelta(seconds=1)
# Contract multiplier and minimum increment.
_FUTURES = {"ES": (50, 0.25), "NQ": (20, 0.25), "RTY": (50, 0.1)}
_AGE = {"ES": 3, "NQ": 3, "RTY": 5, "VIX": 30}


def _now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Settings:
    month: str
    output: Path
    rty: bool = False
    vix: bool = False
    port: int = 7497
    client_id: int = 75

    def __post_init__(self):
        if not re.fullmatch(r"20[0-9]{2}(03|06|09|12)", self.month):
            raise ValueError("Specify a quarterly futures month in YYYYMM format.")
        if self.port not in (7497, 4002):
            raise ValueError("Use paper TWS on 7497 or paper Gateway on 4002.")
        if type(self.client_id) is not int or not 1 <= self.client_id < 2**31:
            raise ValueError("Use a positive, unique 32-bit client ID.")


def _contract(details, symbol, month):
    if len(details) != 1 or details[0].contract is None:
        raise FeedError(f"Expected one IBKR contract for {symbol}.")
    d = details[0]
    c = d.contract
    if not (c.conId > 0 and c.symbol == symbol and c.currency == "USD"):
        raise FeedError(f"Invalid contract identity for {symbol}.")
    if symbol == "VIX":
        if not (c.secType == "IND" and c.exchange == "CBOE" and c.conId == 13455763):
            raise FeedError("Expected the CBOE VIX index.")
        return c, None
    expiry = d.realExpirationDate or c.lastTradeDateOrContractMonth
    multiplier, tick = _FUTURES[symbol]
    try:
        expiration = datetime.strptime(expiry, "%Y%m%d").date()
        size = float(c.multiplier)
    except (TypeError, ValueError) as exc:
        raise FeedError(f"Missing {symbol} expiration or multiplier.") from exc
    if not (
        c.secType == "FUT"
        and c.tradingClass == symbol
        and c.exchange == "CME"
        and d.minTick == tick
        and size == multiplier
        and d.contractMonth in ("", month)
        and re.fullmatch(month + r"[0-9]{2}", expiry)
        and c.lastTradeDateOrContractMonth in (month, expiry)
        and expiration > _now().date()
    ):
        raise FeedError(f"Invalid or expiring CME {symbol} {month} contract.")
    return c, expiration


async def _connect(feed, api, settings):
    ib = feed.ib
    await feed.wait(
        ib.connectAsync(
            "127.0.0.1",
            settings.port,
            clientId=settings.client_id,
            timeout=10,
            readonly=True,
            fetchFields=api.StartupFetchNONE,
        ),
        timeout=25,
    )
    accounts = ib.managedAccounts()
    if not accounts or not all(re.fullmatch(r"DU[0-9]+", account) for account in accounts):
        raise FeedError("A paper session with only DU accounts is required.")
    _verify_config(await feed.wait(ib.reqConfigAsync()), require_shares=False)
    server = await feed.wait(ib.reqCurrentTimeAsync())
    if not (
        isinstance(server, datetime)
        and server.utcoffset() is not None
        and abs((_now() - server).total_seconds()) <= 2
    ):
        raise FeedError("Synchronize the local clock with IBKR time.")

    contracts = {}
    expiries = set()
    symbols = ["ES", "NQ"]
    if settings.rty:
        symbols.append("RTY")
    if settings.vix:
        symbols.append("VIX")
    for symbol in symbols:
        if symbol == "VIX":
            query = api.Index("VIX", "CBOE", "USD")
        else:
            query = api.Future(
                symbol=symbol,
                lastTradeDateOrContractMonth=settings.month,
                multiplier=str(_FUTURES[symbol][0]),
                tradingClass=symbol,
                exchange="CME",
                currency="USD",
            )
        details = await feed.wait(ib.reqContractDetailsAsync(query))
        contracts[symbol], expiration = _contract(details, symbol, settings.month)
        if expiration:
            expiries.add(expiration)
    if len(expiries) != 1 or len({c.conId for c in contracts.values()}) != len(contracts):
        raise FeedError("Contracts must be distinct and futures must expire together.")
    return contracts, expiries.pop()


def _value(symbol, price):
    if not isinstance(price, (int, float)) or not math.isfinite(price):
        raise FeedError(f"Missing {symbol} price.")
    if symbol in ("ES", "NQ"):
        if 1000 <= price <= 100000 and price % 0.25 == 0:
            return f"{price:.2f}"
    elif symbol == "RTY":
        if 100 <= price <= 10000 and price * 10 == round(price * 10):
            return f"{price:.1f}"
    elif 0 < price <= 200:
        return str(price)
    raise FeedError(f"Invalid {symbol} price.")


class _Seconds:
    """Keep the last new trade per receipt interval, including timer races."""

    def __init__(self, now):
        self.boundary = now.replace(microsecond=0)
        self.last_packet = None
        self.sources = {}
        self.pending = {}
        self.optional = {}
        self.live = set()

    def update(self, ticker):
        symbol = ticker.contract.symbol
        if ticker.halted in (1, 2):
            raise FeedError(f"{symbol} halted.")
        if ticker.marketDataType is None and symbol not in self.live:
            return
        if ticker.marketDataType != 1:
            raise FeedError(f"{symbol} data is delayed, frozen or unverified.")
        self.live.add(symbol)
        received = ticker.time
        if not isinstance(received, datetime) or received.utcoffset() is None:
            raise FeedError("Missing packet receipt time.")
        received = received.astimezone(UTC)
        if received < self.boundary or (self.last_packet and received < self.last_packet):
            raise FeedError("Local clock moved backwards.")
        self.last_packet = received
        end = received.replace(microsecond=0) + _SECOND
        if symbol == "VIX":
            for tick in ticker.ticks:
                if tick.tickType == 4:  # Actual Last update, never a cached close or bid.
                    self._add(end, symbol, received, ticker.lastTimestamp, tick.price)
            return
        for tick in ticker.tickByTicks:
            if (
                tick.tickType != 1
                or tick.tickAttribLast.unreported
                or tick.tickAttribLast.pastLimit
            ):
                continue
            if not (0 < tick.size < 2**31 - 1 and tick.size == int(tick.size)):
                raise FeedError(f"Invalid {symbol} trade size.")
            # ib_async substitutes the packet object if the wire time was missing.
            source = None if tick.time is ticker.time else tick.time
            self._add(end, symbol, received, source, tick.price)

    def _add(self, end, symbol, received, source, price):
        bucket = self.pending.setdefault(end, {})
        if source is None and symbol in ("ES", "NQ"):
            raise FeedError(f"Missing {symbol} trade time.")
        if not (
            isinstance(source, datetime)
            and source.utcoffset() is not None
            and -1 <= (received - source).total_seconds() <= _AGE[symbol]
            and (symbol not in self.sources or source >= self.sources[symbol])
        ):
            if symbol in ("RTY", "VIX"):
                bucket[symbol] = None
                return
            raise FeedError(f"Stale, missing or out-of-order {symbol} trade time.")
        self.sources[symbol] = source
        bucket[symbol] = (source, _value(symbol, price))

    def close(self, now):
        boundary = now.replace(microsecond=0)
        if boundary < self.boundary or (self.last_packet and now < self.last_packet):
            raise FeedError("Local clock moved backwards.")
        if boundary == self.boundary:
            return None
        self.boundary = boundary
        # On a late wakeup skip older intervals. Never publish an old backlog.
        current = self.pending.get(boundary, {})
        for end in sorted(self.pending):
            if end > boundary:
                break
            for name, item in self.pending.pop(end).items():
                if name in ("RTY", "VIX"):
                    self.optional[name] = item
        row = {}
        for symbol, item in (current | self.optional).items():
            if item and (now - item[0]).total_seconds() <= _AGE[symbol]:
                row[symbol] = item[1]
        if "ES" not in row or "NQ" not in row:
            return None
        return f"{boundary:%Y-%m-%dT%H:%M:%SZ},{row['ES']},{row['NQ']},{row.get('RTY', '')},{row.get('VIX', '')}\n"


async def capture(settings, api):
    """One dedicated read-only connection, no appending, recovery or backfill."""
    path = settings.output
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Choose a new file. {path} already exists.")
    if not path.parent.is_dir():
        raise FileNotFoundError(f"Create the output directory first. {path.parent}")
    ib = api.IB()
    feed = _Feed(ib)
    try:
        contracts, expiration = await _connect(feed, api, settings)
        start = _now()
        seconds = _Seconds(start)

        def on_update(ticker):
            if feed.failure.done():
                return
            try:
                seconds.update(ticker)
            except FeedError as exc:
                feed._fail(str(exc))
            except Exception:
                # Event listeners otherwise only log the exception and continue.
                feed._fail("Malformed IBKR market data.")

        ib.reqMarketDataType(1)
        for symbol, contract in contracts.items():
            status = ib.reqMktData(contract)
            if symbol != "VIX":
                trades = ib.reqTickByTickData(contract, "Last", numberOfTicks=0, ignoreSize=False)
                if status is not trades:
                    raise FeedError(f"Cannot verify {symbol} market data type.")
            status.updateEvent += on_update
        feed.check()
        with path.open("x", encoding="ascii", newline="") as stream:
            stream.write(HEADER + "\n")
            stream.flush()
            print(
                f"Recording {', '.join(contracts)} for {settings.month} to {path}.", file=sys.stderr
            )
            while True:
                delay = (seconds.boundary + _SECOND - _now()).total_seconds()
                await feed.wait(asyncio.sleep(max(delay, 0)), timeout=2)
                feed.check()
                now = _now()
                if now.date() >= expiration:
                    raise FeedError("Futures expiration date reached.")
                if (now - start).total_seconds() >= 30 and not {"ES", "NQ"} <= seconds.live:
                    raise FeedError("Timed out verifying live ES and NQ market data.")
                line = seconds.close(now)
                if line:
                    stream.write(line)
                    stream.flush()
    finally:
        ib.disconnect()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, metavar="YYYYMM")
    parser.add_argument("--output", required=True, type=Path, help="new CSV file")
    parser.add_argument("--rty", action="store_true", help="include same-month CME RTY trades")
    parser.add_argument("--vix", action="store_true", help="include the CBOE VIX index")
    parser.add_argument("--port", type=int, choices=(7497, 4002), default=Settings.port)
    parser.add_argument("--client-id", type=int, default=Settings.client_id)
    try:
        settings = Settings(**vars(parser.parse_args(argv)))
    except ValueError as exc:
        parser.error(str(exc))
    try:
        import ib_async
    except ImportError:
        parser.error('Install the IBKR extra with python -m pip install ".[ibkr]"')
    if ib_async.__version__ != "3.1.0":
        parser.error("Install the pinned ib_async==3.1.0.")
    try:
        asyncio.run(capture(settings, ib_async))
    except KeyboardInterrupt:
        return 0
    except FeedError as exc:
        print(f"Capture stopped. {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, ib_async.RequestError) as exc:
        print(f"Capture stopped. {type(exc).__name__}. Check local settings.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
