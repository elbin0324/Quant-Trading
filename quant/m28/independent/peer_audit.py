"""Independent chronologic reconstruction of lagged peer marks and online correction."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .. import learning, models

try:
    from ..learning import peers
except ImportError:
    from quant.m29 import peers


def independently_mark(snapshot):
    """Look backward from each cutoff for an eligible change, separately by column."""
    seconds = snapshot[:, 0]
    limits = 55800 + np.arange(1, 391) * 60 - 1
    selected = np.searchsorted(seconds, limits + 1) - 1
    ix = np.maximum(selected, 0)
    exists = (selected >= 0) & (limits - seconds[ix] <= 9)
    expected = np.full((390, 4), np.nan)
    gaps = np.diff(seconds)
    assert (gaps > 0).all() and np.all(np.mod(seconds, 1) == 0)
    for k, stale in enumerate((90, 90, 90, 180)):
        prices = snapshot[:, k + 1]
        good = np.isfinite(prices) & (prices > 0)
        changes = np.flatnonzero((np.diff(prices) != 0) & (gaps <= 9) & good[:-1] & good[1:]) + 1
        times = seconds[changes]
        observed = (np.searchsorted(times, limits + 1) - np.searchsorted(times, limits - stale)) > 0
        keep = observed & exists & good[ix]
        expected[keep, k] = prices[ix[keep]]
    return expected


def reconcile(path, dates, quotes):
    normalized = np.full_like(quotes, np.nan)
    files = 0
    for i, date in enumerate(dates):
        if date < 20200101:
            continue
        d = str(date)
        file = path / f"{d[:4]}-{d[4:6]}-{d[6:]}.npy"
        if file.exists():
            snapshot = np.load(file, allow_pickle=False)
            if len(snapshot):
                files += 1
                normalized[i] = independently_mark(snapshot)
    np.testing.assert_equal(normalized, quotes)
    details = {}
    for k, name in enumerate(("es", "nq", "rty", "vix")):
        valid = np.isfinite(quotes[:, :, k])
        active = valid.any(1)
        details[name] = dict(
            first=int(dates[active][0]),
            sessions=int(active.sum()),
            complete=int(valid.all(1).sum()),
            marks=int(valid.sum()),
        )
    return dict(files=files, marks=details)


def residuals(quotes, times):
    """Estimate betas directly from previous 40 rows, with no cumulative state."""
    end = times - 1
    x = np.log(quotes)
    closes = x[:, 4::5]
    step = closes[:, 1:] - closes[:, :-1]
    cap = np.array([0.02, 0.02, 0.02, 0.2])
    clipped = np.clip(step, -cap, cap)
    out = {}
    for j, tag in enumerate(("nq", "rty", "vix"), 1):
        for length in (10, 30, 390):
            out[f"{tag}_{length}"] = np.zeros((len(x), len(end)))
        for i in range(len(x)):
            previous = clipped[max(0, i - 40) : i].reshape(-1, 4)
            es = previous[:, 0]
            other = previous[:, j]
            good = np.isfinite(es) & np.isfinite(other)
            if good.sum() < 770:
                continue
            a, b = es[good], other[good]
            total = a @ a
            if total <= 1.0e-8:
                continue
            beta = (a @ b) / total
            sd = np.sqrt(np.mean((b - beta * a) ** 2))
            if sd <= 1.0e-5:
                continue
            for length in (10, 30, 390):
                start = np.maximum(0, end - length)
                net = x[i, end] - x[i, start]
                move = (net[:, j] - beta * net[:, 0]) / (sd * np.sqrt((end - start) / 5))
                use = np.isfinite(move) & ((end >= length) | (length == 390))
                out[f"{tag}_{length}"][i, use] = np.clip(move[use], -3.0, 3.0)
    return out


def direct_adjust(panel, raw, obs, vix):
    fields = [k for k in obs if vix or not k.startswith("vix_")]
    z = np.stack([obs[k] for k in fields], axis=-1) * 0.02
    y = np.clip(panel.y[:, :, 2], -4.0, 4.0)
    diff = 0.5 * ((y[:, :, 0] - y[:, :, 1]) - (raw[:, :, 0] - raw[:, :, 1]) / panel.risk)
    use = np.isfinite(diff) & panel.valid & (panel.times <= 359)
    day_valid = np.maximum(1, use.sum(1))
    slopes = np.empty((len(panel.dates), len(fields)))
    # Sum the preceding, separately weighted daily sufficient statistics from
    # scratch, using a triangular matrix with exactly zero current/future weight.
    x = np.where(use[:, :, None], z, 0.0)
    gram = np.einsum("dti,dtj->dij", x, x) / day_valid[:, None, None]
    cross = np.einsum("dti,dt->di", x, np.where(use, diff, 0.0)) / day_valid[:, None]
    start = np.searchsorted(panel.dates, 20200101)
    slopes[:start] = 0.0
    t = np.arange(len(panel.dates) - start)
    decay = np.where(t[None, :] < t[:, None], np.exp2((1 + t[None, :] - t[:, None]) / 504), 0.0)
    moment = (decay @ gram[start:].reshape(len(t), -1)).reshape(len(t), len(fields), len(fields))
    rhs = decay @ cross[start:]
    slopes[start:] = np.linalg.solve(moment + 0.25 * np.eye(len(fields)), rhs[:, :, None])[:, :, 0]
    adjustment = np.einsum("dti,di->dt", z, slopes)
    corrected = raw + (adjustment * panel.risk)[:, :, None] * [1.0, -1.0]
    return corrected, slopes


def audit(folder, results, quotes, path):
    data = models.research(folder, 2024)
    panel = data.panel
    del data
    models_by_year = {}
    for stage in ("pilot", "validation"):
        models_by_year.update(learning.load_models(results / stage / "models.json"))
    raw = learning.predict(panel, models_by_year).raw[:, :, 2]
    if quotes is None:
        q = peers.marks(path, panel.dates)[0]
    else:
        q = np.load(quotes, allow_pickle=False)
    assert q.shape == (len(panel.dates), 390, 4)
    outputs = reconcile(path, panel.dates, q)
    print(outputs, flush=True)
    x = residuals(q, panel.times)
    provided = peers.residuals(q, panel.times)
    days = {}
    for key, arr in x.items():
        np.testing.assert_allclose(arr, provided[key], atol=1e-9, rtol=1e-9)
        available = arr != 0.0
        days[key] = dict(
            first_nonzero=int(panel.dates[available.any(1)][0]) if available.any() else None,
            nonzero=int(available.sum()),
            sessions=int(available.any(1).sum()),
        )
    outputs.update(
        residuals=days,
        minimum_lag_seconds=61,
        max_residual_diff=max(float(np.max(np.abs(x[k] - v))) for k, v in provided.items()),
    )
    for vix in [False, True]:
        check, slopes = direct_adjust(panel, raw, x, vix)
        model, actual = peers.adjust(panel, raw, provided, include_vix=vix)
        np.testing.assert_allclose(check, model, rtol=1.0e-9, atol=1.0e-9, equal_nan=True)
        np.testing.assert_allclose(slopes, actual, rtol=1.0e-9, atol=1.0e-9, equal_nan=True)
        no_info = ~np.stack(
            [v != 0 for k, v in x.items() if vix or not k.startswith("vix_")], axis=2
        ).any(2)
        np.testing.assert_equal(raw[no_info], model[no_info])
        outputs["with_vix" if vix else "without_vix"] = dict(
            max_slope_diff=float(np.max(np.abs(actual - slopes))),
            max_adjusted_diff=float(np.nanmax(np.abs(model - check))),
            unmodified_known_states=int((no_info & np.isfinite(raw).all(2)).sum()),
        )
    # Later dates are used only for archive availability counts, never scores or returns.
    later = pd.read_csv(folder / "coverage.csv").query("date>=20250101 and scheduled==390")
    file_dates = pd.read_csv(path / "coverage.csv", usecols=["session", "rth_rows"])
    file_dates["date"] = file_dates.session.str.replace("-", "").astype(int)
    right = later[["date"]].merge(file_dates, on="date", how="left")
    outputs["file_coverage_only"] = {
        str(y): dict(scheduled=len(g), with_rth=int((g.rth_rows > 0).sum()))
        for y, g in right.groupby(right.date // 10000)
    }
    return outputs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "results", "path", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--quotes", type=Path)
    args = p.parse_args()
    results = audit(args.folder, args.results, args.quotes, args.path)
    print(results, flush=True)
    args.output.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
