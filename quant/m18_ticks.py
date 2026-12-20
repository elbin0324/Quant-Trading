"""Private ES seconds for the V18 repetition, with clocks fixed before the replay."""

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from .m2_sim import sessions
from .m5_quality import roll_window

ROOT = Path("data/m18_ticks")
SOURCES = ("tbbo", "july")
DATES = {"tbbo": ("2023-12-01", "2023-12-08"), "july": ("2026-07-01", "2026-07-17")}
NS = 1_000_000_000
JULY_SHA = "7172efca57af17ba284b4aa3f358dc0bf58339cb194871e17684585509203ced"
JULY = np.dtype(
    [
        ("event", "<i8"),
        ("bid", "<f8"),
        ("ask", "<f8"),
        ("price", "<f8"),
        ("bid_size", "<f8"),
        ("ask_size", "<f8"),
        ("size", "<f8"),
    ]
)


def collapse(stamps, price, size, invalid):
    """Combine [s-1,s) in file order, dropping the entire second on any bad quote."""
    if (
        not len(stamps)
        or stamps.dtype.kind != "i"
        or not (stamps.shape == price.shape == size.shape == invalid.shape)
        or stamps.ndim != 1
        or invalid.dtype.kind != "b"
        or (stamps <= 0).any()
        or (np.diff(stamps) < 0).any()
        or not np.isfinite(price).all()
        or (price <= 0).any()
        or (price % 0.25).any()
        or not np.isfinite(size).all()
        or (size <= 0).any()
        or (size % 1).any()
    ):
        raise ValueError("Invalid timestamp, volume or tick price")
    second = stamps // NS
    starts = np.r_[0, np.flatnonzero(np.diff(second)) + 1]
    end = np.r_[starts[1:], len(second)] - 1
    bad = np.logical_or.reduceat(invalid, starts)
    volume = np.add.reduceat(size, starts)
    info = dict(
        trades=len(stamps),
        invalid_records=int(invalid.sum()),
        invalid_seconds=int(bad.sum()),
        discarded_trades=int((end[bad] + 1 - starts[bad]).sum()),
        seconds=len(end),
    )
    rows = pd.DataFrame(dict(utc=second[end[~bad]], price=price[end[~bad]], volume=volume[~bad]))
    return rows, info


def read_tbbo(path):
    """Decode only the pinned Databento file used in the Model 6 audit."""
    import zstandard

    from tools.m5_book import check_file
    from tools.m6_micro import TBBO, TBBO_SHA

    check_file(path, TBBO_SHA)
    with zstandard.open(path) as stream:
        raw = stream.read()
    start = 8 + int.from_bytes(raw[4:8], "little")
    if raw[:4] != b"DBN\x01" or raw[8:17] != b"GLBX.MDP3" or b"ES.n.0\0" not in raw[:start]:
        raise ValueError("Unexpected DBN metadata")
    r = np.frombuffer(raw, offset=start, dtype=TBBO)
    fields = dict(length=20, rtype=1, publisher=1, instrument=314863, action=b"T", flags=0, depth=0)
    invalid = r["bid"] >= r["ask"]
    if (
        any((r[k] != v).any() for k, v in fields.items())
        or (r["event"] > r["recv"]).any()
        or not np.array_equal(invalid, r["side"] == b"N")
        or not (invalid | (r["side"] == b"A") | (r["side"] == b"B")).all()
    ):
        raise ValueError("Unexpected TBBO instrument, time or spread")
    rows, info = collapse(r["recv"], r["price"] / NS, r["size"], invalid)
    info.update(sha256=TBBO_SHA, clock="receipt", instrument="ES.n.0 / 314863")
    return rows, info


def read_july(path):
    """Decode the Terminal export. The file contains no contract or receipt metadata."""
    from tools.m5_book import check_file

    check_file(path, JULY_SHA)
    with zipfile.ZipFile(path) as z:
        if z.namelist() != ["ES.ticks"]:
            raise ValueError("Expected ES.ticks")
        r = np.frombuffer(z.read("ES.ticks"), dtype=JULY)
    if not np.isfinite(r["bid"]).all() or not np.isfinite(r["ask"]).all():
        raise ValueError("Invalid reconstructed quote")
    rows, info = collapse(r["event"], r["price"], r["size"], r["bid"] >= r["ask"])
    info.update(sha256=JULY_SHA, clock="event", instrument="ES / unidentified expiry")
    return rows, info


def sessionize(rows):
    """Assign dates by local second start, including the preceding evening."""
    local = pd.to_datetime(rows.utc, unit="s", utc=True).dt.tz_convert("America/New_York")
    shifted = local.dt.tz_localize(None) + pd.Timedelta(hours=6)
    days = shifted.dt.normalize()
    s = (shifted - days).dt.total_seconds() + 1
    if (
        not rows.utc.is_monotonic_increasing
        or rows.utc.duplicated().any()
        or days.dt.dayofweek.ge(5).any()
        or not s.between(1, 82800).all()
    ):
        raise ValueError("Expected distinct in-session seconds")
    out = rows.assign(day=days, s=s, mes=np.nan, mes_volume=np.nan)
    for day, part in out.groupby("day"):
        yield (
            day.date().isoformat(),
            part[["s", "price", "volume", "mes", "mes_volume"]].to_numpy(float),
        )


def dates(source):
    if source not in SOURCES:
        raise ValueError("Unexpected ES source")
    return tuple(pd.bdate_range(*DATES[source]).strftime("%Y-%m-%d"))


def tapes(root, source):
    """Yield all observed dates. The caller applies calendar and roll exclusions."""
    folder = Path(root) / source
    expected = dates(source)
    if sorted(p.stem for p in folder.glob("*.npy")) != list(expected):
        raise ValueError(f"Incomplete private tape directory for {source}")
    for day in expected:
        a = np.load(folder / (day + ".npy"), allow_pickle=False)
        if (
            a.ndim != 2
            or a.shape[1] != 5
            or not len(a)
            or not np.isfinite(a[:, :3]).all()
            or not np.isnan(a[:, 3:]).all()
            or (np.diff(a[:, 0]) <= 0).any()
            or (a[:, :3] <= 0).any()
            or a[-1, 0] > 82800
            or (a[:, 0] % 1).any()
            or (a[:, 1] % 0.25).any()
            or (a[:, 2] % 1).any()
        ):
            raise ValueError("Invalid one-second ES tape")
        yield day, a


def coverage(day, a, bars, scheduled):
    """Compare last observed prints within the same minute without replacing any price."""
    t = a[:, 0].astype(int)
    minute = (t - 1) // 60
    last = np.r_[np.flatnonzero(np.diff(minute)), len(t) - 1]
    if bars.ndim != 2 or bars.shape[1] != 6 or (np.diff(bars[:, 0]) <= 0).any():
        raise ValueError("Expected distinct annual ES bars")
    _, i, j = np.intersect1d(minute[last], bars[:, 0], return_indices=True, assume_unique=True)
    matches = a[last[i], 1] == bars[j, 4]
    return dict(
        marks=len(a),
        first=int(t[0]),
        last=int(t[-1]),
        discarded_close=int(t[-1] == 82800),
        usable=int((t < 82800).sum()),
        roll=roll_window(day),
        scheduled=day in scheduled,
        absent=int(t[-1] - t[0] + 1 - len(t)),
        gaps_over_ten=int((np.diff(t) > 10).sum()),
        minute_pairs=len(i),
        matching_closes=int(matches.sum()),
    )


def build(folder, data=Path("data")):
    """Keep converted observations under the private data directory. Export counts only."""
    (dbn,) = folder.glob("GLBX.MDP3__ES.n.0__continuous__tbbo__*.dbn.zst")
    report = {}
    root = data / "m18_ticks"
    for name, read, path in (("tbbo", read_tbbo, dbn), ("july", read_july, folder / "ES.zip")):
        rows, info = read(path)
        directory = root / name
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        seen = []
        for day, a in sessionize(rows):
            if day not in dates(name):
                raise ValueError("Unexpected archive date")
            seen.append(day)
            np.save(directory / (day + ".npy"), a, allow_pickle=False)
        if tuple(seen) != dates(name):
            raise ValueError("Missing archive date")
        calendar = sessions(*DATES[name])
        info["days"] = {
            day: coverage(
                day, a, np.load(data / "m3bars" / (day + ".npy"), allow_pickle=False), calendar
            )
            for day, a in tapes(root, name)
        }
        report[name] = info
    return report
