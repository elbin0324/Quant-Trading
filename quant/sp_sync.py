"""Stream the three aligned Eastern-time snapshot CSVs described in docs/snapshots.md."""

from collections.abc import Iterator
from contextlib import ExitStack
from io import FileIO
from pathlib import Path

import numpy as np
import pandas as pd

_FILES = (("spy-seconds.csv", "spy_price"), ("es.csv", "es_ticks"), ("nq.csv", "nq_ticks"))
_CHUNK = 32_768
_SECOND = np.timedelta64(1, "s")


class _SnapshotFile(FileIO):
    # The pandas C parser can drop extra fields on the first row of a later chunk.
    # These two-column files never have embedded commas. Check across reads too.
    _non_delimiters = bytes(i for i in range(256) if i not in b",\n")
    _last = b""

    def read(self, size=-1):
        block = super().read(size)
        separators = self._last + block.translate(None, self._non_delimiters)
        if b",," in separators or b"\0" in block:
            raise ValueError(f"Malformed snapshot row in {self.name}")
        self._last = separators[-1:]
        return block


def _prices(frame, field):
    if list(frame.columns) != ["timestamp", field] or not isinstance(frame.index, pd.RangeIndex):
        raise ValueError(f"Expected timestamp,{field}")
    prices = frame[field].to_numpy()
    kinds = "iuf" if field == "spy_price" else "iu"
    if len(prices) and (
        prices.dtype.kind not in kinds or not np.isfinite(prices).all() or (prices <= 0).any()
    ):
        raise ValueError(f"Invalid {field}, expected positive prices and integer futures ticks")
    return prices


def sessions(directory: Path) -> Iterator[tuple[str, np.ndarray]]:
    """Yield each observed ISO date and rows of seconds since 09:30, SPY $, ES and NQ points."""
    previous = day = None
    parts = []
    with ExitStack() as stack:
        readers = []
        for name, _ in _FILES:
            source = stack.enter_context(_SnapshotFile(directory / name))
            reader = pd.read_csv(source, chunksize=_CHUNK, skip_blank_lines=False)
            readers.append(stack.enter_context(reader))
        for frames in zip(*readers, strict=True):
            spy, es, nq = [_prices(frame, field) for frame, (_, field) in zip(frames, _FILES)]
            labels = frames[0].timestamp
            if any(not labels.equals(frame.timestamp) for frame in frames[1:]):
                raise ValueError("SPY, ES and NQ timestamps must match exactly")
            if labels.empty:
                continue
            if (
                labels.dtype.kind != "O"
                or not labels.str.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", na=False).all()
            ):
                raise ValueError("Expected Eastern timestamps in YYYY-MM-DD HH:MM:SS format")
            times = labels.to_numpy(dtype="datetime64[s]")
            if (times[1:] <= times[:-1]).any() or (previous is not None and times[0] <= previous):
                raise ValueError("Timestamps must be strictly increasing")
            previous = times[-1]
            dates = times.astype("datetime64[D]")
            seconds = (times - dates) // _SECOND - 34_200
            if (seconds < 0).any() or (seconds > 23_400).any():
                raise ValueError("Expected observations from 09:30 through 16:00 ET")
            rows = np.column_stack((seconds, spy, es / 4, nq / 4))
            breaks = np.flatnonzero(dates[1:] != dates[:-1]) + 1
            for start, end in zip(np.r_[0, breaks], np.r_[breaks, len(rows)]):
                if parts and dates[start] != day:
                    yield str(day), np.concatenate(parts)
                    parts.clear()
                day = dates[start]
                parts.append(rows[start:end])
    if parts:
        yield str(day), np.concatenate(parts)
