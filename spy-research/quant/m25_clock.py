"""Closing-window diagnostics only. No raw bars, alternate routing or inferred fills."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from . import m21_clock

NOVAK = "ca8a16154450fbfc420dd4e0fe768869529a3fd3bbf7cb66af5ba34a965f2464"
SPY = {
    "spy.csv.gz": "371ed38b698322bd0119f2de34a984da524145b356c4dc8578dedc4db9406dc8",
    "spy-2026.csv.gz": "efddd387aac5bcff94c2fdfc48c48012666dac1975b2567dd5d5fdfc0d9d2bb1",
}
KEY = ["date", "s"]
DELAYS = (6, 12)


def _pinned(path, expected):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("Closing-window source digest differs")


def _contracts():
    # V18 chose the MES expiry from the preceding observed session's ES volume leader.
    panel = pd.read_csv(
        "artifacts/model18/passive.csv.gz", usecols=["date", "symbol"]
    ).drop_duplicates()
    if (
        len(panel) != 259
        or panel.date.duplicated().any()
        or not panel.symbol.str.fullmatch(r"MES[HMUZ][0-9]").all()
    ):
        raise ValueError("Invalid dated futures calendar")
    return dict(zip(panel.date, panel.symbol, strict=True))


def _minutes(dated, contracts):
    """Same-expiry ES and MES changes between two dated minute-bar endpoints."""
    _pinned(dated, NOVAK)
    tape = pd.read_csv(dated, usecols=["ts_event", "symbol", "open", "close"])
    stamps = pd.to_datetime(tape.ts_event, utc=True).dt.tz_convert("America/New_York")
    mask = (stamps.dt.hour == 15) & stamps.dt.minute.isin([30, 59])
    selected = tape[mask].copy()
    selected["date"] = stamps[mask].dt.strftime("%Y-%m-%d")
    selected["minute"] = stamps[mask].dt.minute
    bars = selected.set_index(["date", "symbol", "minute"], verify_integrity=True)

    def move(day, symbol):
        a, b = (day, symbol, 30), (day, symbol, 59)
        if a not in bars.index or b not in bars.index:
            return None
        change = (bars.at[b, "close"] - bars.at[a, "open"]) * 4
        return m21_clock._integer(change)

    return {
        day: dict(es=move(day, symbol[1:]), mes=move(day, symbol))
        for day, symbol in contracts.items()
    }


def _spy(data, events):
    """Use the 15:28 minute close, released before the earliest closing decision."""
    wanted = {day + " 15:28:00" for day in events.date}
    wanted.update(day + " 15:59:00" for day in events.prev_date)
    prices = {}
    for file, digest in SPY.items():
        path = data / file
        _pinned(path, digest)
        for frame in pd.read_csv(path, usecols=["timestamp", "close"], chunksize=250000):
            for ts, p in frame[frame.timestamp.isin(wanted)].itertuples(index=False, name=None):
                if ts in prices or not np.isfinite(p) or p <= 0:
                    raise ValueError("Invalid SPY close reference")
                prices[ts] = p
    result = {}
    for e in events.itertuples():
        a = prices.get(e.prev_date + " 15:59:00")
        b = prices.get(e.date + " 15:28:00")
        result[e.date] = None if a is None or b is None else int(np.sign(b - a))
    return result


def _inputs(events, scores, paths):
    merged = events[[*KEY, "prev_date", "d", "mark", "prev_mark"]].merge(
        scores[[*KEY, "full_side"]], on=KEY, validate="1:1"
    )
    if (
        len(merged) != len(events)
        or len(merged) != len(scores)
        or merged.date.duplicated().any()
        or not merged.s.between(77380, 77389).all()
        or not merged.prev_date.lt(merged.date).all()
        or not merged.d.eq(merged.full_side).all()
        or not merged.d.eq(np.sign(merged.mark - merged.prev_mark)).all()
    ):
        raise ValueError("Inconsistent pressure signal or calendar")
    cols = [*m21_clock.KEY, "entry_s", "entry", "endpoint_s", "endpoint"]
    legs = m21_clock._index(paths[cols])
    if set(legs) != {
        (r.date, r.s, d, lag) for r in merged.itertuples() for d in (-1, 1) for lag in DELAYS
    }:
        raise ValueError("Expected both directions and delays at each clock")
    return merged.sort_values("date"), legs


def _endpoints(row, lag, legs, *, horizon=1800):
    if horizon not in (1800, 7200):
        raise ValueError("Unsupported time exit")
    path = legs[row.date, row.s, row.d or 1, lag]
    entry, p, exit_s, q = (
        m21_clock._integer(path[key]) for key in ("entry_s", "entry", "endpoint_s", "endpoint")
    )
    if (exit_s is None) != (q is None):
        raise ValueError("Incomplete endpoint")
    if q is None:
        return None
    if (
        entry is None
        or p is None
        or not (
            row.s + lag <= entry <= row.s + lag + 9
            and row.s + horizon <= exit_s <= row.s + horizon + 9 < 79200
        )
    ):
        raise ValueError("Invalid time exit stamps")
    return dict(entry_s=entry, endpoint_s=exit_s, original=q - p)


def _seconds(data, event, source, legs, *, horizon=1800):
    tape = m21_clock._seconds(data, event.date, *source)
    t = tape[:, 0]
    result = {}
    for lag in DELAYS:
        pair = _endpoints(event, lag, legs, horizon=horizon)
        if pair is not None:
            a, b = t.searchsorted([pair["entry_s"], pair["endpoint_s"]])
            for k, col in (("es", 1), ("mes", 3)):
                value = None
                if (
                    b < len(t)
                    and t[a] == pair["entry_s"]
                    and t[b] == pair["endpoint_s"]
                    and np.isfinite(tape[[a, b], col]).all()
                ):
                    value = int(4 * (tape[b, col] - tape[a, col]))
                pair[k] = value
        result[str(lag)] = pair
    return result


def _pairs(cases, left, right):
    pairs = [
        (d * x[left], d * x[right])
        for d, x in cases
        if x is not None and x[left] is not None and x[right] is not None
    ]
    change = [a - b for a, b in pairs]
    return dict(
        signals=len(cases),
        matched=len(pairs),
        missing=len(cases) - len(pairs),
        changed=sum(x != 0 for x in change),
        left_ticks=sum(a for a, b in pairs) if pairs else None,
        right_ticks=sum(b for a, b in pairs) if pairs else None,
        sum_abs_ticks=sum(map(abs, change)) if pairs else None,
        delta_ticks=sum(change) if pairs else None,
    )


def _summary(rows, contracts, calendar):
    signals = [r for r in rows if r["d"]]
    spy = [r for r in signals if r["spy_side"] is not None]
    dated = [r for r in rows if r["dated"] is not None]
    fine = [r for r in rows if r["seconds"] is not None]
    seconds = {}
    for lag in ("6", "12"):
        group = [(r["d"], r["seconds"][lag]) for r in fine if r["d"]]
        pilot = [
            (r["d"], r["seconds"][lag])
            for r in fine
            if r["d"] and calendar[r["date"]][0] == "pilot"
        ]
        seconds[lag] = dict(
            es_minus_original=_pairs(group, "es", "original"),
            mes_minus_es=_pairs(pilot, "mes", "es"),
        )
    return dict(
        dates=len(rows),
        signals=len(signals),
        spy=dict(
            matched=len(spy),
            missing=len(signals) - len(spy),
            same=sum(r["spy_side"] == r["d"] for r in spy),
            opposite=sum(r["spy_side"] == -r["d"] for r in spy),
            neutral=sum(r["spy_side"] == 0 for r in spy),
        ),
        dated=dict(
            registered=len(contracts),
            dates=len(dated),
            mes_minus_es=_pairs([(r["d"], r["dated"]) for r in dated if r["d"]], "mes", "es"),
        ),
        seconds=dict(registered=len(calendar), dates=len(fine), by_delay=seconds),
    )


def verify(report, events, scores, paths):
    """Check membership and movements against the published pressure clocks and paths."""
    events, legs = _inputs(events, scores, paths)
    contracts, calendar = _contracts(), m21_clock._calendar()
    for event, row in zip(events.itertuples(), report["rows"], strict=True):
        day = event.date
        if (
            (row["date"], row["s"], row["d"]) != (day, event.s, event.d)
            or row["spy_side"] not in (-1, 0, 1, None)
            or (row["dated"] is not None) != (day in contracts)
            or (row["seconds"] is not None) != (day in calendar)
        ):
            raise ValueError("Clock record differs from registered inputs")
        values = []
        if day in contracts:
            values.append(row["dated"])
        if day in calendar:
            for lag in DELAYS:
                expected = _endpoints(event, lag, legs)
                observed = row["seconds"][str(lag)]
                if (expected is None) != (observed is None) or (
                    expected is not None and any(observed[k] != v for k, v in expected.items())
                ):
                    raise ValueError("Original endpoint changed")
                if observed is not None:
                    if observed["mes"] is not None and (
                        observed["es"] is None or calendar[day][0] != "pilot"
                    ):
                        raise ValueError("Unexpected paired MES prices")
                    values.append(observed)
        for pair in values:
            for key in ("es", "mes"):
                if pair[key] is not None and type(pair[key]) is not int:
                    raise ValueError("Expected trade moves in whole ticks")
    if report["summary"] != _summary(report["rows"], contracts, calendar):
        raise ValueError("Closing summary differs from paired records")


def audit(events, scores, paths, data=Path("data"), *, dated=None):
    """Pressure direction frozen. Timed price changes ignore all stops and admission limits."""
    data = Path(data)
    events, legs = _inputs(events, scores, paths)
    contracts, calendar = _contracts(), m21_clock._calendar()
    minute = _minutes(data / "tednovak.zip" if dated is None else Path(dated), contracts)
    spy = _spy(data, events)
    rows = []
    for event in events.itertuples():
        day = event.date
        rows.append(
            dict(
                date=day,
                s=int(event.s),
                d=int(event.d),
                spy_side=spy[day],
                dated=minute.get(day),
                seconds=_seconds(data, event, calendar[day], legs) if day in calendar else None,
            )
        )
    result = dict(
        evidence="Price sensitivity only. No stop ordering, funding, commissions or fills.",
        rows=rows,
        summary=_summary(rows, contracts, calendar),
    )
    verify(result, events, scores, paths)
    return result
