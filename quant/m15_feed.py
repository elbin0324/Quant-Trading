"""V15 endpoint audit. Fixed V14 orders, with clock and price source changed in steps."""

import numpy as np
import pandas as pd

from .m2_sim import COST, USD
from .m5_exits import STALE, TICK, _last_move, end
from .m12_account import ID
from .m12_execution import _tape

ANNUAL = ("2021-01-01", "2026-07-31")
DATED = ("2023-11-21", "2024-11-19")  # First day of the ZIP is for volume ranking only.
LEGS = ("entry", "exit")
SOURCES = ("snap", "annual", "dated_es", "dated_mes")
LAG = 6
SETTLED = ("time", "stop", "gap")


def contracts(raw):
    """Previous observed session's ES volume leader and its matching MES expiry."""
    from tools.m3_volume_check import local_minutes, validate

    b = raw.loc[raw.symbol.str.fullmatch(r"M?ES[HMUZ][0-9]", na=False)].copy()
    validate(b)
    b.index = local_minutes(pd.to_datetime(b.ts_event, utc=True))
    shifted = b.index + pd.Timedelta(hours=6)
    b["day"] = shifted.normalize()
    if (
        b.empty
        or not b.rtype.eq(33).all()
        or not b.publisher.eq(1).all()
        or not b.instrument.gt(0).all()
        or not b.index.is_monotonic_increasing
        or b.duplicated(["day", "ts_event", "symbol"]).any()
        or b.groupby("symbol").instrument.nunique().ne(1).any()
        or (b.index.hour == 17).any()
        or (shifted.dayofweek >= 5).any()
    ):
        raise ValueError("Invalid quarterly archive")
    es = b.loc[b.symbol.str.startswith("ES")]
    totals = es.groupby(["day", "symbol"]).volume.sum().unstack().sort_index(axis=1)
    leaders = totals.idxmax(axis=1).shift(1)
    b["es"] = b.day.map(leaders)
    b["minute"] = shifted.hour * 60 + shifted.minute
    eligible = b.symbol.eq(b.es) | b.symbol.eq("M" + b.es)
    out = {}
    for stamp, group in b.loc[eligible].groupby("day"):
        symbol = leaders[stamp]
        marks = []
        for name in (symbol, "M" + symbol):
            pair = group.loc[group.symbol.eq(name), ["minute", "open"]]
            marks.append(opens(pair.to_numpy()))
        out[stamp.date().isoformat()] = (symbol, *marks)
    return out


def opens(raw):
    """Index annual or dated opens by exact start minute. Do not fill missing minutes."""
    out = np.full(1380, np.nan)
    m, o = raw[:, :2].T
    if (
        not np.isfinite([m, o]).all()
        or (m % 1).any()
        or (m < 0).any()
        or (m >= len(out)).any()
        or (np.diff(m) <= 0).any()
        or (o <= 0).any()
        or (o % TICK).any()
    ):
        raise ValueError("Invalid minute labels or opens")
    out[m.astype(int)] = o
    return out


def boundaries(order):
    """Rule out unsupported retimings without looking at the alternative price."""
    if order.reason not in SETTLED:
        if order.reason not in ("unresolved", "cancel"):
            raise ValueError("Invalid V14 exit reason")
        return order.reason, None
    s = np.array([order.entry_s, order.exit_s])
    limit = end(order.date, order.trigger)
    if (
        not np.isfinite(s).all()
        or (s % 1).any()
        or not order.trigger < s[0] < s[1] < limit
        or order.side not in (-1, 1)
        or order.cost != COST
        or not np.isclose(
            order.net, USD * order.side * (order.exit - order.entry) - COST, rtol=0, atol=1e-9
        )
    ):
        raise ValueError("Inconsistent V14 settlement")
    m = s.astype(int) // 60 + 1
    if not ANNUAL[0] <= order.date <= ANNUAL[1]:
        return "outside_window", m
    if m[0] == m[1]:
        return "same_minute", m
    if m[1] * 60 >= limit:
        return "segment_end", m
    return "eligible", m


def _changes(out, name, prices, original):
    for leg, tick in zip(LEGS, (prices - original) / TICK, strict=True):
        out[f"{name}_{leg}_ticks"] = int(tick)


def _clock(out, name, snap, m, bars):
    # Check the timestamp convention on the same endpoints under all three shifts.
    neighbors = np.full((2, 3), np.nan)
    inside = m + 1 < len(bars)
    neighbors[inside] = bars[m[inside, None] + [-1, 0, 1]]
    complete = np.isfinite(neighbors).all(axis=1)
    out[name + "_clock_n"] = int(complete.sum())
    for i, shift in enumerate(("prev", "same", "next")):
        ok = abs(neighbors[:, i] - snap) <= TICK
        out[f"{name}_clock_{shift}"] = int((complete & ok).sum())


def evidence(order, tape, annual, dated):
    """Export signed price changes in ticks and paired coverage, preserving every order."""
    status, m = boundaries(order)
    out = {key: getattr(order, key) for key in ID}
    out.update(status=status, dated_status="no_primary")
    if m is not None:
        out.update(entry_minute=m[0], exit_minute=m[1])
    if status != "eligible":
        return out
    t, p = tape
    s = np.array([order.entry_s, order.exit_s])
    original = np.array([order.entry, order.exit])
    j = t.searchsorted(s)
    if (j == len(t)).any() or not np.array_equal(t[j], s) or not np.array_equal(p[j], original):
        raise ValueError("Original V14 marks do not match tape")
    k = t.searchsorted(m * 60)
    if (k == len(t)).any() or (t[k] - m * 60 > LAG).any():
        return dict(out, status="snapshot_missing")
    if annual is None or not np.isfinite(annual[m]).all():
        return dict(out, status="annual_missing")
    out["status"] = "matched"
    snap = p[k]
    for leg, minute, i in zip(LEGS, m, k, strict=True):
        out[f"snap_{leg}_lag"] = int(t[i] - minute * 60)
        flat = int(t[i]) - _last_move(order.date, t, p, i)
        out[f"snap_{leg}_flat_s"] = min(flat, STALE)
    _changes(out, "snap", snap, original)
    _changes(out, "annual", annual[m], original)
    _clock(out, "annual", snap, m, annual)
    if not DATED[0] <= order.date <= DATED[1]:
        return dict(out, dated_status="outside_window")
    if dated is None or not np.isfinite(dated[1][m]).all():
        return dict(out, dated_status="dated_es_missing")
    symbol, es, mes = dated
    if not np.isfinite(mes[m]).all():
        return dict(out, dated_status="dated_mes_missing")
    for name, bars in (("dated_es", es), ("dated_mes", mes)):
        _changes(out, name, bars[m], original)
        _clock(out, name, snap, m, bars)
    return dict(out, dated_status="matched", symbol=symbol)


def collect(orders, data, dated):
    records = []
    for day, group in orders.groupby("date", sort=True):
        tape = annual = None
        if ANNUAL[0] <= day <= ANNUAL[1]:
            file = day + ".npy"
            tape = _tape(np.load(data / "m2" / file, allow_pickle=False))
            bars = data / "m3bars" / file
            if bars.exists():
                annual = opens(np.load(bars, allow_pickle=False))
        for row in group.itertuples(index=False):
            records.append(evidence(row, tape, annual, dated.get(day)))
    return pd.DataFrame(records)


def validate(orders, records):
    """Match every ledger key and reject incomplete, misaligned or leaked observations."""
    frame = orders.merge(records, on=ID, how="outer", validate="1:1", indicator=True)
    if not frame._merge.eq("both").all():
        raise ValueError("Unmatched order keys")
    for row in frame.itertuples(index=False):
        status, m = boundaries(row)
        times = np.array([row.entry_minute, row.exit_minute])
        valid_minutes = pd.isna(times).all() if m is None else np.array_equal(times, m)
        if not valid_minutes:
            raise ValueError("Incorrect next-minute labels")
        if status == "eligible":
            if row.status not in ("matched", "snapshot_missing", "annual_missing"):
                raise ValueError("Invalid primary match")
        elif row.status != status:
            raise ValueError("Invalid exclusion")
        if row.status != "matched":
            valid = ("no_primary",)
        elif not DATED[0] <= row.date <= DATED[1]:
            valid = ("outside_window",)
        else:
            valid = ("matched", "dated_es_missing", "dated_mes_missing")
        if row.dated_status not in valid:
            raise ValueError("Invalid nested match")
    for name in SOURCES:
        nested = name.startswith("dated")
        mask = frame["dated_status" if nested else "status"].eq("matched")
        if name == "snap":
            limits = {f"snap_{leg}_lag": LAG for leg in LEGS}
            limits.update({f"snap_{leg}_flat_s": STALE for leg in LEGS})
        else:
            limits = {f"{name}_clock_n": 2}
            for shift in ("prev", "same", "next"):
                limits[f"{name}_clock_{shift}"] = frame[f"{name}_clock_n"]
        for key, upper in limits.items():
            if not frame[key].between(0, upper)[mask].all():
                raise ValueError("Impossible clock measurement")
        cols = [*limits, *(f"{name}_{leg}_ticks" for leg in LEGS)]
        values = frame.loc[mask, cols].to_numpy(float)
        if (
            not np.isfinite(values).all()
            or (values % 1).any()
            or frame.loc[~mask, cols].notna().any().any()
        ):
            raise ValueError("Missing or invalid paired evidence")
    nested = frame.dated_status.eq("matched")
    symbols = frame.symbol.fillna("").astype(str)
    if not symbols.str.fullmatch("ES[HMUZ][0-9]").equals(nested) or symbols[~nested].ne("").any():
        raise ValueError("Invalid dated contract")
    return frame
