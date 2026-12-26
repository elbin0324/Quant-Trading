"""Time-aligned SPY forecasts from three price streams, minute context and option strikes."""

from collections import Counter

import numpy as np

from .sp_gamma import Surface, pair_books
from .sp_setup import C, H, L, O, V, attempts, context
from .sp_sync import sessions

GRID = np.arange(2100, 22801, 90)
BP = 10000


def lookup(tape, t):
    """Return decision eligibility and as-of histories. Never consult the next row."""
    stamps = tape[:, 0]
    times = t[:, None] - np.arange(0, 301, 3)
    indices = np.searchsorted(stamps, times, side="right") - 1
    lag = times - stamps[indices.clip(min=0)]
    ok = (indices[:, -1] >= 0) & (lag[:, 0] <= 3) & (lag.max(axis=1) <= 6)
    gaps = np.cumsum(np.r_[0, np.diff(stamps) > 6])
    ok &= gaps[indices[:, 0]] == gaps[indices[:, -1]]
    ages = []
    for price in tape[:, 1:].T:
        last = np.maximum.accumulate(np.where(np.r_[True, np.diff(price) != 0], stamps, -1))
        ages.append(t - last[indices[:, 0]])
    ages = np.array(ages).T
    ok &= ages.max(axis=1) <= 30
    return ok, indices[ok], ages[ok], lag[ok, 0]


def mark(tape, t):
    """Keep missing future marks as NaNs, including the last tick before a feed outage."""
    scheduled = t[:, None] + [6, 66, 9, 69]
    i = tape[:, 0].searchsorted(scheduled)
    clipped = i.clip(max=len(tape) - 1)
    valid = (i < len(tape)) & (tape[clipped, 0] - scheduled <= 6)
    return np.where(valid, tape[clipped, 1], np.nan)


def exposure(out, key, d, weights, move, basis=None):
    """Gaussian localization around spot on the ex-ante volatility scale."""
    w = weights / weights.sum(axis=-1, keepdims=True)
    localized = w * np.exp(-0.5 * d**2)
    mass = localized.sum(axis=1)
    out[key + "_mass"] = mass
    out[key + "_pull"] = (localized * d).sum(axis=1)
    out[key + "_impulse"] = mass * move
    if basis is not None:
        out[key + "_basis"] = mass * basis


def features(tape, bars, history, surface):
    """Feature timestamps only. M is the exclusive end of the eligible minute prefix."""
    ctx = context(history)
    if ctx is None or surface is None or len(tape) == 0:
        return None
    grid = GRID[GRID // 60 - 1 <= len(bars)]
    ok, index, ages, lag = lookup(tape, grid)
    t = grid[ok]
    if not t.size:
        return None
    m = t // 60 - 1
    spots = tape[index[:, 0], 1]
    sample = tape[index, 1:]
    old = np.stack(history[-20:])

    def square_moves(window):
        return (BP * np.log(window[..., C] / window[..., O])) ** 2

    same = square_moves(old[:, m - 1]).mean(axis=0)
    recent = square_moves(bars[m[:, None] - np.arange(1, 21)]).mean(axis=1)
    sigma = np.maximum(1.0, np.sqrt((same + recent) / 2))

    def move(asset, i):
        return BP * np.log(sample[:, 0, asset] / sample[:, i, asset]) / sigma

    def distance(level):
        return BP * np.log(level / spots) / sigma

    impulse = move(0, 20)
    trailing = m[:, None] - np.arange(1, 6)
    rel = np.log(bars[trailing, V].sum(axis=1) / np.median(old[:, trailing, V].sum(axis=2), axis=0))
    low = bars[trailing, L].min(axis=1)
    high = bars[trailing, H].max(axis=1)
    end = bars[m - 1, C]
    reclaim = ((low < ctx.low) & (end > ctx.low)) * 1.0 - (
        (high > ctx.high) & (end < ctx.high)
    ) * 1.0
    confirmed = np.zeros(len(t))
    for event in attempts(bars, ctx):
        signal = event.signal()
        if signal is not None:
            confirmed += event.side * ((m > signal) & (m <= signal + 5))
    price = dict(
        spy_3=move(0, 1),
        spy_12=move(0, 4),
        spy_60=impulse,
        vol=np.log(sigma),
        clock=t / 23400,
        age=ages[:, 0],
        timestamp_lag=lag,
        volume=rel,
        prior_high=distance(ctx.high),
        prior_low=distance(ctx.low),
        reclaim=reclaim,
        volume_reclaim=reclaim * rel,
        confirmed=confirmed,
    )
    round_d = (
        BP * np.log((np.rint(spots[:, None]) + np.arange(-5, 6)) / spots[:, None]) / sigma[:, None]
    )
    exposure(price, "round", round_d, np.ones(11), impulse)
    ratio = BP * np.log(sample[:, :, 1] / sample[:, :, 0])
    basis = (ratio[:, 0] - np.median(ratio[:, 1:], axis=1)) / sigma
    cross = dict(
        dislocation=basis,
        es_12=move(1, 4),
        nq_12=move(2, 4),
        relative_60=move(2, 20) - move(1, 20),
        es_age=ages[:, 1],
        nq_age=ages[:, 2],
        age_basis=ages[:, 0] * basis,
        round_basis=price["round_mass"] * basis,
    )
    # At least 60s behind the clock. The walls for a rejection must predate its range.
    grid5 = np.arange(25, m.max() + 1, 5)
    table = surface.reprice(grid5, bars[grid5 - 1, C])
    j = (m - 25) // 5
    d = BP * np.log(table["levels"][None, :] / spots[:, None]) / sigma[:, None]
    oi, gex = {}, {}
    for side in ("call", "put"):
        w = table[side + "s"]
        exposure(oi, "oi_" + side, d, table["oi_" + side], impulse, basis)
        exposure(gex, "gamma_" + side, d, w[j], impulse, basis)
        wall = table[side + "_wall"]
        # Use the latest wall with timestamp <= beginning of the five-bar range.
        prev = wall[j - 1]
        gex[side + "_shift"] = BP * np.log(wall[j] / prev) / sigma
        gex[side + "_crowding_change"] = np.diff(w.max(axis=1) / w.sum(axis=1))[j - 1]
        gex[side + "_rejection"] = (
            ((high >= prev) & (end < prev)) if side == "call" else ((low <= prev) & (end > prev))
        ) * 1.0
    groups = (price, cross, oi, gex)
    x = np.column_stack([col for group in groups for col in group.values()])
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite intraday feature")
    return t, spots, sigma, x, [list(g) for g in groups]


def build(days, source):
    stream = iter(sessions(source))
    nxt = next(stream, None)
    dates, history, matrices = [], [], []
    skipped = Counter()
    order = None
    for day, recent, older in pair_books(source / "spy-options.csv.gz", days):
        bars = days[day]
        prior = history[-20:]
        history.append(bars)
        if day < "2021" or day >= "2026":
            continue
        year = day[:4]
        while nxt and nxt[0] < day:
            nxt = next(stream, None)
        if not nxt or nxt[0] != day:
            skipped[year + " no tape"] += 1
            continue
        tape = nxt[1]
        if context(prior) is None:
            skipped[year + " history"] += 1
            continue
        surface = Surface.prepare(day, prior[-1][-1, C], recent, older)
        if surface is None:
            skipped[year + " options"] += 1
            continue
        prepared = features(tape, bars, prior, surface)
        if prepared is None:
            skipped[year + " no eligible clocks"] += 1
            continue
        t, spot, sigma, x, groups = prepared
        if order is not None and order != groups:
            raise ValueError("Inconsistent feature order")
        order = groups
        dates.extend([day] * len(t))
        matrices.append(np.column_stack([t, spot, sigma, mark(tape, t), x]))
    if not matrices:
        raise ValueError("No eligible sessions in synchronized dataset")
    return np.array(dates), np.vstack(matrices), order, dict(skipped)
