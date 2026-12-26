"""Reconcile the private SPY and Cboe archives and perturb unseen intraday observations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .ledger import tape


def check_archive(source, folder, data):
    # Verify against the stored declared calendar independently of the builder.
    # A second official calendar or the archive vendor's clock is outside scope.
    coverage = pd.read_csv(folder / "coverage.csv").query("date<=20241231")
    dates = coverage.date.to_numpy()
    assert (np.diff(dates) > 0).all() and dates[0] // 10000 == 2009
    pieces = []
    for x in pd.read_csv(source, chunksize=200_000):
        s = x.timestamp
        x = x.loc[(s >= "2009-01-01") & (s < "2025-01-01")].copy()
        if not len(x):
            continue
        dt = pd.to_datetime(x.pop("timestamp"), format="%Y-%m-%d %H:%M:%S")
        minute = dt.dt.hour * 60 + dt.dt.minute - 510
        assert (dt.dt.second == 0).all()
        x["minute"] = minute
        x["ymd"] = dt.dt.year * 10000 + dt.dt.month * 100 + dt.dt.day
        pieces.append(x.loc[(minute >= 0) & (minute < 450)])
    history = pd.concat(pieces, ignore_index=True)
    del pieces
    history = history[history.ymd.isin(dates)]
    repeated = history.duplicated()
    np.testing.assert_array_equal(
        history.loc[repeated].groupby("ymd").size().reindex(dates, fill_value=0), coverage.repeats
    )
    history = history.loc[~repeated]
    assert not history.duplicated(["ymd", "minute"]).any()
    raw = np.full((len(dates), 450, 5), np.nan)
    raw[np.searchsorted(dates, history.ymd), history.minute] = history[
        ["open", "high", "low", "close", "volume"]
    ]
    del history
    o, h, low, c, v = raw.transpose(2, 0, 1)
    valid = (
        np.isfinite(raw).all(2)
        & (low > 0)
        & (np.minimum(o, c) >= low)
        & (np.maximum(o, c) <= h)
        & (v > 0)
        & (v == np.round(v))
    )
    lengths = coverage.scheduled.to_numpy()
    counts = (valid[:, 60:] & (np.arange(390) < lengths[:, None])).sum(1)
    np.testing.assert_array_equal(counts, coverage.observed)
    full = (lengths == 390) & (counts > 0)
    np.testing.assert_array_equal(dates[full], data["dates"])
    observed = valid[full, 60:]
    np.testing.assert_array_equal(observed, data["valid"])
    np.testing.assert_array_equal(raw[full, 60:][observed], data["bars"][observed])
    end = c[np.arange(len(c)), lengths + 59]
    for day, t in zip(*np.where(~observed)):
        prior = data["bars"][day, t - 1, 3] if t else end[np.flatnonzero(full)[day] - 1]
        np.testing.assert_array_equal(data["bars"][day, t], [prior] * 4 + [0.0])
    for k, shift in [("prev", 1), ("prev5", 6), ("prev20", 21)]:
        lagged = np.r_[np.full(shift, np.nan), end[:-shift]]
        np.testing.assert_equal(lagged[full], data[k])
    for w in [20, 50, 200]:
        ma = np.array([np.mean(end[i - w : i]) if i >= w else np.nan for i in range(len(end))])
        np.testing.assert_allclose(ma[full], data[f"sma{w}"], rtol=0, atol=1.0e-10, equal_nan=True)
    pre = valid[:, :60].all(1)
    np.testing.assert_equal(np.where(pre, h[:, :60].max(1), np.nan)[full], data["premarket_high"])
    np.testing.assert_equal(np.where(pre, low[:, :60].min(1), np.nan)[full], data["premarket_low"])
    wick = ((h > np.maximum(o, c) * 1.01) | (low < np.minimum(o, c) * 0.99))[full, 60:] & observed
    return dict(
        archive_checks="matched",
        declared_sessions=len(dates),
        full_dates=int(full.sum()),
        early=int((lengths < 390).sum()),
        absent=int(((lengths == 390) & (counts == 0)).sum()),
        duplicate_rows=int(repeated.sum()),
        regular_minutes=int(observed.sum()),
        missing_minutes=int((~observed).sum()),
        gap_days=int((~observed).any(1).sum()),
        pre_complete=int(pre[full].sum()),
        premarket_missing=int((~pre[full]).sum()),
        wide_wicks=int(wick.sum()),
        wide_wick_dates=int(wick.any(1).sum()),
    )


def check_context(cboe, folder, data):
    with np.load(folder / "context.npz", allow_pickle=False) as f:
        current = {k: f[k][: len(data["dates"])] for k in f.files}
    dates = pd.to_datetime(data["dates"].astype(str), format="%Y%m%d")
    inputs, details = {}, {}
    for series in ("VIX", "VIX3M", "VVIX", "SKEW"):
        q = pd.read_csv(cboe / (series + "_History.csv"))
        q["date"] = pd.to_datetime(q.DATE, format="%m/%d/%Y")
        q = q.rename(columns={("CLOSE" if "CLOSE" in q else series): "value"})
        q = q.loc[q.value.notna() & (q.date <= "2024-12-31"), ["date", "value"]].sort_values("date")
        prev = pd.merge_asof(
            pd.DataFrame(dict(session=dates)),
            q,
            left_on="session",
            right_on="date",
            direction="backward",
            allow_exact_matches=False,
            tolerance=pd.Timedelta(days=7),
        )
        age = (prev.session - prev.date).dt.days.dropna()
        assert age.min() >= 1 and age.max() <= 7
        inputs[series] = prev.value.to_numpy()
        details[series] = dict(min_age=int(age.min()), max_age=int(age.max()), available=len(age))
    b = data["bars"]
    c = b[:, :, 3]
    p = data["prev"]
    op = b[:, 0, 0]
    conditional = np.where(np.isfinite(p), p, op)
    moves = np.minimum(0.1, np.abs(c / op[:, None] - 1))
    returns = np.log(c[:, -1] / conditional)
    vol = np.full(len(c), 0.012)
    noise = np.full_like(c, 0.004)
    for i in range(len(vol)):
        if i >= 12:
            vol[i] = np.std(returns[max(i - 20, 0) : i], ddof=1)
        if i >= 10:
            window = slice(max(i - 14, 0), i)
            ok = data["valid"][window]
            count = ok.sum(0)
            noise[i] = np.where(
                count >= 10, (ok * moves[window]).sum(0) / np.maximum(1, count), 0.004
            )
    vol = vol.clip(0.003, 0.08)
    noise = np.maximum(0.0005, noise)
    scale = noise * op[:, None]
    up = np.maximum(op, conditional)[:, None] * (1 + noise)
    down = np.minimum(op, conditional)[:, None] * (1 - noise)
    top = data["premarket_high"][:, None]
    bottom = data["premarket_low"][:, None]
    bias = np.mean(
        [
            np.nan_to_num(np.tanh(np.log(p / data[f"sma{w}"]) / (vol * np.sqrt(w))))
            for w in (20, 50, 200)
        ],
        axis=0,
    )
    fields = dict(
        vix=np.log(inputs["VIX"] / 20),
        term=5 * np.log(inputs["VIX"] / inputs["VIX3M"]),
        vvix=np.log(inputs["VVIX"] / 100),
        skew=(inputs["SKEW"] - 130) / 20,
        expiry=((dates.day >= 15) & (dates.day <= 21) & (dates.weekday == 4)).astype(float),
        ma_bias=bias,
        gapvol=np.log(op / p) / vol,
        prior5=np.log(p / data["prev5"]) / (vol * np.sqrt(5)),
        noise=(c - np.clip(c, down, up)) / scale,
        prebreak=(c - np.clip(c, bottom, top)) / scale,
    )
    for name, arr in fields.items():
        if arr.ndim == 1:
            arr = np.broadcast_to(arr[:, None], c.shape)
        expected = np.clip(np.nan_to_num(arr), -3.0, 3.0)
        np.testing.assert_allclose(current[name], expected, atol=2.0e-7, rtol=1.0e-7, err_msg=name)
    return dict(context="matched", fields=len(fields), vintages=details)


def empirical(data, cboe, results):
    """A 50-date history plus the current day. Mutate all suffixes after selected proposals."""
    from .. import context, learning, structure

    streams = []
    for s in ("pilot", "validation"):
        proposals = pd.read_csv(results / s / "proposals.csv.gz")
        year = data["dates"][proposals.day] // 10000
        for yr, g in proposals.groupby(year):
            indexes = np.unique(np.round(np.linspace(0, len(g) - 1, 6)).astype(int))
            streams.extend(g.iloc[indexes][["day", "t"]].itertuples(index=False, name=None))
    # Add the funded gap and neighboring clocks to the coverage.
    for d in np.where(~data["valid"].all(1))[0]:
        missing = int(np.argmin(data["valid"][d]))
        if missing >= 20:
            streams.append((int(d), 14 + 5 * ((missing - 15) // 5)))

    def build(x):
        levels = {k: x[k] for k in structure.LEVELS}
        zones = structure.build(x["dates"], x["bars"], x["valid"], levels=levels)
        ctx = context.build(x, cboe)[0]
        panel = learning.make_panel(x, zones, ctx, labels=False)
        return zones, panel

    counts = dict(sessions=len(streams), zone_minutes=0, feature_clocks=0)
    for n, (d, t) in enumerate(streams):
        history = {k: v[d - 50 : d + 1].copy() for k, v in data.items()}
        a, p = build(history)
        if n % 2:
            history["valid"][-1, t + 1 :] = False
            history["bars"][-1, t + 1 :, :4] = history["bars"][-1, t, 3]
            history["bars"][-1, t + 1 :, 4] = 0.0
        else:
            suffix = history["bars"][-1, t + 1 :]
            suffix[:, :4] *= 1.35
            suffix[:, 4] *= 200
        b, q = build(history)
        for k, value in a.items():
            np.testing.assert_equal(value[-1, : t + 1], b[k][-1, : t + 1])
        j = p.times <= t
        for k, value in p.features.items():
            np.testing.assert_equal(value[-1, j], q.features[k][-1, j])
        np.testing.assert_equal(p.valid[-1, j], q.valid[-1, j])
        np.testing.assert_equal(p.risk[-1, j], q.risk[-1, j])
        counts["zone_minutes"] += t + 1
        counts["feature_clocks"] += int(j.sum())
        counts.update(zone_fields=len(a), features=len(p.features))
    return counts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("cboe", type=Path)
    p.add_argument("data", type=Path)
    p.add_argument("results", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    data = tape(args.data / "dev.npz", 2024)
    result = check_archive(args.archive, args.data, data)
    print(result, flush=True)
    result.update(check_context(args.cboe, args.data, data))
    result["prefix"] = empirical(data, args.cboe, args.results)
    print(result, flush=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
