"""Match scheduled SPY entries and exits to observed SPY and ES last prices.

Both files use offset-free New York clock labels. The first observation in
[scheduled, scheduled + 6s] wins even if stale. MES uses the observed ES move.
"""

from bisect import bisect_right
from dataclasses import dataclass
from numbers import Integral
from pathlib import Path

import numpy as np
import pandas as pd

from .sp_setup import clock
from .sp_study import comparison, money, spy_cash

_SECOND = np.timedelta64(1, "s")
_CHUNK = 250_000


@dataclass(frozen=True)
class _Print:
    value: float | int | None = None
    lag: int | None = None
    unchanged: int | None = None

    @property
    def status(self):
        if self.value is None:
            return "missing"
        return "stale" if self.unchanged >= 60 else "matched"


def _schedule(trade):
    side, enter, exit_at = trade["side"], trade["enter_minute"], trade["exit_minute"]
    if (
        any(not isinstance(x, Integral) or isinstance(x, bool) for x in (side, enter, exit_at))
        or side not in (-1, 1)
        or not 0 <= enter < exit_at < 390
    ):
        raise ValueError("Invalid trade side or regular-session minutes")
    return tuple(np.datetime64(f"{trade['date']}T{clock(i)}:00", "s") for i in (enter, exit_at))


def _match(path: Path, field: str, targets: list) -> dict:
    """Stream sorted observations and carry equal-price runs across chunk boundaries."""
    result = dict.fromkeys(targets, _Print())
    if not targets:
        return result
    first = 0
    last = last_day = last_value = last_start = None
    dtype = {field: "int64" if field == "es_ticks" else "float64"}
    with pd.read_csv(path, dtype=dtype, chunksize=_CHUNK) as reader:
        for frame in reader:
            if list(frame.columns) != ["timestamp", field] or not isinstance(
                frame.index, pd.RangeIndex
            ):
                raise ValueError(f"{path} requires timestamp,{field}")
            if frame.empty:
                continue
            stamps = pd.to_datetime(frame.timestamp, format="%Y-%m-%d %H:%M:%S")
            t = stamps.to_numpy(dtype="datetime64[s]")
            p = frame[field].to_numpy()
            if np.isnat(t).any() or np.any(t[1:] <= t[:-1]) or (last is not None and t[0] <= last):
                raise ValueError(f"{path} requires strictly increasing timestamps")
            if not np.isfinite(p).all() or np.any(p <= 0):
                raise ValueError(f"{path} requires finite positive {field}")

            # Measure elapsed time since the first equal observation, using
            # only rows through the chosen print. Reset at each new date.
            day = t.astype("datetime64[D]")
            changed = np.flatnonzero(np.r_[True, (day[1:] != day[:-1]) | (p[1:] != p[:-1])])
            starts = t[changed]
            if last is not None and day[0] == last_day and p[0] == last_value:
                starts[0] = last_start
            last, last_day, last_value, last_start = t[-1], day[-1], p[-1], starts[-1]

            end = bisect_right(targets, last, lo=first)
            for when in targets[first:end]:
                i = t.searchsorted(when)
                lag = int((t[i] - when) // _SECOND)
                if lag <= 6:
                    start = starts[changed.searchsorted(i, side="right") - 1]
                    result[when] = _Print(p[i].item(), lag, int((t[i] - start) // _SECOND))
            first = end
    return result


def _record_prints(record, symbol, times, pair):
    unit = "ticks" if symbol == "es" else "price"
    for leg, when, obs in zip(("entry", "exit"), times, pair):
        key = f"{symbol}_{leg}"
        actual = str(when + obs.lag * _SECOND) if obs.lag is not None else None
        record[key + "_timestamp_et"] = actual
        record[key + "_" + unit] = obs.value
        record[key + "_lag_seconds"] = obs.lag
        record[key + "_unchanged_seconds"] = obs.unchanged
        record[key + "_status"] = obs.status
    # Missing takes precedence for a mixed pair. Both leg reasons remain visible.
    states = {obs.status for obs in pair}
    status = next(s for s in ("missing", "stale", "matched") if s in states)
    record[symbol + "_status"] = status
    return status == "matched"


def _record_trade(trade, times, spy, es):
    side = int(trade["side"])
    record = dict(
        date=trade["date"],
        side=side,
        scheduled_entry_et=str(times[0]),
        scheduled_exit_et=str(times[1]),
        minute_gross=trade["gross"],
        minute_net=trade["net"],
    )
    for asset in ("spy", "es", "mes"):
        for field in ("gross", "net", "stress_net"):
            record[f"{asset}_{field}"] = None

    if _record_prints(record, "spy", times, spy):
        entry, exit_at = (obs.value for obs in spy)
        cash = spy_cash(entry, exit_at, side)
        record.update(
            spy_gross=cash["gross"],
            spy_net=cash["net"],
            spy_stress_net=spy_cash(entry, exit_at, side, friction=0.02)["net"],
        )
    if _record_prints(record, "es", times, es):
        move_ticks = side * (es[1].value - es[0].value)
        # One quarter-point tick. Charge costs for both entry and exit.
        for asset, tick, fee in (("es", 12.50, 2.24), ("mes", 1.25, 0.61)):
            gross = move_ticks * tick
            record[asset + "_gross"] = gross
            record[asset + "_net"] = money(gross - 2 * (tick + fee))
            record[asset + "_stress_net"] = money(gross - 2 * (2 * tick + fee))
    return record


def _row(name, records, asset, description, unit="100 SPY", *, stress=False):
    field = "_stress_net" if stress else "_net"
    trades = [dict(gross=r[asset + "_gross"], net=r[asset + field]) for r in records]
    return comparison(name, trades, description, unit)


def compare(trades: list[dict], spy_path: Path, es_path: Path) -> dict:
    """Audit every scheduled trade and compare costs only on available pairs."""
    schedules = [_schedule(trade) for trade in trades]
    targets = sorted({when for times in schedules for when in times})
    spy = _match(spy_path, "spy_price", targets)
    es = _match(es_path, "es_ticks", targets)
    ledger = [
        _record_trade(trade, times, [spy[t] for t in times], [es[t] for t in times])
        for trade, times in zip(trades, schedules)
    ]
    shares = [r for r in ledger if r["spy_status"] == "matched"]
    futures = [r for r in ledger if r["es_status"] == "matched"]
    both = [r for r in shares if r["es_status"] == "matched"]
    coverage = dict(total=len(ledger), both=len(both))
    for symbol in ("spy", "es"):
        for state in ("matched", "missing", "stale"):
            coverage[f"{symbol}_{state}"] = sum(r[symbol + "_status"] == state for r in ledger)

    rows = [
        _row("SPY opens on SPY matches", shares, "minute", "Minute opens on the SPY sample."),
        _row("SPY snapshots", shares, "spy", "Observed SPY with one cent per fill plus fees."),
        _row("SPY extra cent", shares, "spy", "Two cents per fill plus fees.", stress=True),
        _row("SPY opens on ES matches", futures, "minute", "Minute opens on the ES sample."),
        _row("SPY on joint matches", both, "spy", "Both SPY and ES snapshots available."),
        _row("ES snapshots", futures, "es", "One tick and USD 2.24 per fill.", "1 ES"),
        _row(
            "ES extra tick", futures, "es", "Two ticks and USD 2.24 per fill.", "1 ES", stress=True
        ),
        _row(
            "MES via ES", futures, "mes", "ES prices with one tick and USD 0.61 per fill.", "1 MES"
        ),
        _row(
            "MES extra tick",
            futures,
            "mes",
            "ES prices with two ticks and USD 0.61 per fill.",
            "1 MES",
            stress=True,
        ),
    ]
    return dict(rows=rows, ledger=ledger, coverage=coverage)
