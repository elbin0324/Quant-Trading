"""Conservative, lagged equity-index futures and volatility snapshot controls."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .features import past_sum

PEERS = ("nq", "rty", "vix")
OPEN = 55_800
AGE = 9
VERSION = "peer-state-1"


def minute_marks(snapshot):
    """Return 390 past marks, one per completed minute, and freshness flags.

    Minute m at array index m is the last sample through second m*60+59.
    A decision using SPY bar t consumes earlier column t-1.
    """
    a = np.asarray(snapshot)
    if a.ndim != 2 or a.shape[1] != 5 or len(a) == 0:
        raise ValueError("Expected seconds, ES, NQ, RTY and VIX")
    sec, prices = a[:, 0], a[:, 1:]
    if (
        not np.isfinite(sec).all()
        or not (np.diff(sec) > 0).all()
        or sec[0] < 0
        or sec[-1] >= 82800
        or not (np.floor(sec) == sec).all()
    ):
        raise ValueError("Malformed peer snapshot clock")
    cutoff = OPEN + np.arange(390) * 60 + 59
    lookup = np.searchsorted(sec, cutoff, side="right") - 1
    idx = np.maximum(lookup, 0)
    present = (lookup >= 0) & (cutoff - sec[idx] <= AGE)
    good = np.isfinite(prices) & (prices > 0)
    change = np.zeros_like(good)
    change[1:] = good[1:] & good[:-1] & (prices[1:] != prices[:-1]) & (np.diff(sec)[:, None] <= AGE)
    last = np.maximum.accumulate(np.where(change, sec[:, None], -np.inf), axis=0)
    age = cutoff[:, None] - last[idx]
    recent = age <= np.array([90.0, 90.0, 90.0, 180.0])
    valid = present[:, None] & good[idx] & recent
    return np.where(valid, prices[idx], np.nan), present, good[idx], age


def marks(path, dates):
    """Build a private grid. Missing days and rejected quotes stay explicitly missing."""
    date_path = Path(path)
    quotes = np.full((len(dates), 390, 4), np.nan)
    audit = []
    for i, date in enumerate(dates):
        s = str(int(date))
        file = date_path / f"{s[:4]}-{s[4:6]}-{s[6:]}.npy"
        if not file.exists():
            continue
        arr = np.load(file, allow_pickle=False)
        if not len(arr):
            continue
        quote, present, available, age = minute_marks(arr)
        quotes[i] = quote
        record = dict(date=int(date), samples=len(arr), observed=int(present.sum()))
        for j, key in enumerate(("es", *PEERS)):
            record[key] = int(np.isfinite(quote[:, j]).sum())
            record[key + "_stale"] = int(
                (present & available[:, j] & ~np.isfinite(quote[:, j])).sum()
            )
        audit.append(record)
    return quotes, audit


def moments(quotes):
    """Summarize nonoverlapping five-minute moves for future relative-volatility fits."""
    grid = np.log(quotes)
    r = np.diff(grid[:, 4::5], axis=1)
    r = np.clip(r, -np.array([0.02, 0.02, 0.02, 0.2]), np.array([0.02, 0.02, 0.02, 0.2]))
    summary = []
    for j in range(1, 4):
        ok = np.isfinite(r[:, :, 0]) & np.isfinite(r[:, :, j])
        a = np.where(ok, r[:, :, 0], 0.0)
        b = np.where(ok, r[:, :, j], 0.0)
        summary.append(
            np.stack(
                [
                    ok.sum(axis=1),
                    np.sum(a * a, axis=1),
                    np.sum(a * b, axis=1),
                    np.sum(b * b, axis=1),
                ],
                axis=1,
            )
        )
    return np.stack(summary, axis=1)


def residuals(quotes, times, *, lag=1, history=None):
    """Remove synchronous ES exposure with coefficients known before each date.

    The first usable anchor is the end of the first regular-session minute.
    '390' means the full observed prefix, never an overnight return.
    """
    clock = np.asarray(times) - lag
    if lag < 1 or int(lag) != lag or clock.min() < 1 or clock.max() >= 390:
        raise ValueError("Future or unavailable peer clock")
    clock = clock.astype(int)
    grid = np.log(quotes)
    features = {}
    syn = moments(quotes)
    if history is not None:
        old = np.asarray(history, dtype=float)
        if (
            old.ndim != 3
            or old.shape[1:] != (3, 4)
            or old.shape[0] > 40
            or not np.isfinite(old).all()
        ):
            raise ValueError("Expected no more than 40 preceding peer moment records")
        syn = np.concatenate([old, syn])
    rolled = past_sum(syn, 40)[-len(quotes) :]
    for j, peer in enumerate(PEERS, 1):
        count, aa, ab, bb = rolled[:, j - 1, :].T
        beta = ab / np.maximum(aa, 1e-10)
        variance = np.maximum(0.0, bb - beta * ab) / np.maximum(count, 1.0)
        sd = np.sqrt(variance)
        ready = (count >= 770) & (sd > 1e-5) & (aa > 1e-8)
        for window in (10, 30, 390):
            anchor = np.maximum(0, clock - window)
            length = clock - anchor
            es = grid[:, clock, 0] - grid[:, anchor, 0]
            own = grid[:, clock, j] - grid[:, anchor, j]
            scale = np.maximum(sd[:, None], 1e-5) * np.sqrt(length / 5.0)
            innovation = (own - beta[:, None] * es) / scale
            exists = np.isfinite(innovation) & ready[:, None]
            if window != 390:
                exists &= length == window
            # No fresh VIX at the anchor through 2024. Keep this channel inert.
            if peer == "vix" and window == 390:
                exists[:] = False
            features[f"{peer}_{window}"] = np.where(exists, np.clip(innovation, -3.0, 3.0), 0.0)
    return features


def adjust(panel, raw, features, *, include_vix=False, history=None, state_out=None, learn=True):
    """Update only after the full session. For scoring alone pass learn=False.

    With history, inputs must start strictly after its final update. Exported
    statistics exclude all raw observations and are compatible with JSON.
    """
    names = [
        f"{key}_{period}"
        for key in PEERS
        for period in (10, 30, 390)
        if (include_vix or key != "vix") and f"{key}_{period}" in features
    ]
    n = len(names)
    if raw.shape != (*panel.valid.shape, 2) or n == 0:
        raise ValueError("Need aligned raw 90m predictions and peer features")
    if not len(panel.dates) or not np.all(np.diff(panel.dates) > 0):
        raise ValueError("Expected strictly ordered session dates")
    if history is None:
        gram = np.zeros((n, n))
        rhs = np.zeros(n)
        last = 0
    else:
        gram = np.array(history["gram"], dtype=float)
        rhs = np.array(history["rhs"], dtype=float)
        last = int(history["last"])
        if (
            names != history["names"]
            or gram.shape != (n, n)
            or rhs.shape != (n,)
            or not np.isfinite(gram).all()
            or not np.isfinite(rhs).all()
            or panel.dates[0] <= last
        ):
            raise ValueError("Peer state configuration or vintage mismatch")
    slopes = np.zeros((len(panel.dates), n))
    deltas = np.zeros(panel.valid.shape)
    z = np.stack([features[k] for k in names], axis=-1) * 0.02
    if not np.isfinite(z).all():
        raise ValueError("Missing peers must be encoded as unavailable evidence")
    if learn:
        if panel.y is None:
            raise ValueError("No paired labels for updating peer calibration")
        fitted = (raw[:, :, 0] - raw[:, :, 1]) / (2 * panel.risk)
        actual = panel.y[:, :, 2, :].clip(-4.0, 4.0)
        residual = 0.5 * (actual[:, :, 0] - actual[:, :, 1]) - fitted
        usable = panel.valid & (panel.times <= 359) & np.isfinite(residual)
    half_life = np.exp2(-1.0 / 504.0)
    for i in range(len(panel.dates)):
        slopes[i] = np.linalg.solve(gram + 0.25 * np.eye(n), rhs)
        deltas[i] = z[i] @ slopes[i]
        if not learn:
            continue
        ok = usable[i]
        gram *= half_life
        rhs *= half_life
        if ok.any():
            x = z[i, ok]
            gram += (x.T @ x) / len(x)
            rhs += (x.T @ residual[i, ok]) / len(x)
        last = int(panel.dates[i])
    if state_out is not None:
        state_out.update(names=names, gram=gram.tolist(), rhs=rhs.tolist(), last=last)
    scores = raw + (deltas * panel.risk)[:, :, None] * np.array([1.0, -1.0])
    return scores, slopes


def score(
    panel,
    raw,
    quotes,
    *,
    prior=None,
    snapshot=None,
    learn=True,
    lag=1,
    include_vix=False,
    mask_roll=False,
):
    """Raw proposals plus peer correction, optional portable end-of-day snapshot."""
    if quotes.shape != (len(panel.dates), 390, 4):
        raise ValueError("Peer minute marks must align with every input day")
    if np.isinf(quotes).any() or (quotes <= 0).any():
        raise ValueError("Use positive prices and NaN for missing quotes")
    old = None if prior is None else prior["moments"]
    if prior is not None and (
        prior["lag"] != lag
        or prior["include_vix"] != include_vix
        or prior.get("mask_roll", False) != mask_roll
        or prior.get("version", VERSION) != VERSION
    ):
        raise ValueError("Changed peer specification")
    if mask_roll:
        quotes = exclude_roll(quotes, panel.dates)
    features = residuals(quotes, panel.times, lag=lag, history=old)
    state = {}
    result, slopes = adjust(
        panel, raw, features, include_vix=include_vix, history=prior, state_out=state, learn=learn
    )
    if snapshot is not None:
        if not learn:
            raise ValueError("End-of-day snapshots require completed outcomes")
        saved = moments(quotes)
        if old is not None:
            saved = np.concatenate([np.asarray(old), saved])
        snapshot.update(
            **state,
            moments=saved[-40:].tolist(),
            lag=int(lag),
            include_vix=bool(include_vix),
            mask_roll=bool(mask_roll),
            version=VERSION,
        )
    return result, slopes


def roll_window(dates, *, offset=0):
    """Conservative exclusion from eight days before quarterly third Friday through Friday.

    The offset moves the window into non-quarterly months for comparison.
    This is an uncertainty window because actual delivery identifiers are absent.
    """
    import pandas as pd

    if offset not in (0, 1, 2):
        raise ValueError("Calendar offset must be 0, 1 or 2")
    d = pd.to_datetime(np.asarray(dates).astype(str), format="%Y%m%d")
    third = pd.to_datetime([f"{x.year}-{x.month:02d}-15" for x in d])
    friday = third + pd.to_timedelta((4 - third.weekday) % 7, unit="D")
    remaining = (friday - d).days
    return ((d.month % 3) == offset) & (remaining >= 0) & (remaining <= 8)


def exclude_roll(quotes, dates):
    masked = quotes.copy()
    masked[roll_window(dates)] = np.nan
    return masked


def save_state(path, state):
    """Store only rolling sufficient statistics and specification fields."""
    if state.get("version") != VERSION or not state.get("last"):
        raise ValueError("Missing or invalid end-of-session state")
    content = json.dumps(state, allow_nan=False, sort_keys=True, separators=(",", ":"))
    Path(path).write_text(content + "\n", encoding="utf-8")


def load_state(path):
    """Read finite numeric parameters only, without opaque executable objects."""
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    if state.get("version") != VERSION or not state.get("last"):
        raise ValueError("Missing or invalid peer snapshot")
    n = len(state["names"])
    gram = np.asarray(state["gram"], dtype=float)
    rhs = np.asarray(state["rhs"], dtype=float)
    previous = np.asarray(state["moments"], dtype=float)
    if (
        n not in (6, 9)
        or gram.shape != (n, n)
        or rhs.shape != (n,)
        or previous.ndim != 3
        or previous.shape[1:] != (3, 4)
        or not 1 <= len(previous) <= 40
        or not all(np.isfinite(x).all() for x in (gram, rhs, previous))
        or not np.allclose(gram, gram.T)
        or np.linalg.eigvalsh(gram).min() < -1e-8
    ):
        raise ValueError("Malformed peer calibration")
    return state
