"""Take a local, read-only snapshot of selected standard SPY option listings."""

import argparse
import asyncio
import csv
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import spy_ibkr as spy
from .ibkr import FeedError

_HEADER = "asof,expiry,right,strike,open_interest,iv,gamma,spot".split(",")
_MAX_CONTRACTS = 200
_MAX_MODEL_SECONDS = 60
_SETTLE_SECONDS = 5
_PACE_SECONDS = 0.1


def _iso(stamp):
    if stamp is None:
        return None
    return stamp.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _number(value):
    """Keep a reported zero distinct from a missing or invalid observation."""
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        return None
    return n if n.is_finite() and 0 <= n < 2**31 - 1 else None


def _decimal(value):
    return "" if value is None else format(Decimal(str(value)).normalize(), "f")


@dataclass(frozen=True)
class Settings:
    output: Path
    expiries: tuple[date, ...]
    strike_min: Decimal
    strike_max: Decimal
    max_days: int = 30
    batch_size: int = 16
    port: int = 7497
    client_id: int = 73

    def __post_init__(self):
        if self.output.suffix.lower() != ".csv":
            raise ValueError("Select a new .csv path.")
        if not self.expiries or len(self.expiries) != len(set(self.expiries)):
            raise ValueError("Specify one or more distinct expiry dates.")
        if not (
            _number(self.strike_min)
            and _number(self.strike_max)
            and Decimal("0.001") <= self.strike_min <= self.strike_max < 10000
        ):
            raise ValueError("Expected a positive, ascending SPY strike band.")
        if not (
            type(self.max_days) is int
            and 0 <= self.max_days <= 30
            and type(self.batch_size) is int
            and 1 <= self.batch_size <= 20
        ):
            raise ValueError("Use 0 to 30 days to expiry and 1 to 20 contracts per batch.")
        if (
            self.port not in (7497, 4002)
            or type(self.client_id) is not int
            or not 1 <= self.client_id < 2**31
        ):
            raise ValueError("Use a default paper port and a unique positive 32-bit client ID.")

    @property
    def audit(self):
        return self.output.with_suffix(".audit.json")


def _window(schedule, settings, now):
    today = now.astimezone(spy._NY).date()
    if any(not 0 <= (expiry - today).days <= settings.max_days for expiry in settings.expiries):
        raise ValueError("Expiry outside the selected New York calendar-day range.")
    active = schedule[(schedule.open <= now) & (now < schedule.close)]
    if len(active) != 1:
        raise FeedError("Run the SPY snapshot during the NYSE core trading session.")
    return active.iloc[0].close.to_pydatetime()


class _OptionFeed(spy._Feed):
    def __init__(self, ib):
        self.errors = defaultdict(set)
        super().__init__(ib)

    def _error(self, request_id, code, message, contract):
        # A denial for one option is a coverage gap. Connectivity, pacing and
        # underlying errors still abort the entire sample.
        if (
            getattr(contract, "secType", None) == "OPT"
            and contract.conId > 0
            and code in {354, 10089, 10090, 10091, 10167, 10168, 10186}
        ):
            self.errors[contract.conId].add(code)
            return
        super()._error(request_id, code, message, contract)

    def verify(self, close):
        self.check()
        if spy._now() >= close:
            raise FeedError("The NYSE session ended before the snapshot was complete.")


def _listing(detail, expiry, settings, strikes):
    c = detail.contract
    if c is None or not (
        detail.underConId == 756733
        and c.conId > 0
        and c.secType == "OPT"
        and c.symbol == c.tradingClass == "SPY"
        and c.currency == "USD"
        and c.exchange == "SMART"
        and _number(c.multiplier) == 100
        and c.lastTradeDateOrContractMonth == expiry.strftime("%Y%m%d")
        and c.right in ("C", "P")
    ):
        return None
    strike = _number(c.strike)
    if strike not in strikes or not settings.strike_min <= strike <= settings.strike_max:
        return None
    code = strike * 1000
    if code != int(code):
        return None
    expected = f"SPY{expiry:%y%m%d}{c.right}{int(code):08d}"
    if c.localSymbol.replace(" ", "") != expected:
        return None
    return expiry, strike, c.right


async def _pause(feed, seconds):
    await feed.wait(asyncio.sleep(seconds))


async def _contracts(feed, api, underlying, settings, close):
    result = await feed.wait(
        feed.ib.reqSecDefOptParamsAsync("SPY", "", "STK", underlying.conId), timeout=30
    )
    chains = [
        chain
        for chain in result
        if chain.exchange == "SMART"
        and chain.tradingClass == "SPY"
        and _number(chain.multiplier) == 100
        and chain.underlyingConId == underlying.conId
    ]
    if len(chains) != 1:
        raise FeedError("Expected a unique SMART SPY chain with a 100-share multiplier.")
    chain = chains[0]
    strikes = {_number(k) for k in chain.strikes} - {None}
    contracts, ids = {}, {}
    for expiry in sorted(settings.expiries):
        feed.verify(close)
        key = expiry.strftime("%Y%m%d")
        if key not in chain.expirations:
            raise FeedError(f"IBKR did not list SPY expiry {expiry}.")
        # Chain strikes are the union across expirations. Resolve the actual
        # contracts in one serial details request per explicit expiry.
        query = api.Option(
            symbol="SPY",
            lastTradeDateOrContractMonth=key,
            exchange="SMART",
            multiplier="100",
            currency="USD",
            tradingClass="SPY",
        )
        await _pause(feed, 1)
        details = await feed.wait(feed.ib.reqContractDetailsAsync(query), timeout=60)
        before = len(contracts)
        for detail in details:
            listing = _listing(detail, expiry, settings, strikes)
            if listing is None:
                continue
            c = detail.contract
            if listing in contracts and contracts[listing].conId != c.conId:
                raise FeedError("Conflicting IBKR IDs for the same option.")
            if c.conId in ids and ids[c.conId] != listing:
                raise FeedError("One IBKR ID matched different options.")
            contracts[listing], ids[c.conId] = c, listing
        if len(contracts) == before:
            raise FeedError(f"No verified standard SPY listings in the strike band for {expiry}.")
        if len(contracts) > _MAX_CONTRACTS:
            raise FeedError(f"Narrow the strike band or expiry list to {_MAX_CONTRACTS} contracts.")
    return dict(sorted(contracts.items()))


class _Reading:
    """Track receipt of specific fields, independent of unrelated quote updates."""

    def __init__(self, contract):
        self.contract = contract
        self.mode = None
        self.oi = self.model = None
        self.oi_time = self.model_time = None
        self.flags = set()

    def update(self, ticker):
        stamp = ticker.time
        if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
            self.flags.add("missing_receipt_time")
            return
        self.mode = ticker.marketDataType
        if self.mode not in (None, 1):
            self.flags.add("delayed_or_frozen")
        if ticker.halted in (1, 2):
            self.flags.add("halted")
        interest = ticker.callOpenInterest if self.contract.right == "C" else ticker.putOpenInterest
        if interest != self.oi:
            self.oi, self.oi_time = interest, stamp
        # ib_async replaces this immutable object for each model computation.
        if ticker.modelGreeks is not self.model:
            self.model, self.model_time = ticker.modelGreeks, stamp

    def values(self, asof, errors):
        flags = self.flags.copy()
        if self.mode != 1:
            flags.add("live_status_unverified")
        if errors - {10090, 10091}:
            flags.add("data_denied_or_delayed")
        if self.oi_time and self.oi_time > asof:
            flags.add("clock_reversal")
        oi = iv = gamma = model_spot = None
        if not flags:
            oi = _number(self.oi)
            if oi is not None and oi != int(oi):
                oi = None
            if self.model is not None and self.model_time:
                age = (asof - self.model_time).total_seconds()
                if 0 <= age <= _MAX_MODEL_SECONDS:
                    iv = _number(self.model.impliedVol) or None
                    gamma = _number(self.model.gamma)
                    model_spot = _number(self.model.undPrice) or None
                else:
                    flags.add("stale_model")
        fields = (_decimal(oi), _decimal(iv), _decimal(gamma))
        for field, value in zip(_HEADER[4:7], fields, strict=True):
            if not value:
                flags.add(f"missing_{field}")
        return fields, {
            "conId": self.contract.conId,
            "flags": sorted(flags),
            "ibkr_errors": sorted(errors),
            "market_data_type": int(self.mode) if self.mode is not None else None,
            "open_interest_received": _iso(self.oi_time),
            "model_received": _iso(self.model_time),
            "model_underlying_price": _decimal(model_spot) or None,
        }


async def _collect(feed, contracts, settings, close):
    readings = {key: _Reading(contract) for key, contract in contracts.items()}
    items = list(readings.values())
    for i in range(0, len(items), settings.batch_size):
        feed.verify(close)
        batch = items[i : i + settings.batch_size]
        for reading in batch:
            ticker = feed.ib.reqMktData(
                reading.contract, genericTickList="101", snapshot=False, regulatorySnapshot=False
            )
            ticker.updateEvent += reading.update
            await _pause(feed, _PACE_SECONDS)
        for _ in range(2 * _SETTLE_SECONDS):
            await _pause(feed, 0.5)
            if all(
                r.mode == 1
                and _number(r.oi) is not None
                and r.model is not None
                and _number(r.model.impliedVol)
                and _number(r.model.gamma) is not None
                for r in batch
            ):
                break
        for reading in batch:
            feed.ib.cancelMktData(reading.contract)
            await _pause(feed, _PACE_SECONDS)
    feed.verify(close)
    return readings


def _publish(settings, readings, feed, started, asof):
    spot = _number(feed.ticker.last)
    if not spot or asof < started:
        raise FeedError("Invalid SPY last trade or clock reversal.")
    stamp = _iso(asof)
    rows, metadata, missing_sides = [], [], []
    counts = Counter()
    for (expiry, strike, right), reading in readings.items():
        fields, audit = reading.values(asof, feed.errors[reading.contract.conId])
        for field, value in zip(_HEADER[4:7], fields, strict=True):
            counts[field] += int(bool(value))
        key = {"expiry": expiry.isoformat(), "right": right, "strike": _decimal(strike)}
        rows.append([stamp, key["expiry"], right, key["strike"], *fields, _decimal(spot)])
        metadata.append(key | audit)
        opposite = "C" if right == "P" else "P"
        if (expiry, strike, opposite) not in readings:
            missing_sides.append(key | {"right": opposite})
    partial = bool(missing_sides) or any(r["flags"] or r["ibkr_errors"] for r in metadata)
    status = "partial" if partial else "all_selected_fields_received"
    if not counts["open_interest"]:
        status = "no_open_interest_data"
    report = {
        "status": status,
        "asof": stamp,
        "started": _iso(started),
        "elapsed_seconds": (asof - started).total_seconds(),
        "underlying": "SPY",
        "underlying_conId": 756733,
        "spot": _decimal(spot),
        "spot_last_trade": _iso(feed.ticker.lastTimestamp),
        "multiplier": 100,
        "exchange": "SMART",
        "expiries": sorted(d.isoformat() for d in settings.expiries),
        "strike_min": _decimal(settings.strike_min),
        "strike_max": _decimal(settings.strike_max),
        "selected_contracts": len(rows),
        "contracts_with_data": dict(counts),
        "missing_counterparts": missing_sides,
        "max_model_age_seconds": _MAX_MODEL_SECONDS,
        "open_interest_effective_date": None,
        "coverage_scope": "Only verified listings in the selected band and expiries.",
        "contracts": metadata,
    }
    with settings.audit.open("x", encoding="utf-8") as audit_file:
        json.dump(report, audit_file, indent=2, allow_nan=False)
        audit_file.write("\n")
    with settings.output.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(_HEADER)
        writer.writerows(rows)
    print(
        f"{status}. Open interest on {counts['open_interest']} of {len(rows)} listings. "
        f"Check {settings.audit}.",
        file=sys.stderr,
    )
    return report


async def capture(settings: Settings, api, schedule):
    for path in (settings.output, settings.audit):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Choose a new filename. {path} already exists.")
    if not settings.output.parent.is_dir():
        raise FileNotFoundError("Create the output directory first.")
    started = spy._now()
    close = _window(schedule, settings, started)
    ib = api.IB()
    feed = _OptionFeed(ib)
    try:
        underlying = await spy._connect(feed, api, settings, require_shares=False)
        await feed.require_live(underlying)
        contracts = await _contracts(feed, api, underlying, settings, close)
        readings = await _collect(feed, contracts, settings, close)
        return _publish(settings, readings, feed, started, spy._now())
    finally:
        # Also ends outstanding market data subscriptions on an interrupted batch.
        ib.disconnect()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new snapshot CSV")
    parser.add_argument(
        "--expiry",
        action="append",
        required=True,
        metavar="YYYY-MM-DD",
        help="repeat for additional expirations",
    )
    parser.add_argument("--strike-min", required=True)
    parser.add_argument("--strike-max", required=True)
    parser.add_argument("--max-days", type=int, default=Settings.max_days)
    parser.add_argument("--batch-size", type=int, default=Settings.batch_size)
    parser.add_argument("--port", type=int, choices=(7497, 4002), default=Settings.port)
    parser.add_argument("--client-id", type=int, default=Settings.client_id)
    args = vars(parser.parse_args(argv))
    try:
        args["expiries"] = tuple(date.fromisoformat(d) for d in args.pop("expiry"))
        for field in ("strike_min", "strike_max"):
            args[field] = Decimal(args[field])
        settings = Settings(**args)
    except InvalidOperation:
        parser.error("Expected decimal strikes in USD.")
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
        report = asyncio.run(capture(settings, ib_async, xcals.get_calendar("XNYS").schedule))
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError, ib_async.RequestError) as exc:
        print(f"Snapshot stopped. {exc or type(exc).__name__}", file=sys.stderr)
        return 1
    return 1 if report["status"] == "no_open_interest_data" else 0


if __name__ == "__main__":
    raise SystemExit(main())
