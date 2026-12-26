"""Capture live MNQ BidAsk ticks from a local, read-only IBKR paper session."""

import argparse
import asyncio
import re
import signal
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from .quotes import HEADER


class FeedError(RuntimeError):
    """The stream can no longer be trusted."""


@dataclass(frozen=True)
class Settings:
    month: str
    output: Path
    port: int = 7497
    client_id: int = 71
    max_age: float = 5
    idle_timeout: float = 30

    def __post_init__(self):
        if not re.fullmatch(r"20[0-9]{2}(03|06|09|12)", self.month):
            raise ValueError("Specify a quarterly MNQ contract month in YYYYMM format.")
        if self.port not in (7497, 4002):
            raise ValueError("Use paper TWS on 7497 or paper Gateway on 4002.")
        if type(self.client_id) is not int or not 1 <= self.client_id < 2**31:
            raise ValueError("Use a positive, unique 32-bit client ID.")
        if not 1 <= self.max_age <= 5:
            raise ValueError("Maximum tick age must be between 1 and 5 seconds.")
        if not 0 < self.idle_timeout <= 300:
            raise ValueError("Idle timeout must be positive and at most 300 seconds.")


def _contract(details, month):
    if len(details) != 1 or details[0].contract is None:
        raise FeedError(f"Expected exactly one IBKR contract for MNQ {month}.")
    d = details[0]
    c = d.contract
    expiry = d.realExpirationDate or c.lastTradeDateOrContractMonth
    try:
        expiry_date = datetime.strptime(expiry, "%Y%m%d").date()
        multiplier = float(c.multiplier)
    except (TypeError, ValueError) as exc:
        raise FeedError("Invalid IBKR expiration date or multiplier.") from exc
    if not (
        c.conId > 0
        and c.secType == "FUT"
        and c.symbol == c.tradingClass == "MNQ"
        and c.exchange == "CME"
        and c.currency == "USD"
        and multiplier == 2
        and d.minTick == 0.25
        and d.contractMonth in ("", month)
        and re.fullmatch(month + r"[0-9]{2}", expiry)
        and c.lastTradeDateOrContractMonth in (month, expiry)
        and expiry_date >= datetime.now(UTC).date()
    ):
        raise FeedError(f"IBKR contract details failed validation for MNQ {month}.")
    return c


class _Recorder:
    def __init__(self, stream: TextIO, max_age: float):
        self.stream = stream
        self.stream.write(HEADER + "\n")
        self.stream.flush()
        self.max_age = max_age
        self.live = False
        self.last_receipt = None
        self.last_source = None

    def record(self, ticker) -> bool:
        """Return True only when at least one fresh BidAsk tick reached the file."""
        if ticker.halted in (1, 2):
            raise FeedError("Trading halted.")
        if ticker.marketDataType is None and not self.live:
            return False
        if ticker.marketDataType != 1:
            raise FeedError("IBKR market data is no longer live.")
        self.live = True
        if not ticker.tickByTicks:
            return False

        # ib_async timestamps each incoming TCP packet once. Preserve ties.
        received = ticker.time
        if received is None or received.utcoffset() is None:
            raise FeedError("Missing packet receipt time.")
        if self.last_receipt and received < self.last_receipt:
            raise FeedError("Local clock moved backwards.")
        stamp = received.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
        for tick in ticker.tickByTicks:
            source = tick.time
            # ib_async 3.1 substitutes the receipt object for missing IB time.
            if source is None or source is received or source.utcoffset() is None:
                raise FeedError("Missing IBKR tick time.")
            if not -1 <= (received - source).total_seconds() <= self.max_age:
                raise FeedError("Stale or future IBKR tick. Check clock and feed.")
            if self.last_source and source < self.last_source:
                raise FeedError("Out-of-order IBKR tick.")
            bid, ask = tick.bidPrice, tick.askPrice
            bsize, asize = tick.bidSize, tick.askSize
            if not (
                0 < bid < ask < sys.float_info.max
                and bid % 0.25 == ask % 0.25 == 0
                and all(0 < n < 2**31 - 1 and int(n) == n for n in (bsize, asize))
            ):
                raise FeedError("Invalid MNQ bid, ask or size.")
            self.stream.write(f"{stamp},{bid:.2f},{ask:.2f},{int(bsize)},{int(asize)}\n")
            self.last_receipt, self.last_source = received, source
        self.stream.flush()
        return True


async def capture(settings: Settings, api) -> None:
    """Own one IB connection and one new file until interruption or failure."""
    if settings.output.exists():
        raise FileExistsError(f"Choose a new output file. {settings.output} already exists.")
    ib = api.IB()
    loop = asyncio.get_running_loop()
    failure = loop.create_future()

    def fail(reason):
        if not failure.done():
            failure.set_result(reason)

    def on_error(_req_id, code, _message, _contract):
        # Normal farm status notifications during the API handshake.
        if code not in (2104, 2106, 2107, 2108, 2158):
            fail(f"IBKR error {code}. Check the TWS or Gateway logs.")

    def on_disconnect():
        fail("IBKR disconnected.")

    ib.errorEvent += on_error
    ib.disconnectedEvent += on_disconnect
    try:
        await ib.connectAsync(
            "127.0.0.1",
            settings.port,
            clientId=settings.client_id,
            timeout=10,
            readonly=True,
            fetchFields=api.StartupFetchNONE,
        )
        if failure.done():
            raise FeedError(failure.result())
        accounts = ib.managedAccounts()
        if not accounts or not all(re.fullmatch(r"DU[0-9]+", name) for name in accounts):
            raise FeedError("A paper session with only DU accounts is required.")
        query = api.Future(
            symbol="MNQ",
            lastTradeDateOrContractMonth=settings.month,
            exchange="CME",
            currency="USD",
            multiplier="2",
            tradingClass="MNQ",
        )
        details = await asyncio.wait_for(ib.reqContractDetailsAsync(query), timeout=10)
        if failure.done():
            raise FeedError(failure.result())
        contract = _contract(details, settings.month)
        with settings.output.open("x", encoding="utf-8", newline="") as stream:
            recorder = _Recorder(stream, settings.max_age)
            last_valid = loop.time()

            def on_update(ticker):
                nonlocal last_valid
                if failure.done():
                    return
                # The event dispatcher logs listener exceptions and continues.
                # Forward failures to the owning task before accepting more data.
                try:
                    if loop.time() - last_valid >= settings.idle_timeout:
                        raise FeedError("Timed out waiting for fresh live quotes.")
                    if recorder.record(ticker):
                        last_valid = loop.time()
                except Exception as exc:  # noqa: BLE001 - any listener fault must stop capture
                    fail(str(exc) or type(exc).__name__)

            # IB reports the data type on reqMktData. Both streams for this
            # contract share one Ticker. Only tickByTicks supplies CSV rows.
            ib.reqMarketDataType(1)
            status = ib.reqMktData(contract)
            ticks = ib.reqTickByTickData(contract, "BidAsk", numberOfTicks=0, ignoreSize=False)
            if ticks is not status:
                raise FeedError("Cannot verify the tick stream's market data type.")
            ticks.updateEvent += on_update
            print(
                f"MNQ {settings.month} CME {contract.localSymbol} conId {contract.conId}. "
                "Waiting for live BidAsk ticks.",
                file=sys.stderr,
            )
            while not failure.done():
                remaining = settings.idle_timeout - (loop.time() - last_valid)
                if remaining <= 0:
                    raise FeedError("Timed out waiting for fresh live quotes.")
                await asyncio.wait((failure,), timeout=remaining)
            raise FeedError(failure.result())
    finally:
        # Closing this dedicated session releases both market data subscriptions.
        ib.disconnect()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, metavar="YYYYMM")
    parser.add_argument("--output", type=Path, required=True, help="new CSV path")
    parser.add_argument("--port", type=int, default=Settings.port, choices=(7497, 4002))
    parser.add_argument("--client-id", type=int, default=Settings.client_id)
    parser.add_argument(
        "--max-age",
        type=float,
        default=Settings.max_age,
        help="IB tick age limit in seconds (1 to 5, default 5)",
    )
    parser.add_argument(
        "--idle-timeout",
        type=float,
        default=Settings.idle_timeout,
        help="seconds without a fresh tick (default 30)",
    )
    try:
        settings = Settings(**vars(parser.parse_args(argv)))
    except ValueError as exc:
        parser.error(str(exc))
    try:
        import ib_async
    except ImportError:
        parser.error("Install the IBKR extra with python -m pip install '.[ibkr]'")
    if ib_async.__version__ != "3.1.0":
        parser.error("Install the tested ib_async==3.1.0 with python -m pip install '.[ibkr]'")
    if hasattr(signal, "SIGBREAK"):
        # Windows paper runner sends CTRL_BREAK_EVENT to this process group.
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    try:
        asyncio.run(capture(settings, ib_async))
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, ValueError, ib_async.RequestError) as exc:
        print(f"Capture stopped. {exc or type(exc).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
