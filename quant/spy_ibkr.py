"""Record completed one-minute SPY trade bars from a local IBKR paper session."""

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from .ibkr import FeedError

_NY = ZoneInfo("America/New_York")
_MINUTE = timedelta(minutes=1)
_SETTLE = timedelta(seconds=10)
_MAX_LAG = timedelta(seconds=30)
_HEADER = "timestamp,open,high,low,close,volume\n"


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Settings:
    output: Path
    days: int = 30
    follow: bool = False
    port: int = 7497
    client_id: int = 72

    def __post_init__(self):
        if type(self.days) is not int or not 1 <= self.days <= 2520:
            raise ValueError("Select 1 to 2520 completed trading sessions.")
        if self.port not in (7497, 4002):
            raise ValueError("Use paper TWS on 7497 or paper Gateway on 4002.")
        if type(self.client_id) is not int or not 1 <= self.client_id < 2**31:
            raise ValueError("Use a positive, unique 32-bit client ID.")


def _sessions(schedule, settings, now):
    """Select full prior sessions and the optional active window, all in UTC."""
    today = now.astimezone(_NY).date()
    if not schedule.index[0].date() <= today <= schedule.index[-1].date():
        raise FeedError("Today's date is outside the NYSE calendar.")
    past = schedule[schedule.close <= now - _SETTLE].tail(settings.days)
    if len(past) != settings.days:
        raise FeedError("The calendar does not cover the requested history.")
    windows = [(s.open.to_pydatetime(), s.close.to_pydatetime()) for s in past.itertuples()]
    active = None
    if settings.follow:
        current = schedule[(schedule.open <= now) & (now < schedule.close)]
        if len(current) != 1:
            raise FeedError("--follow requires an open NYSE core session.")
        s = current.iloc[0]
        active = (s.open.to_pydatetime(), s.close.to_pydatetime())
    return windows, active


def _verify_config(config, *, require_shares=True):
    settings = config.api.settings if config is not None else None
    if settings is None or not (settings.HasField("readOnlyApi") and settings.readOnlyApi):
        raise FeedError("Could not verify Read-Only API in TWS or Gateway.")
    field = "sendMarketDataInLotsForUsStocks"
    if require_shares and (
        not settings.HasField(field) or settings.sendMarketDataInLotsForUsStocks
    ):
        raise FeedError("SPY requires verified share units. Disable US stock lots in API settings.")


def _contract(details):
    if len(details) != 1 or details[0].contract is None:
        raise FeedError("Expected one IBKR contract for SPY.")
    c = details[0].contract
    if not (
        c.conId == 756733
        and c.symbol == c.localSymbol == "SPY"
        and c.secType == "STK"
        and c.currency == "USD"
        and c.exchange == "SMART"
        and c.primaryExchange == "ARCA"
    ):
        raise FeedError("SPY identity, currency or listing venue failed validation.")
    return c


def _line(stamp, bar):
    local = stamp.astimezone(_NY).strftime("%Y-%m-%d %H:%M:%S")
    try:
        prices = [Decimal(str(p)) for p in (bar.open, bar.high, bar.low, bar.close)]
        volume = Decimal(str(bar.volume))
    except InvalidOperation as exc:
        raise FeedError(f"Missing SPY price or volume at {local} ET.") from exc
    opening, high, low, close = prices
    if not (
        all(p.is_finite() and 0 < p < sys.float_info.max for p in prices)
        and low <= opening <= high
        and low <= close <= high
        and volume.is_finite()
        and 0 < volume < 2**63 - 1
        and volume == volume.to_integral_value()
    ):
        raise FeedError(f"Invalid SPY OHLC or share volume at {local} ET.")
    # Historical TRADES prices can have sub-cent precision. Keep it.
    fields = [format(p, f".{max(2, -p.normalize().as_tuple().exponent)}f") for p in prices]
    return f"{local},{','.join(fields)},{int(volume)}\n"


def _rows(bars, windows, committed=None):
    """Validate a whole response before publishing any of its rows."""
    start, end = windows[0][0], windows[-1][1]
    found = {}
    for bar in bars:
        stamp = bar.date
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            raise FeedError("IBKR returned a bar without a timezone.")
        stamp = stamp.astimezone(UTC)
        if stamp.second or stamp.microsecond or stamp > end:
            raise FeedError("Unexpected SPY bar time.")
        if stamp == end:
            # A bar starting at the exclusive cut-off may still be forming.
            continue
        if stamp < start:
            # IBKR day requests can include earlier sessions. If a repeated
            # minute was already written in this session, verify it.
            if committed and stamp in committed and committed[stamp] != _line(stamp, bar):
                raise FeedError(f"IBKR revised a committed SPY minute at {stamp}.")
            continue
        line = _line(stamp, bar)
        if stamp in found and found[stamp] != line:
            raise FeedError(f"Conflicting duplicate SPY bars at {stamp}.")
        found[stamp] = line

    ordered = {}
    for stamp, stop in windows:
        while stamp < stop:
            if stamp not in found:
                raise FeedError(f"Missing SPY minute at {stamp.astimezone(_NY)}.")
            ordered[stamp] = found.pop(stamp)
            stamp += _MINUTE
    if found:
        raise FeedError("IBKR returned a bar outside scheduled regular hours.")
    return ordered


class _Feed:
    """Interrupt requests and timer waits promptly on a broker or data error."""

    def __init__(self, ib):
        self.ib = ib
        self.failure = asyncio.get_running_loop().create_future()
        self.ready = asyncio.Event()
        self.ticker = None
        ib.disconnectedEvent += self._disconnect
        ib.errorEvent += self._error

    def _fail(self, message):
        if not self.failure.done():
            self.failure.set_result(message)

    def _disconnect(self):
        self._fail("IBKR disconnected.")

    def _error(self, _request_id, code, _message, _contract):
        if code not in (2104, 2106, 2107, 2108, 2158):
            self._fail(f"IBKR error {code}. Check TWS or Gateway logs.")

    async def wait(self, awaitable, timeout=15):
        task = asyncio.ensure_future(awaitable)
        try:
            await asyncio.wait(
                (task, self.failure), timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
            if self.failure.done():
                raise FeedError(self.failure.result())
            if not task.done():
                raise FeedError("Timed out waiting for IBKR data.")
            return task.result()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _status(self, ticker):
        if ticker.halted in (1, 2):
            self._fail("SPY trading halted.")
        elif ticker.marketDataType is None and not self.ready.is_set():
            return
        elif ticker.marketDataType != 1:
            self._fail("SPY data is delayed, frozen or unverified.")
        elif self._recent_trade():
            self.ready.set()

    def _recent_trade(self):
        stamp = self.ticker.lastTimestamp
        return (
            isinstance(stamp, datetime)
            and stamp.utcoffset() is not None
            and -2 <= (_now() - stamp).total_seconds() <= 30
        )

    async def require_live(self, contract):
        self.ticker = self.ib.reqMktData(contract)
        self.ticker.updateEvent += self._status
        await self.wait(self.ready.wait(), timeout=20)

    def check(self):
        if self.failure.done():
            raise FeedError(self.failure.result())
        if self.ticker is not None and (
            self.ticker.marketDataType != 1 or not self._recent_trade()
        ):
            raise FeedError("Missing or stale SPY live trade.")

    async def bars(self, contract, windows, committed=None):
        start, end = windows[0][0], windows[-1][1]
        if committed is None:
            days = (end.astimezone(_NY).date() - start.astimezone(_NY).date()).days + 1
            duration = f"{days} D"
        else:
            duration = f"{int((end - start).total_seconds())} S"
        timeout = 18 if committed is not None else 45
        result = await self.wait(
            self.ib.reqHistoricalDataAsync(
                contract,
                endDateTime=end,
                durationStr=duration,
                barSizeSetting="1 min",
                whatToShow="TRADES",
                useRTH=True,
                formatDate=2,
                keepUpToDate=False,
                timeout=timeout,
            ),
            timeout=timeout + 2,
        )
        self.check()
        return _rows(result, windows, committed)


async def _connect(feed, api, settings, *, require_shares=True):
    """Check the local paper API, workstation configuration, clock and underlying."""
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
    if not accounts or not all(re.fullmatch(r"DU[0-9]+", name) for name in accounts):
        raise FeedError("A paper session with only DU accounts is required.")
    _verify_config(await feed.wait(ib.reqConfigAsync()), require_shares=require_shares)
    server = await feed.wait(ib.reqCurrentTimeAsync())
    if (
        not isinstance(server, datetime)
        or server.utcoffset() is None
        or (abs((_now() - server).total_seconds()) > 3)
    ):
        raise FeedError("Synchronize the local clock with IBKR time.")
    query = api.Stock("SPY", "SMART", "USD", primaryExchange="ARCA")
    contract = _contract(await feed.wait(ib.reqContractDetailsAsync(query)))
    ib.reqMarketDataType(1)
    return contract


async def _follow(feed, contract, stream, start, close, committed):
    while start < close:
        end = start + _MINUTE
        delay = (end + _SETTLE - _now()).total_seconds()
        if delay > 0:
            await feed.wait(asyncio.sleep(delay), timeout=delay + 2)
        feed.check()
        if not _SETTLE <= _now() - end <= _MAX_LAG:
            raise FeedError("Missed the next SPY minute or the local clock changed.")
        row = await feed.bars(contract, [(start, end)], committed)
        if not _SETTLE <= _now() - end <= _MAX_LAG:
            raise FeedError("SPY minute arrived too late or the local clock changed.")
        stream.write(row[start])
        stream.flush()
        committed.update(row)
        start = end


async def capture(settings: Settings, api, schedule):
    """Publish verified history, then optionally follow one regular-hours session."""
    path = settings.output
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Choose a new file. {path} already exists.")
    if not path.parent.is_dir():
        raise FileNotFoundError(f"Create the output directory first. {path.parent}")
    prior, active = _sessions(schedule, settings, _now())
    ib = api.IB()
    feed = _Feed(ib)
    try:
        contract = await _connect(feed, api, settings)
        if active:
            await feed.require_live(contract)

        # Five sessions keep responses around 2,000 bars. Serial requests
        # bound load on IBKR and keep the output in chronological order.
        history = [_HEADER]
        for i in range(0, len(prior), 5):
            if i:
                await feed.wait(asyncio.sleep(1))
            rows = await feed.bars(contract, prior[i : i + 5])
            history.append("".join(rows.values()))

        if active:
            opening, close = active
            cursor = min(close, (_now() - _SETTLE).replace(second=0, microsecond=0))
            cursor = max(opening, cursor)
            committed = {}
            if cursor > opening:
                committed = await feed.bars(contract, [(opening, cursor)], committed)
                history.append("".join(committed.values()))
            if _now() - cursor > _MINUTE + _MAX_LAG:
                raise FeedError("SPY history fell behind before publication.")

        feed.check()
        with path.open("x", encoding="ascii", newline="") as stream:
            stream.write("".join(history))
            stream.flush()
            print(f"Saved {settings.days} completed SPY sessions to {path}.", file=sys.stderr)
            if active:
                print("Following SPY through today's NYSE close.", file=sys.stderr)
                await _follow(feed, contract, stream, cursor, close, committed)
    finally:
        ib.disconnect()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new CSV path")
    parser.add_argument(
        "--days",
        type=int,
        default=Settings.days,
        help="prior completed trading sessions (default 30)",
    )
    parser.add_argument("--follow", action="store_true", help="append today's settled RTH minutes")
    parser.add_argument("--port", type=int, choices=(7497, 4002), default=Settings.port)
    parser.add_argument("--client-id", type=int, default=Settings.client_id)
    try:
        settings = Settings(**vars(parser.parse_args(argv)))
    except ValueError as exc:
        parser.error(str(exc))
    try:
        import exchange_calendars as xcals
        import ib_async
    except ImportError:
        parser.error('Install dependencies with python -m pip install ".[ibkr,research]"')
    if ib_async.__version__ != "3.1.0":
        parser.error("Install the pinned ib_async==3.1.0.")
    try:
        schedule = xcals.get_calendar("XNYS").schedule
        asyncio.run(capture(settings, ib_async, schedule))
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, ValueError, ib_async.RequestError) as exc:
        print(f"SPY capture stopped. {exc or type(exc).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
