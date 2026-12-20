"""Overnight sensitivity on fixed NQ-flow decisions. No registration or order changes."""

from pathlib import Path

import pandas as pd

from . import m21_clock, m25_clock

KEY = ["date", "s"]
HORIZON = 7200
EVIDENCE = "Trade marks only. No ES flow classification, stop ordering, fees, funding or fills."


def _minutes(dated, contracts):
    """Dated endpoints on a fixed expiry. No fallback to other minutes or contracts."""
    m25_clock._pinned(dated, m25_clock.NOVAK)
    tape = pd.read_csv(dated, usecols=["ts_event", "symbol", "open", "close"])
    stamps = pd.to_datetime(tape.ts_event, utc=True).dt.tz_convert("America/New_York")
    minute = stamps.dt.hour * 60 + stamps.dt.minute
    # 01:30 open through 03:29 close. Price-control closes at 15:14 and 16:14.
    mask = minute.isin([90, 209, 914, 974])
    selected = tape[mask].copy()
    selected["date"] = stamps[mask].dt.strftime("%Y-%m-%d")
    selected["minute"] = minute[mask]
    bars = selected.set_index(["date", "symbol", "minute"], verify_integrity=True)

    def move(day, symbol, a, b, field):
        i, j = (day, symbol, a), (day, symbol, b)
        if i not in bars.index or j not in bars.index:
            return None
        return m21_clock._integer(4 * (bars.at[j, "close"] - bars.at[i, field]))

    overnight = {}
    previous = {}
    for day, mes in contracts.items():
        es = mes[1:]
        overnight[day] = dict(
            es=move(day, es, 90, 209, "open"), mes=move(day, mes, 90, 209, "open")
        )
        change = move(day, es, 914, 974, "close")
        previous[day] = int(change < 0) if change is not None else None
    return overnight, previous


def _inputs(events, scores, paths):
    cols = [*KEY, "prev_date", "d", "open_side", "open_s", "prev_s", "open_mark", "prev_mark"]
    merged = events[cols].merge(scores[[*KEY, "full_side"]], on=KEY, validate="1:1")
    if (
        len(merged) != len(events)
        or len(merged) != len(scores)
        or merged.date.duplicated().any()
        or not merged.s.between(27000, 27009).all()
        or not merged.open_s.between(76494, 76500).all()
        or not merged.prev_s.between(80094, 80099).all()
        or (merged[["s", "open_s", "prev_s"]] % 1).any().any()
        or not merged.prev_date.lt(merged.date).all()
        or not merged.d.isin([0, 1]).all()
        or not merged.d.eq(merged.full_side).all()
        or not merged.open_side.eq(merged.prev_mark.lt(merged.open_mark)).all()
    ):
        raise ValueError("Inconsistent overnight decisions")
    cols = [*m21_clock.KEY, "entry_s", "entry", "endpoint_s", "endpoint"]
    legs = m21_clock._index(paths[cols])
    if set(legs) != {
        (r.date, r.s, side, lag)
        for r in merged.itertuples()
        for side in (-1, 1)
        for lag in m25_clock.DELAYS
    }:
        raise ValueError("Expected four path keys per overnight decision")
    return merged.sort_values("date"), legs


def _summary(rows, contracts, calendar):
    dated = [r for r in rows if r["dated"] is not None]
    prior = [r for r in rows if r["prev_date"] in contracts]
    observed = [r for r in prior if r["dated_drop"] is not None]
    fine = [r for r in rows if r["seconds"] is not None]
    by_delay = {}
    for lag in ("6", "12"):
        group = [(1, r["seconds"][lag]) for r in fine if r["d"]]
        pilot = [
            (1, r["seconds"][lag]) for r in fine if r["d"] and calendar[r["date"]][0] == "pilot"
        ]
        by_delay[lag] = dict(
            es_minus_original=m25_clock._pairs(group, "es", "original"),
            mes_minus_es=m25_clock._pairs(pilot, "mes", "es"),
        )
    return dict(
        dates=len(rows),
        signals=sum(r["d"] for r in rows),
        prior_es_control=dict(
            dates=len(prior),
            matched=len(observed),
            missing=len(prior) - len(observed),
            same=sum(r["dated_drop"] == r["open_side"] for r in observed),
            changed=sum(r["dated_drop"] != r["open_side"] for r in observed),
        ),
        dated=dict(
            registered=len(contracts),
            dates=len(dated),
            mes_minus_es=m25_clock._pairs([(1, r["dated"]) for r in dated if r["d"]], "mes", "es"),
        ),
        seconds=dict(registered=len(calendar), dates=len(fine), by_delay=by_delay),
    )


def _id(event):
    return dict(
        date=event.date,
        prev_date=event.prev_date,
        open_s=int(event.open_s),
        prev_s=int(event.prev_s),
        s=int(event.s),
        d=int(event.d),
        open_side=int(event.open_side),
    )


def verify(report, events, scores, paths):
    """Recheck date, eligibility, original stamps and published arithmetic without private prices."""
    events, legs = _inputs(events, scores, paths)
    contracts, calendar = m25_clock._contracts(), m21_clock._calendar()
    for event, row in zip(events.itertuples(), report["rows"], strict=True):
        day = event.date
        if (
            any(row[k] != v for k, v in _id(event).items())
            or row["dated_drop"] not in (0, 1, None)
            or (event.prev_date not in contracts and row["dated_drop"] is not None)
            or (row["dated"] is not None) != (day in contracts)
            or (row["seconds"] is not None) != (day in calendar)
        ):
            raise ValueError("Clock record differs from registered overnight inputs")
        values = [row["dated"]] if day in contracts else []
        if day in calendar:
            for lag in m25_clock.DELAYS:
                expected = m25_clock._endpoints(event, lag, legs, horizon=HORIZON)
                observed = row["seconds"][str(lag)]
                if (expected is None) != (observed is None) or (
                    expected is not None and any(observed[k] != v for k, v in expected.items())
                ):
                    raise ValueError("Original overnight endpoint changed")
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
    if report["evidence"] != EVIDENCE or report["summary"] != _summary(
        report["rows"], contracts, calendar
    ):
        raise ValueError("Overnight summary differs from paired records")


def audit(events, scores, paths, data=Path("data"), *, dated=None):
    """Keep NQ classification and account decisions separate from transaction comparisons."""
    data = Path(data)
    events, legs = _inputs(events, scores, paths)
    contracts, calendar = m25_clock._contracts(), m21_clock._calendar()
    minute, prior = _minutes(data / "tednovak.zip" if dated is None else Path(dated), contracts)
    rows = []
    for event in events.itertuples():
        day = event.date
        seconds = None
        if day in calendar:
            seconds = m25_clock._seconds(data, event, calendar[day], legs, horizon=HORIZON)
        rows.append(
            dict(
                **_id(event),
                dated_drop=prior.get(event.prev_date),
                dated=minute.get(day),
                seconds=seconds,
            )
        )
    result = dict(evidence=EVIDENCE, rows=rows, summary=_summary(rows, contracts, calendar))
    verify(result, events, scores, paths)
    return result
