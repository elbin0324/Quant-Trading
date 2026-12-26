"""Price action, calendar and Cboe information available by each decision close."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .tape import digest, load

SIGNED = ("noise", "gapvol", "ma_bias", "prebreak", "prior5")
UNSIGNED = ("vix", "term", "vvix", "skew", "expiry")


def past(x, n, method="mean", minobs=None):
    """Only previous observed rows. Indexing deliberately ignores the current row."""
    roll = pd.DataFrame(x).shift().rolling(n, min_periods=minobs or n)
    a = getattr(roll, method)().to_numpy()
    return a if x.ndim == 2 else a[:, 0]


def cboe(path, dates):
    # Most recent close STRICTLY before the open, no forward observation or smoothing.
    fields, vintage = {}, {}
    for symbol in ("VIX", "VIX3M", "VVIX", "SKEW"):
        f = path / (symbol + "_History.csv")
        df = pd.read_csv(f)
        close = "CLOSE" if "CLOSE" in df else symbol
        df.index = pd.to_datetime(df.DATE, format="%m/%d/%Y")
        df = df[~df[close].isna()].sort_index()
        if not df.index.is_unique:
            raise ValueError(f"duplicate dates in {f}")
        q = df.index.searchsorted(dates, side="left") - 1
        age = (dates - df.index[q]).days
        ok = (q >= 0) & (age > 0) & (age <= 7)
        v = df[close].astype(float).to_numpy()[q]
        fields[symbol] = np.where(ok & (v > 0), v, np.nan)
        vintage[symbol] = {
            "sha256": digest(f),
            "asof_days": int(ok.sum()),
            "total": len(dates),
            "max_age": int(max([0, *age[ok]])),
        }
    return fields, vintage


def prices(data):
    """Lagged absolute move at this clock, known gap and a time-varying noise band."""
    bars = data["bars"]
    c = bars[:, :, 3]
    op = bars[:, 0, 0][:, None]
    prev = data["prev"][:, None]
    prior = np.where(np.isfinite(prev), prev, op)
    x = np.abs(c / op - 1)
    x[~data["valid"]] = np.nan
    # Clip exceptionally bad bars for estimating *future* scales only.
    band = past(np.minimum(x, 0.1), 14, minobs=10)
    band = np.maximum(np.nan_to_num(band, nan=0.004), 0.0005)
    upper = np.maximum(op, prior) * (1 + band)
    lower = np.minimum(op, prior) * (1 - band)
    daily = np.log(c[:, -1] / prior[:, 0])
    sig = past(daily, 20, method="std", minobs=12)
    sig = np.clip(np.nan_to_num(sig, nan=0.012), 0.003, 0.08)
    return upper, lower, op * band, sig


def build(data, files):
    dates = pd.to_datetime(data["dates"].astype(str), format="%Y%m%d")
    fields, vintage = cboe(files, dates)
    vix = fields["VIX"]
    c = data["bars"][:, :, 3]
    o = data["bars"][:, 0, 0]
    p = data["prev"]
    upper, lower, w, sig = prices(data)

    def above(top, bottom):
        return np.maximum(c - top, 0.0) + np.minimum(c - bottom, 0.0)

    ma = np.column_stack([data[f"sma{n}"] for n in (20, 50, 200)])
    ma_dist = np.tanh(np.log(p[:, None] / ma) / (sig[:, None] * np.sqrt([20.0, 50.0, 200.0])))
    # Neutral for unavailable long histories. No backward repair of a missing day.
    features = dict(
        noise=above(upper, lower) / w,
        gapvol=np.log(o / p) / sig,
        ma_bias=np.nan_to_num(ma_dist).mean(1),
        prebreak=above(data["premarket_high"][:, None], data["premarket_low"][:, None]) / w,
        prior5=np.log(p / data["prev5"]) / (sig * np.sqrt(5.0)),
        vix=np.log(vix / 20.0),
        term=5 * np.log(vix / fields["VIX3M"]),
        vvix=np.log(fields["VVIX"] / 100.0),
        skew=(fields["SKEW"] - 130.0) / 20.0,
        expiry=((dates.day >= 15) & (dates.day <= 21) & (dates.weekday == 4)).astype(float),
    )
    out = {}
    for key, value in features.items():
        x = np.asarray(value)
        if x.ndim == 1:
            x = np.broadcast_to(x[:, None], c.shape)
        out[key] = np.clip(np.nan_to_num(x, nan=0.0), -3.0, 3.0).astype(np.float32)
    return out, vintage


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("tape", type=Path)
    p.add_argument("cboe", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    data = load(args.tape)
    context, vintage = build(data, args.cboe)
    np.savez(args.out, **context)
    args.out.with_suffix(".json").write_text(json.dumps(vintage, indent=2) + "\n")
    print(vintage)
    for key, arr in context.items():
        print(key, arr.shape, arr.dtype, "nonzero", np.mean(arr != 0))
