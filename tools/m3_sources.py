"""Build the independent 2019 ES minute and 2026 paired ES/MES second samples.

Use local input files. See docs/m3-sources.md for provenance and the column clocks.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

BARS = ["open", "high", "low", "close", "volume"]
HISTORY = "glbx-mdp3-20190101-20191230.ohlcv-1m.csv.zst"
SHA256 = {
    HISTORY: "efe99225f3537536cf625542fd795d332653a899e690c5e0b3fdcf9fc298212d",
    "ES.csv": "7c9236690e664a9cdc5cefb14e6313013642cbfccc1343f1972ba052a9c4f64a",
    "MES.csv": "7e0406e2d6c7110be5cbcbeb660c3e6f778c6b05c8c12c4d6ecd8186de4bc6ef",
    "ES_1min.csv": "e24e9a02d5e69e075b48965eb83e14f0a49c5355c298362a468af067f160ccfb",
    "MES_1min.csv": "54f66d1f60f1cd2be1831953ec144b59d589622f640f433fe832cff925b4cf4b",
}


def load(root, file, clock, grid):
    path = root / file
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256[file]:
            raise ValueError(f"Unexpected revision of {file}")
    raw = pd.read_csv(path)
    if file == HISTORY:
        if not (raw["rtype"].eq(33) & raw["publisher_id"].eq(1)).all():
            raise ValueError("Expected CME minute bars")
        raw = raw[raw.symbol.str.fullmatch("ES[HMUZ][90]")].copy()
    price = raw[BARS[:4]].to_numpy()
    valid = (
        np.isfinite(raw[BARS]).all(axis=1)
        & (price > 0).all(axis=1)
        & ((4 * price) % 1 == 0).all(axis=1)
        & (price.max(axis=1) == raw.high)
        & (price.min(axis=1) == raw.low)
        & raw.volume.gt(0)
        & raw.volume.mod(1).eq(0)
    )
    raw["utc"] = pd.to_datetime(raw[clock], utc=True)
    key = ["symbol", "utc"] if file == HISTORY else ["utc"]
    if not valid.all() or raw.duplicated(key).any() or not raw.utc.eq(raw.utc.dt.floor(grid)).all():
        raise ValueError(f"Invalid, duplicate or off-clock rows in {file}")
    return raw.sort_values("utc").set_index("utc")


def session(frame):
    wall = frame.index.tz_convert("America/New_York").tz_localize(None)
    day = (wall + pd.Timedelta(hours=6)).normalize()
    offset = ((wall.hour - 18) % 24) * 3600 + wall.minute * 60 + wall.second
    keep = (day.dayofweek < 5) & (offset < 82800)
    return frame.assign(day=day.strftime("%Y-%m-%d"), s=offset).loc[keep]


def expiry(symbol):
    month = "HMUZ".index(symbol[2]) * 3 + 3
    first = pd.Timestamp(2019 if symbol[3] == "9" else 2020, month, 1)
    return (first + pd.offsets.WeekOfMonth(week=2, weekday=4)).date().isoformat()


def store(folder, day, frame, fields):
    data = frame[fields].to_numpy(dtype=np.float64)
    if not len(data) or not (np.diff(data[:, 0]) > 0).all():
        raise ValueError(f"Missing or unordered sample for {day}")
    np.save(folder / f"{day}.npy", data, allow_pickle=False)


def minutes(root, folder):
    raw = load(root, HISTORY, "ts_event", "min")
    frame = session(raw)
    frame["minute"] = frame.s // 60
    previous = {}
    prior_date = None
    ledger = []
    for day, bars in frame.groupby("day", sort=True):
        eligible = [sym for sym in previous if expiry(sym) > day]
        # The file ends one hour into the Dec 31 session.
        if eligible and day <= "2019-12-30":
            lead = min(eligible, key=lambda sym: (-previous[sym], expiry(sym)))
            selected = bars[bars.symbol == lead]
            if not selected.empty:
                store(folder, day, selected, ["minute", *BARS])
            ledger.append((day, lead, prior_date, previous[lead], len(selected)))
        previous = bars.groupby("symbol").volume.sum().to_dict()
        prior_date = day
    audit = pd.DataFrame(ledger, columns=["day", "contract", "prior_day", "prior_volume", "rows"])
    audit.to_csv(folder / "roll.csv", index=False)
    return {
        "outright_rows": len(raw),
        "sessions": int(audit.rows.gt(0).sum()),
        "minutes": int(audit.rows.sum()),
        "empty": int(audit.rows.eq(0).sum()),
    }


def check_minutes(source, benchmark):
    bars = (
        source.resample("min")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
        .dropna()
    )
    common = bars.index.intersection(benchmark.index)
    equal = bars.loc[common].eq(benchmark.loc[common, BARS])
    return {
        "minutes": len(bars),
        "overlap": len(common),
        "ohlcv_equal": int(equal.all(axis=1).sum()),
        "close_equal": int(equal.close.sum()),
        "volume_equal": int(equal.volume.sum()),
    }


def check_snapshots(folder, tape):
    """Compare the one-second ES closes to independent TOS samples at the same end clock."""
    gaps = []
    for file in sorted(folder.glob("*.npy")):
        if not (tape / file.name).exists():
            continue
        es = np.load(file, allow_pickle=False)
        tos = np.load(tape / file.name, allow_pickle=False)
        _, i, j = np.intersect1d(es[:, 0], tos[:, 0], return_indices=True)
        gaps.append(np.abs(es[i, 1] - tos[j, 1]))
    if not gaps or not any(len(gap) for gap in gaps):
        raise ValueError("No overlapping TOS seconds")
    gap = np.concatenate(gaps)
    return {
        "count": len(gap),
        "median": float(np.median(gap)),
        "p95": float(np.quantile(gap, 0.95)),
        "max": float(gap.max()),
    }


def seconds(root, folder):
    sources = {}
    audit = {}
    for sym in ("ES", "MES"):
        raw = load(root, sym + ".csv", "datetime", "s")
        bars = session(raw)
        # The quarterly roll week contains interleaved price levels ~50 points apart.
        keep = ~bars.day.between("2026-03-16", "2026-03-20")
        sources[sym] = bars.loc[keep]
        reference = load(root, sym + "_1min.csv", "datetime", "min")
        audit[sym] = {
            "raw": len(raw),
            "in_session": len(bars),
            "retained": int(keep.sum()),
            "max_excluded_1s_move": float(
                bars.close.diff().abs().where((~keep) & bars.s.diff().eq(1)).max()
            ),
            **check_minutes(sources[sym], reference),
        }
    data = sources["ES"].join(
        sources["MES"][["close", "volume"]], how="left", rsuffix="_mes", validate="one_to_one"
    )
    gap = (data.close - data.close_mes).abs().dropna()
    audit.update(
        paired=len(gap),
        median=float(gap.median()),
        p95=float(gap.quantile(0.95)),
        p99=float(gap.quantile(0.99)),
        sessions=data.day.nunique(),
    )
    data["end"] = data.s + 1
    ledger = []
    for day, bars in data.groupby("day"):
        store(folder, day, bars, ["end", "close", "volume", "close_mes", "volume_mes"])
        ledger.append(
            (day, int(bars.end.min()), int(bars.end.max()), len(bars), bars.close_mes.count())
        )
    pd.DataFrame(ledger, columns=["day", "first_end", "last_end", "es", "paired"]).to_csv(
        folder / "coverage.csv", index=False
    )
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument(
        "--tos", type=Path, help="Optional Model 2 session directory for clock checks"
    )
    args = parser.parse_args()
    if any((args.out / name).exists() for name in ("m3_2019", "m3_second")):
        parser.error("Use a fresh output parent without m3_2019 or m3_second")
    for name, build in [("m3_2019", minutes), ("m3_second", seconds)]:
        folder = args.out / name
        folder.mkdir(parents=True, exist_ok=False)
        audit = build(args.inputs, folder)
        if name == "m3_second" and args.tos:
            audit["tos"] = check_snapshots(folder, args.tos)
        print(name, audit)
        (folder / "audit.json").write_text(json.dumps(audit, indent=2) + "\n")


if __name__ == "__main__":
    main()
