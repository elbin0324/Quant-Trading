"""Causal SPY chart measurements for V1. See docs/v1-chart.md for the event rules."""

import numpy as np

O, H, L, C, V = range(5)  # noqa: E741
BP = 10_000.0
TICK = 0.01
EPS = 1e-8
WINDOW = 5


def _pivot(price, start, fallback, sign):
    """Last confirmed swing and direction vs its predecessor before each window."""
    # The last equal extreme on a plateau needs two strictly lower bars on its
    # right for a high. Negating prices gives the mirrored rule for a low.
    p = sign * price[: start.max()]
    w = np.lib.stride_tricks.sliding_window_view(p, 5)
    peak = (w[:, 2] >= w[:, :2].max(axis=1)) & (w[:, 2] > w[:, 3:].max(axis=1))
    centers = np.flatnonzero(peak) + 2
    count = np.searchsorted(centers + 2, start, side="left")
    values = np.r_[0.0, price[centers]]
    last = values[count]
    prior = values[np.maximum(count - 1, 0)]
    return np.where(count, last, fallback), np.where(count >= 2, np.sign(last - prior), 0)


def _levels(bars, old, start):
    """Freeze all levels before the first event bar, even the pivot confirmations."""
    trailing = start[:, None] - np.arange(1, 21)
    high = bars[trailing, H].max(axis=1)
    low = bars[trailing, L].min(axis=1)
    ph, higher_high = _pivot(bars[:, H], start, high, 1)
    pl, higher_low = _pivot(bars[:, L], start, low, -1)
    levels = dict(
        prior_high=np.full(len(start), old[-1, :, H].max()),
        prior_low=np.full(len(start), old[-1, :, L].min()),
        or_high=np.full(len(start), bars[:30, H].max()),
        or_low=np.full(len(start), bars[:30, L].min()),
        range_high=high,
        range_low=low,
        pivot_high=ph,
        pivot_low=pl,
    )
    return levels, (higher_high + higher_low) / 2


def _events(bars, window, levels, ranks):
    """Classify the first probe of each level. Axes are decision, level, minute."""
    start = window[:, 0]
    # Orient each path as a potential long. A former high can act as support.
    # Ties have no approach side, so neither direction receives a vote.
    side = np.sign(bars[start - 1, C, None] - levels)

    def oriented(column):
        return side[..., None] * (bars[window, column][:, None, :] - levels[..., None])

    op, high, low, close = map(oriented, (O, H, L, C))
    adverse = np.minimum(high, low)
    favorable = np.maximum(high, low)
    minute = np.arange(WINDOW)

    def first(mask):
        return np.where(mask.any(axis=2), mask.argmax(axis=2), WINDOW)

    def at(series, index):
        # WINDOW is a sentinel. Callers separately require a valid event.
        return np.take_along_axis(series, np.minimum(index, WINDOW - 1)[..., None], axis=2)[..., 0]

    hit = first(adverse <= -TICK + EPS)
    seen = hit < WINDOW
    later = minute > hit[..., None]
    rejection = ~seen & (adverse.min(axis=2) <= EPS) & (close[..., -1] > EPS)
    swept = seen & (at(op, hit) >= -EPS) & (at(close, hit) > EPS)
    crossed = seen & (at(close, hit) < -EPS)

    # Continuation requires every subsequent close to hold the other side.
    breakout = crossed & (~later | (close < -EPS)).all(axis=2)
    back = first(later & (favorable >= -EPS))
    break_retest = breakout & (back < WINDOW) & (at(op, back) < -EPS)

    # A delayed reclaim follows an outside close. A same-bar sweep and a
    # delayed reclaim are distinct, and both must still hold at the decision.
    recovery = first(later & (close > EPS))
    turn = np.where(swept, hit, recovery)
    after = minute > turn[..., None]
    held = (~after | (close > EPS)).all(axis=2)
    sweep = swept & held
    reclaim = crossed & (recovery < WINDOW) & held

    # Never infer a push or retest within the candle that created its trigger.
    # If a candle both violates the extreme and pushes, the violation wins.
    tested = (minute >= hit[..., None]) & (minute <= turn[..., None])
    extreme = np.where(tested, adverse, np.inf).min(axis=2)
    intact = (~after | (adverse >= extreme[..., None] - EPS)).all(axis=2)
    trigger = at(favorable, turn)
    through = close > trigger[..., None] + EPS
    advance = first(after & through & (close > op + EPS))
    push = (sweep | reclaim) & intact & (advance < WINDOW)
    following = minute > advance[..., None]
    test = first(following & (adverse <= trigger[..., None] + EPS))
    retest = (
        push & (test < WINDOW) & (at(op, test) > trigger + EPS) & (~following | through).all(axis=2)
    )

    def vote(mask):
        # Duplicated or clustered levels cannot multiply a signal.
        bull = (mask & (side > 0)).any(axis=1)
        bear = (mask & (side < 0)).any(axis=1)
        return bull.astype(float) - bear

    strength = ranks[np.arange(len(ranks))[:, None], np.minimum(hit, WINDOW - 1)]
    return dict(
        rejection=vote(rejection),
        sweep=vote(sweep),
        reclaim=vote(reclaim),
        push=vote(push),
        retest=vote(retest),
        breakout=-vote(breakout),
        break_retest=-vote(break_retest),
        sweep_volume=vote(sweep) * np.where(sweep, strength, 0).max(axis=1),
        break_volume=-vote(breakout) * np.where(breakout, strength, 0).max(axis=1),
    )


def _location(close, high, low):
    return ((close - low) - (high - close)) / np.maximum(high - low, TICK)


def features(bars, history, t) -> dict[str, np.ndarray]:
    """Return one float per decision minute per feature, using only bars[:t].

    Supply a continuous regular-session OHLCV prefix and the preceding 20
    complete 390-minute sessions, oldest first. t is an integer vector.
    """
    t = np.asarray(t)
    if t.ndim != 1 or not t.size or t.dtype.kind not in "iu" or t.min() < 35 or t.max() > len(bars):
        raise ValueError("Expected decision minutes from 35 through the observed prefix length")
    t = t.astype(np.intp, copy=False)
    bars = np.asarray(bars[: t.max()], dtype=float)
    old = np.asarray(history[-20:], dtype=float)
    if bars.shape != (t.max(), 5) or old.shape != (20, 390, 5):
        raise ValueError("Expected OHLCV and 20 complete prior sessions")
    if any(not np.isfinite(a).all() or (a <= 0).any() for a in (bars, old)):
        raise ValueError("Expected finite positive prices and share volumes")

    end = t - 1
    start = t - WINDOW
    window = start[:, None] + np.arange(WINDOW)
    op, high, low, close, vol = bars.T
    p = close[end]

    def distance(price):
        return (p / price - 1) * BP

    # Session-to-date calculations use expanding totals, never the full day.
    vwap = np.cumsum((high + low + close) / 3 * vol) / np.cumsum(vol)
    prior_close = np.r_[op[0], close[:-1]]
    tr = np.maximum(high, prior_close) - np.minimum(low, prior_close)
    atr = np.maximum(tr[t[:, None] - np.arange(1, 11)].mean(axis=1), TICK)
    before = np.maximum(tr[start[:, None] - np.arange(1, 21)].mean(axis=1), TICK)
    day_range = old[:, :, H].max(axis=1) - old[:, :, L].min(axis=1)
    travel = np.abs(close - prior_close)[t[:, None] - np.arange(1, 9)].sum(axis=1)
    high5 = high[window].max(axis=1)
    low5 = low[window].min(axis=1)
    levels, bias = _levels(bars, old, start)
    matrix = np.column_stack(list(levels.values()))
    above = np.where(matrix > p[:, None] + EPS, matrix, np.inf).min(axis=1)
    below = np.where(matrix < p[:, None] - EPS, matrix, -np.inf).max(axis=1)

    # Use the same clock minutes on each prior day to remove opening/closing
    # volume seasonality. Midranks make identical histories neutral.
    baseline = old[:, window, V]
    recent = vol[window]
    ranks = (baseline < recent).mean(axis=0) + 0.5 * (baseline == recent).mean(axis=0)
    total = recent.sum(axis=1)
    normal = np.median(baseline.sum(axis=2), axis=0)
    last_ratio = vol[end] / np.median(baseline[:, :, -1], axis=0)
    earlier_ratio = recent[:, :-1].sum(axis=1) / np.median(baseline[:, :, :-1].sum(axis=2), axis=0)
    clv = _location(close, high, low)
    lower_wick = np.minimum(op, close) - low
    upper_wick = high - np.maximum(op, close)
    return dict(
        session=t / 390,
        gap=np.full(len(t), (op[0] / old[-1, -1, C] - 1) * BP),
        intraday=distance(op[0]),
        move1=distance(close[end - 1]),
        move3=distance(close[end - 3]),
        move8=distance(close[end - 8]),
        move20=distance(close[end - 20]),
        body=distance(op[end]),
        vwap=distance(vwap[end]),
        vwap_slope=(vwap[end] / vwap[start - 1] - 1) * BP,
        efficiency=(p - close[end - 8]) / np.maximum(travel, TICK),
        close_location=_location(p, high5, low5),
        session_location=_location(
            p, np.maximum.accumulate(high)[end], np.minimum.accumulate(low)[end]
        ),
        wick=((lower_wick - upper_wick) / np.maximum(high - low, TICK))[end],
        span5=(high5 - low5) / p * BP,
        atr10=atr / p * BP,
        compression=np.log(np.maximum(tr[window].mean(axis=1), TICK) / before),
        volatility=np.full(len(t), np.median(day_range / old[:, -1, C]) * BP),
        volume_rank=ranks[:, -1],
        relative_volume=np.log(total / normal),
        volume_surge=np.log(last_ratio / earlier_ratio),
        pressure=(recent * clv[window]).sum(axis=1) / total,
        swing_bias=bias,
        **{name: distance(level) for name, level in levels.items()},
        round_1=distance(np.maximum(1, np.floor(p + 0.5))),
        round_5=distance(5 * np.maximum(1, np.floor(p / 5 + 0.5))),
        room_up=(np.minimum(above, np.floor(p) + 1) - p) / p * BP,
        room_down=(p - np.maximum(below, np.ceil(p) - 1)) / p * BP,
        **_events(bars, window, matrix, ranks),
    )
