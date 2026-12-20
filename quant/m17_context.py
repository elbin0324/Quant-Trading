"""Four fixed cash ETF contrasts from the same weekly captures as the M2 tape."""

from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import MAX_GAP
from .m2_tape import EPOCH, _clean
from .m5_exits import STALE
from .m16_context import _fresh

ETF = ("SPY", "XLK", "XLF", "XLP", "XLY", "HYG", "TLT")
FEATURES = ("c_sector", "c_sign", "c_cyclic", "c_bond")
AUDIT = ("c_ok", "c_start", "c_end", "age_start", "age_end")
KEY = ["date", "s"]
GRID = np.arange(59400, 77401, 1800)
EMBARGO = 60
WINDOW = 900
MAX_LAG = 6
AGE_LIMIT = 60
OPEN = 55800
CLOSE = 79200


def weekly(stream):
    """Read one M2 weekly CSV as day, [s, ES, NQ, *ETF]. Never infer ETF columns."""
    first = stream.readline().decode("utf-8-sig").strip()
    sep = "\t" if "\t" in first else ","
    fields = first.split(sep)
    if fields[0].isdigit():
        return None
    if fields[:4] != ["ID", "TimeStamp", "/ES", "/NQ"] or any(fields.count(k) != 1 for k in ETF):
        raise ValueError("Unknown weekly ETF columns")
    columns = [fields.index(k) for k in ETF]
    df = pd.read_csv(stream, header=None, sep=sep, usecols=[0, 1, 2, 3, *columns])
    ids = pd.to_numeric(df[0], errors="coerce").dropna()
    if len(ids) and ids.iloc[0] > ids.iloc[-1]:
        df = df.iloc[::-1]
    raw = df[1]
    stamp = pd.to_datetime(raw, format="%Y-%m-%d %H:%M:%S.%f", errors="coerce")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
        missing = stamp.isna()
        if missing.any():
            stamp.loc[missing] = pd.to_datetime(raw[missing], format=fmt, errors="coerce")
    valid = stamp.notna().to_numpy() & (
        stamp.to_numpy("datetime64[ns]").astype("int64") % 10**9 == 0
    )
    days, s = np.divmod(stamp.to_numpy("datetime64[s]").astype("int64") + 21600, 86400)
    # The documented M2 replay exclusion is outside the cash window.
    valid &= ((days + 3) % 7 < 5) & (s >= OPEN) & (s < CLOSE)
    days, s, df = days[valid], s[valid], df[valid]
    es, nq, *etf = (
        pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float) for col in (2, 3, *columns)
    )
    keep = np.ones(len(s), dtype=bool)
    for q in (es, nq):
        keep &= (q >= 1000) & (q <= 100000) & (q * 4 == np.floor(q * 4))
    return days[keep], np.column_stack([s, es, nq, *etf])[keep]


def by_day(weeks, counts):
    """Merge adjacent chunks and keep the first acceptable M2 observation at each second."""
    current, parts = None, []
    for week in weeks:
        if week is None:
            counts["unlabeled"] += 1
            continue
        counts["labeled"] += 1
        days, rows = week
        if not len(days):
            continue
        edges = np.flatnonzero(np.diff(days)) + 1
        for a, b in zip(np.r_[0, edges], np.r_[edges, len(days)]):
            day = str(EPOCH + timedelta(days=int(days[a])))
            if current is not None and day < current:
                counts["backwards"] += int(b - a)
                continue
            if current is not None and day > current:
                yield current, _clean(np.concatenate(parts), counts)
                parts = []
            current = day
            parts.append(rows[a:b])
    if parts:
        yield current, _clean(np.concatenate(parts), counts)


def align(day, raw, rows):
    """Fail on a single timestamp, ES or NQ mismatch against the accepted session."""
    ref = raw[(raw[:, 0] >= OPEN) & (raw[:, 0] < CLOSE), :3]
    if not np.array_equal(ref, rows[:, :3]):
        raise ValueError(f"ETF and M2 alignment mismatch on {day}")
    return np.column_stack((rows[:, 0], rows[:, 3:]))


def measure(day, samples):
    """Return all eleven cash clocks. Missing context is neutral with c_ok=0."""
    data = pd.DataFrame(dict(date=day, s=GRID))
    if samples is None or not len(samples):
        return data.assign(
            **dict.fromkeys(FEATURES, 0.0), c_ok=0, c_start=-1, c_end=-1, age_start=-1, age_end=-1
        )
    if samples.ndim != 2 or samples.shape[1] != 1 + len(ETF):
        raise ValueError("Expected one timestamp and seven cash ETF fields")
    t = samples[:, 0]
    if not (
        np.isfinite(t).all()
        and (t % 1 == 0).all()
        and (np.diff(t) > 0).all()
        and OPEN <= t[0] <= t[-1] < CLOSE
    ):
        raise ValueError("Invalid ETF observation times")
    t = t.astype(int)
    start = np.maximum.accumulate(np.where(np.r_[True, np.diff(t) > MAX_GAP], np.arange(len(t)), 0))
    target = GRID[:, None] - [EMBARGO + WINDOW, EMBARGO]
    i = np.maximum(0, t.searchsorted(target, side="right") - 1)
    lag = target - t[i]
    found = (lag >= 0) & (lag <= MAX_LAG)
    ok = found.all(axis=1)
    returns, ages = [], []
    for q in samples[:, 1:].T:
        clean = np.where((q > 1) & (q < 2000), q, np.nan)
        price, began, age = _fresh(clean, t, start, False)
        ok &= (began[i[:, 1]] <= t[i[:, 0]]) & (age[i] >= 0).all(axis=1)
        ages.append(np.where(age[i] >= 0, np.minimum(STALE, age[i] + lag), -1))
        returns.append(price[i[:, 1]] / price[i[:, 0]] - 1)
    known = found & (np.min(ages, axis=0) >= 0)
    oldest = np.where(known, np.max(ages, axis=0), -1)
    ok &= (known & (oldest < AGE_LIMIT)).all(axis=1)
    spy, xlk, xlf, xlp, xly, hyg, tlt = returns
    sector = np.array([xlk, xlf, xlp, xly])
    values = (
        500 * (sector.mean(axis=0) - spy),
        np.sign(sector).mean(axis=0),
        500 * (xly - xlp),
        500 * (hyg - tlt),
    )
    for name, value in zip(FEATURES, values, strict=True):
        data[name] = np.where(ok, np.clip(value, -4, 4), 0.0)
    data["c_ok"] = ok.astype(int)
    data["c_start"], data["c_end"] = np.where(found, t[i], -1).T
    data["age_start"], data["age_end"] = oldest.T
    return data


def fresh_day(day: str, raw: np.ndarray, csv_path: Path) -> pd.DataFrame:
    """Assemble one later session with the historical parser and alignment test."""
    with Path(csv_path).open("rb") as stream:
        week = weekly(stream)
    for key, rows in by_day([week], Counter()):
        if key == day:
            return measure(day, align(day, raw, rows))
    if week is not None and ((raw[:, 0] >= OPEN) & (raw[:, 0] < CLOSE)).any():
        raise ValueError(f"Missing cash session {day} in weekly CSV")
    return measure(day, None)
