"""Convert weekly TOS snapshots to one NumPy array per Eastern futures session."""

import argparse
import json
import re
from collections import Counter
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from quant.snapshots import ODD_WEEK

WEEK = re.compile(r"Zipped data (202[0-6])/TOS Kaggle data week ending \1 \d{2} \d{2}\.csv")
EPOCH = date(1970, 1, 1)


def _read(source, name, counts, *, add_context=False):
    data = source.read(name)
    first = BytesIO(data).readline().decode("utf-8-sig").strip()
    sep = "\t" if "\t" in first else ","
    fields = first.split(sep)
    header = not fields[0].isdigit()
    if header and fields[:4] != ["ID", "TimeStamp", "/ES", "/NQ"]:
        raise ValueError(f"unknown columns in {name}")
    if not header:
        counts["headerless"] += 1
    rty = fields.index("/RTY") if "/RTY" in fields else None
    if not header and len(fields) >= 5:
        rty = 4
    vix = fields.index("VIX") if "VIX" in fields else None
    columns = [i for i in (0, 1, 2, 3, rty, vix) if i is not None]
    if add_context:
        volume = fields.index("/ES volume") if "/ES volume" in fields else None
        spy = fields.index("SPY") if "SPY" in fields else None
        columns.extend(i for i in (volume, spy) if i is not None)
    df = pd.read_csv(BytesIO(data), header=None, skiprows=int(header), sep=sep, usecols=columns)
    counts["files"] += 1
    counts["rows"] += len(df)
    ids = pd.to_numeric(df[0], errors="coerce").dropna()
    if len(ids) and ids.iloc[0] > ids.iloc[-1]:
        df = df.iloc[::-1]
        counts["reversed_files"] += 1
    raw = df[1]
    stamp = pd.to_datetime(raw, format="%Y-%m-%d %H:%M:%S.%f", errors="coerce")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
        missing = stamp.isna()
        if missing.any():
            stamp.loc[missing] = pd.to_datetime(raw[missing], format=fmt, errors="coerce")
    valid = (stamp.notna() & (stamp.astype("int64") % 10**9 == 0)).to_numpy()
    counts["bad_timestamp"] += int((~valid).sum())
    # Shift 18:00 to midnight. Day zero is Thursday, 1970-01-01.
    day, s = np.divmod(stamp.to_numpy(dtype="datetime64[s]").astype("int64") + 21600, 86400)
    inside = ((day + 3) % 7 < 5) & (s < 82800)
    inside &= (day >= (date(2020, 1, 1) - EPOCH).days) & (day < (date(2027, 1, 1) - EPOCH).days)
    counts["outside"] += int((valid & ~inside).sum())
    valid &= inside

    def prices(col):
        if col is None:
            return np.full(len(df), np.nan)
        return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float, copy=True)

    es, nq, r, v = map(prices, [2, 3, rty, vix])
    # The July 10 post-close quote resurfaced in these six July 22 captures.
    # Identify only the documented bad records in this archive (see docs/m2-tape.md).
    replay = (day == (date(2026, 7, 23) - EPOCH).days) & (s >= 9566) & (s <= 9581) & (nq == 30068.5)
    counts["replayed_quote"] += int((valid & replay).sum())
    valid &= ~replay
    for p in (es, nq):
        good = (p >= 1000) & (p <= 100000) & (p * 4 == np.floor(p * 4))
        counts["invalid_price"] += int((valid & ~good).sum())
        valid &= good
    r[~((r >= 100) & (r <= 10000) & (r * 10 == np.round(r * 10)))] = np.nan
    v[~((v > 0) & (v <= 200))] = np.nan
    base = (s, es, nq, r, v)
    if add_context:
        vol, spot = prices(volume), prices(spy)
        vol[~((vol >= 0) & (vol < 1e6) & (vol == np.floor(vol)))] = np.nan
        spot[~((spot > 100) & (spot < 2000))] = np.nan
        base += (vol, spot)
    return day[valid], np.column_stack(base)[valid]


def _clean(rows, counts):
    """Keep the first acceptable sample and compare to past observations only."""
    # Fast path for ordered sessions without gross jumps.
    if (np.diff(rows[:, 0]) > 0).all() and (
        np.abs(np.diff(rows[:, 1:3], axis=0)) * 10 <= rows[:-1, 1:3]
    ).all():
        return rows
    keep = [0]
    for i in range(1, len(rows)):
        s, es, nq = rows[i, :3]
        t, a, b = rows[keep[-1], :3]
        if s <= t:
            counts["duplicate" if s == t else "backwards"] += 1
        elif abs(es - a) * 10 > a or abs(nq - b) * 10 > b:
            counts["outlier"] += 1
        else:
            keep.append(i)
    return rows[keep]


def _flat(s, es):
    if not len(s):
        return None
    # Observed span of unchanged samples, breaking runs at gaps >30 seconds.
    edges = np.flatnonzero((np.diff(es) != 0) | (np.diff(s) > 30)) + 1
    return int((s[np.r_[edges, len(s)] - 1] - s[np.r_[0, edges]]).max())


def _audit(session, rows):
    s, es, nq, rty, vix = rows.T
    gaps = np.diff(s)
    jump = np.abs(np.diff(es))
    rth = (s >= 55800) & (s <= 79200)
    return dict(
        session=str(session),
        rows=len(rows),
        first_s=int(s[0]),
        last_s=int(s[-1]),
        max_gap_s=int(gaps.max(initial=0)),
        gaps_gt_30s=int((gaps > 30).sum()),
        min_es=es.min(),
        max_es=es.max(),
        max_es_change=jump.max(initial=0),
        at_s=int(s[jump.argmax() + 1]) if len(jump) else None,
        max_nq_change=np.abs(np.diff(nq)).max(initial=0),
        rty_rows=int(np.isfinite(rty).sum()),
        vix_rows=int(np.isfinite(vix).sum()),
        longest_es_flat_s=_flat(s, es),
        rth_rows=int(rth.sum()),
        rth_longest_es_flat_s=_flat(s[rth], es[rth]),
        rth_longest_nq_flat_s=_flat(s[rth], nq[rth]),
    )


def _sessions(source, names, counts, *, add_context=False):
    """Stream in source order, merging adjacent chunks of the same session."""
    current = None
    parts = []
    for name in names:
        days, rows = (
            _read(source, name, counts, add_context=add_context)
            if add_context
            else _read(source, name, counts)
        )
        if not len(days):
            continue
        edges = np.flatnonzero(np.diff(days)) + 1
        for start, stop in zip(np.r_[0, edges], np.r_[edges, len(days)]):
            day = EPOCH + timedelta(days=int(days[start]))
            if current is not None and day < current:
                counts["backwards"] += int(stop - start)
                continue
            if current is not None and day > current:
                yield current, _clean(np.concatenate(parts), counts)
                parts = []
            current = day
            parts.append(rows[start:stop])
    if parts:
        yield current, _clean(np.concatenate(parts), counts)


def extract(archive: Path, output: Path) -> Counter:
    output.mkdir(parents=True, exist_ok=True)
    if any(output.glob("*.npy")):
        raise ValueError("choose a directory without existing session files")
    counts = Counter()
    coverage = []
    with ZipFile(archive) as source:
        names = [n for n in source.namelist() if WEEK.fullmatch(n) or n == ODD_WEEK]
        names.sort(key=lambda n: n.replace("013csv.csv", "13.csv"))
        for day, block in _sessions(source, names, counts):
            np.save(output / f"{day}.npy", block, allow_pickle=False)
            counts["sessions"] += 1
            counts["written"] += len(block)
            coverage.append(_audit(day, block))
    if not coverage:
        raise ValueError("no eligible snapshots")
    pd.DataFrame(coverage).to_csv(output / "coverage.csv", index=False)
    (output / "audit.json").write_text(json.dumps(counts, indent=2, sort_keys=True) + "\n")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(extract(args.archive, args.output), sort_keys=True))
