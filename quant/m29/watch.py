"""Observe an existing hypothetical SPY stop in a local event log. No orders or fills."""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc

NY = ZoneInfo("America/New_York")
ONE_SECOND = timedelta(seconds=1)


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("Expected an ISO timestamp with UTC offset")
    ts = datetime.fromisoformat(value)
    if ts.utcoffset() is None:
        raise ValueError("Timestamp requires a UTC offset")
    return ts.astimezone(UTC)


def _price(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError("Expected a finite positive USD price")
    return float(value)


def _deadline(start):
    day = start.astimezone(NY).date()
    cal = xc.get_calendar("XNYS", start=day - timedelta(days=3), end=day + timedelta(days=3))
    if not cal.is_session(day):
        raise ValueError("Expected an XNYS session")
    opened = cal.session_open(day).to_pydatetime()
    closed = cal.session_close(day).to_pydatetime()
    deadline = closed - timedelta(minutes=1)
    if closed - opened != timedelta(minutes=390) or not opened <= start < deadline:
        raise ValueError("Stop activation must precede the deadline on a full regular session")
    return deadline


class StopObserver:
    """One fixed threshold from an already established position. First touch latches."""

    def __init__(self, *, side, stop, activated_at):
        if side not in ("long", "short"):
            raise ValueError("Expected long or short")
        self.side = side
        self.stop = _price(stop)
        self.start = _instant(activated_at)
        self.deadline = _deadline(self.start)
        self.last_event = None
        self.last_receipt = None
        self.triggered = False

    def observe(self, mark):
        """Process one quote or last price in actual receipt order, without interpolation."""
        if self.triggered:
            raise ValueError("This threshold has already triggered")
        if not isinstance(mark, dict) or not {"event_at", "received_at"} <= mark.keys():
            raise ValueError("Supply event_at and received_at for each observation")
        event = _instant(mark["event_at"])
        receipt = _instant(mark["received_at"])
        if not self.start <= event <= receipt < self.deadline:
            raise ValueError("Pre-activation, future or post-deadline timestamp")
        if receipt - event > ONE_SECOND:
            raise ValueError("Stale observation more than one second old")
        if self.last_event is not None and (
            event <= self.last_event or receipt < self.last_receipt
        ):
            raise ValueError("Duplicate or out-of-order timestamp")
        fields = mark.keys() - {"event_at", "received_at"}
        if fields == {"last"}:
            basis = "last"
            price = _price(mark[basis])
        elif fields == {"bid", "ask"}:
            if _price(mark["bid"]) > _price(mark["ask"]):
                raise ValueError("Crossed quote")
            basis = "bid" if self.side == "long" else "ask"
            price = float(mark[basis])
        else:
            raise ValueError("Expected either last or both bid and ask")

        event_gap = event - (self.last_event or self.start)
        receipt_gap = receipt - (self.last_receipt or self.start)
        self.last_event, self.last_receipt = event, receipt
        self.triggered = price <= self.stop if self.side == "long" else price >= self.stop
        return dict(
            event_at=event.isoformat(),
            received_at=receipt.isoformat(),
            basis=basis,
            observed=price,
            stop=self.stop,
            side=self.side,
            triggered=self.triggered,
            age_seconds=(receipt - event).total_seconds(),
            event_gap_seconds=event_gap.total_seconds(),
            receipt_gap_seconds=receipt_gap.total_seconds(),
            gap=max(event_gap, receipt_gap) > ONE_SECOND,
        )


def replay(path, *, side, stop, activated_at):
    """Read a regular JSONL file through the first observation at or beyond the stop."""
    if not Path(path).is_file():
        raise ValueError("Expected a regular local event file")
    observer = StopObserver(side=side, stop=stop, activated_at=activated_at)
    count = gaps = 0
    last = None
    with Path(path).open(encoding="utf-8") as source:
        for i, line in enumerate(source, 1):
            try:
                last = observer.observe(json.loads(line))
            except ValueError as exc:
                raise ValueError(f"Line {i} rejected: {exc}") from exc
            count += 1
            gaps += int(last["gap"])
            if observer.triggered:
                break
    return dict(
        mode="offline_observer",
        events=count,
        gaps=gaps,
        last_observation=last,
        status="trigger_observed"
        if observer.triggered
        else ("no_touch_observed" if count else "empty"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="time-ordered local JSONL observations")
    parser.add_argument("--side", required=True, choices=("long", "short"))
    parser.add_argument("--stop", required=True, type=float, help="fixed USD trigger")
    parser.add_argument("--activated-at", required=True, help="ISO timestamp with UTC offset")
    args = parser.parse_args()
    try:
        print(json.dumps(replay(**vars(args)), indent=2, allow_nan=False))
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
