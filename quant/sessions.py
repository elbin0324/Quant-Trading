"""MNQ session windows for replay and paper trading.

The weekly template alone has no holiday, early close, contract expiration or
unscheduled halt information. Use an exchange-verified allowlist for the dates
and contract in question. Its rows can only narrow the weekly template.
The trade date always follows the regular 17:00 Chicago rollover, even
when a holiday changes the exchange's trade date. Omit those sessions.
"""

import csv
import re
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

_CHICAGO = ZoneInfo("America/Chicago")
_OPEN = time(17)
_CLOSE = time(16)
# Conservatively exclude the equity index pause even on dates without a halt.
_PAUSE = time(15, 15)
_RESUME = time(15, 30)
_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Window:
    """One continuous [start, end) interval in UTC with its Chicago trade date."""

    start: datetime
    end: datetime
    trade_date: date


def _weekly(at: datetime) -> Window | None:
    local = at.astimezone(_CHICAGO)
    clock = local.time()
    if _CLOSE <= clock < _OPEN or _PAUSE <= clock < _RESUME:
        return None
    day = local.date() + _DAY if clock >= _OPEN else local.date()
    if day.weekday() >= 5:
        return None

    if _RESUME <= clock < _CLOSE:
        start = datetime.combine(day, _RESUME, _CHICAGO)
        end = datetime.combine(day, _CLOSE, _CHICAGO)
    else:
        start = datetime.combine(day - _DAY, _OPEN, _CHICAGO)
        end = datetime.combine(day, _PAUSE, _CHICAGO)
    return Window(start.astimezone(UTC), end.astimezone(UTC), day)


# datetime.fromisoformat alone can silently normalize invalid offset minutes
# and truncate excess fractional digits, potentially widening an interval.
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?"
    r"(Z|[+-]\d{2}:?[0-5]\d)"
)


def _timestamp(value: str) -> datetime:
    if not _TIMESTAMP.fullmatch(value):
        raise ValueError("expected an ISO timestamp with Z or a numeric UTC offset")
    return datetime.fromisoformat(value).astimezone(UTC)


class Sessions:
    """Find MNQ windows using weekly hours, optionally restricted by a CSV."""

    def __init__(self) -> None:
        self._starts: tuple[datetime, ...] = ()
        self._ends: tuple[datetime, ...] = ()
        self._last: Window | None = None

    @classmethod
    def from_csv(cls, path: str | Path) -> "Sessions":
        """Read a start,end header and sorted, disjoint ISO timestamp pairs.

        Each timestamp needs an explicit UTC offset or Z. Outside the listed
        intervals the market is treated as closed, including after the last row.
        """
        starts: list[datetime] = []
        ends: list[datetime] = []
        with open(path, encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream, strict=True)
            try:
                if next(rows, None) != ["start", "end"]:
                    raise ValueError("expected CSV header start,end")
                for row in rows:
                    if len(row) != 2:
                        raise ValueError("expected two session timestamps")
                    start, end = (_timestamp(value.strip()) for value in row)
                    if end <= start:
                        raise ValueError("end must be after start")
                    if ends and start < ends[-1]:
                        raise ValueError("sessions must be sorted and may not overlap")
                    starts.append(start)
                    ends.append(end)
            except (csv.Error, ValueError, OverflowError) as exc:
                raise ValueError(f"{path} line {rows.line_num} - {exc}") from exc
        if not starts:
            raise ValueError(f"{path} contains no session intervals")
        result = cls()
        result._starts = tuple(starts)
        result._ends = tuple(ends)
        return result

    def window(self, at: datetime) -> Window | None:
        """Return the allowed interval containing an aware timestamp, if any."""
        if not isinstance(at, datetime) or at.utcoffset() is None:
            raise ValueError("session lookup requires a timezone-aware datetime")
        at = at.astimezone(UTC)
        # Ordered replays can reuse a window for every tick until its close.
        last = self._last
        if last is not None and last.start <= at < last.end:
            return last
        if self._starts:
            index = bisect_right(self._starts, at) - 1
            if index < 0 or at >= self._ends[index]:
                return None
        window = _weekly(at)
        if window is not None and self._starts:
            window = Window(
                max(window.start, self._starts[index]),
                min(window.end, self._ends[index]),
                window.trade_date,
            )
        self._last = window
        return window
