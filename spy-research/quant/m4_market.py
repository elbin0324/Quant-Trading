"""Market context known before an ES level decision. No future bars or payoffs."""

import csv
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

from .m3_levels import PERIODS

CASH = 55800
END = 79200
BINS = 276


def profile(bars):
    """Contiguous 70% value area around a volume mode. Approximate, not exchange VAP."""
    price = np.rint((bars[:, 2:5].sum(axis=1) / 3) * 2).astype(int)
    bottom = price.min()
    hist = np.bincount(price - bottom, weights=bars[:, 5])
    peak = int(hist.argmax())
    a = b = peak
    weight = hist[peak]
    need = hist.sum() * 0.70
    while weight < need and (a or b + 1 < len(hist)):
        if b + 1 == len(hist) or (a and hist[a - 1] >= hist[b + 1]):
            a -= 1
            weight += hist[a]
        else:
            b += 1
            weight += hist[b]
    return (peak + bottom) * 0.5, (a + bottom) * 0.5, (b + bottom) * 0.5


def sampled_bars(tape, aux):
    m = tape[:, 0].astype(int) // 60
    ix = np.r_[0, np.where(np.diff(m))[0] + 1]
    qty = aux[:, 0]
    vol = np.add.reduceat(np.where((qty >= 0) & (qty < 50000), qty, 0.0), ix)
    p = tape[:, 1]
    j = np.r_[ix[1:], len(m)] - 1
    keep = (j - ix >= 16) & (vol > 0)
    return np.column_stack(
        [m[ix], p[ix], np.maximum.reduceat(p, ix), np.minimum.reduceat(p, ix), p[j], vol]
    )[keep]


def book(a, proxy):
    m = a[:, 0]
    core = a[(m >= 930) & (m < 1320)]
    if len(core) < 355 or len(a) < 1100 or np.ptp(a[:, 4]) > a[-1, 4] * 0.15:
        return None
    indices = m.astype(int) // 5
    vol = np.bincount(indices, weights=a[:, 5], minlength=BINS)
    rng = np.bincount(indices, weights=a[:, 2] - a[:, 3], minlength=BINS)
    n = np.bincount(indices, minlength=BINS)
    stats = np.column_stack((vol, rng)) / np.maximum(1, n[:, None])
    stats[n < 3] = np.nan
    high, low, close = a[:, 2].max(), a[:, 3].min(), a[-1, 4]
    return dict(
        close=close,
        high=high,
        low=low,
        stats=stats,
        core=(core[:, 2].max(), core[:, 3].min(), core[-1, 4]),
        profile=profile(core),
        proxy=int(proxy),
    )


def references(records):
    """A mapping of day -> earlier context. Records contain only completed sessions."""
    closes = []
    weeks = {}
    ema = {}
    last = []
    for day, row in records:
        today = date.fromisoformat(day)
        week = today.toordinal() - today.weekday()
        daily = []
        state = {}
        if len(last) and (today - last[-1][0]).days <= 5:
            prev = last[-1][1]
            for k in ("high", "low", "close"):
                daily.append(("prior_day_" + k, float(prev[k]), 5))
            daily.extend(
                ("prior_cash_" + k, float(p), 5)
                for k, p in zip(("high", "low", "close"), prev["core"])
            )
            daily.extend(
                ("value_" + k, float(p), 4.5)
                for k, p in zip(("poc", "low", "high"), prev["profile"])
            )
            if week - 7 in weeks:
                h, wlow = weeks[week - 7]
                daily.extend([("prior_week_high", float(h), 5), ("prior_week_low", float(wlow), 5)])
            for n, v in ema.items():
                daily.extend(
                    [
                        (f"ema_{n}_day", float(v), 2),
                        (f"sma_{n}_day", float(np.mean(closes[-n:])), 2),
                    ]
                )
            if len(last) >= 20:
                stats = np.stack([r["stats"] for _, r in last])
                masked = np.ma.masked_invalid(stats)
                typical = np.ma.median(masked, axis=0).filled(0)
                typical[masked.count(axis=0) < 10] = 0
                state = dict(hist=typical, prev=prev, closes=np.array(closes[-21:]))
        yield day, tuple(daily), state
        if row is None:
            continue
        h, wlow = weeks.get(week, (-np.inf, np.inf))
        weeks[week] = max(h, row["high"]), min(wlow, row["low"])
        last.append((today, row))
        last = last[-20:]
        c = row["close"]
        closes.append(c)
        for n in PERIODS:
            if len(closes) >= n:
                ema[n] = ema[n] + 2 * (c - ema[n]) / (n + 1) if n in ema else np.mean(closes[-n:])


def prior_days(data, through):
    """Session calendar and close history only. Use a screened fallback after the archive ends."""
    dates = {
        f.stem
        for name in ("m2", "m3bars")
        for f in (data / name).glob("????-??-??.npy")
        if f.stem <= through
    }

    def records():
        for day in sorted(dates):
            file = day + ".npy"
            source = data / "m3bars" / file
            proxy = not source.exists()
            if proxy:
                a = sampled_bars(
                    np.load(data / "m2" / file, allow_pickle=False),
                    np.load(data / "m3aux" / file, allow_pickle=False),
                )
            else:
                a = np.load(source, allow_pickle=False)
            yield day, book(a, proxy)

    return {d: (levels, state) for d, levels, state in references(records())}


@lru_cache(maxsize=4)
def macro(data: Path):
    with (data / "m4macro.csv").open() as f:
        series = {row["date"]: row for row in csv.DictReader(f)}
    releases = {}
    with (data / "m4news.csv").open() as f:
        for row in csv.DictReader(f):
            releases.setdefault(row["date"], []).append((int(row["s"]), row["name"]))
    return series, releases


def regime(day, s, series, releases):
    value = series.get(day, {})
    if value.get("asof") and value["asof"] >= day:
        raise ValueError("Future VIX close")

    def number(k):
        z = float(value.get(k) or 0)
        return z if np.isfinite(z) else 0.0

    # No pre-release feature based on a revised calendar. Allow a minute of reporting delay.
    seen = [(s - t, name) for t, name in releases.get(day, []) if 60 <= s - t <= 7200]
    info = dict(
        vix_prior=number("vix"),
        vix_short=number("short_ratio"),
        vix_term=number("term_ratio"),
        news_age=min((age for age, _ in seen), default=9000),
        news_any=int(bool(seen)),
        news_large=int(any(name in ("EMPLOYMENT", "FOMC", "CPI") for _, name in seen)),
    )
    return info


def features(a, event, prior, raw, day, series, releases):
    s, i, d, p, atr = (event[k] for k in ("s", "i", "side", "mark", "atr"))
    info = regime(day, s, series, releases)
    wd = date.fromisoformat(day).weekday()
    info.update(
        weekday=wd,
        minutes_to_cash_close=(END - s) / 60,
        clock_vol=0,
        clock_range=0,
        value_distance=0,
        inside_value=0,
        prior_day_pos=0,
        prior_risk=0,
        prior_move=0,
        prior_week_move=0,
        prior_daily_available=0,
        prior_proxy=0,
        overnight=0,
        opening_move=0,
        opening_rel=0,
        opening_seen=0,
        session_net=0,
        market_rv=0,
        session_rv_known=0,
    )
    t = a[: i + 1, 0]
    price = a[: i + 1, 1]
    if prior:
        prev = prior["prev"]
        poc, lo, hi = prev["profile"]
        delta = np.diff(prior["closes"])
        norm = max(1, np.std(delta))
        info.update(
            value_distance=d * (p - poc) / norm,
            inside_value=int(lo <= p <= hi),
            prior_day_pos=d * (p - prev["close"]) / norm,
            prior_risk=norm / p * 1e4,
            prior_move=d * delta[-1] / norm,
            prior_week_move=d * delta[-5:].sum() / norm,
            prior_daily_available=1,
            prior_proxy=prev["proxy"],
        )
        # Use only whole elapsed minutes, normalized to the same five-minute window on 20 past dates.
        if raw is not None:
            end = s // 60
            subset = raw[raw[:, 0].searchsorted(end - 5) : raw[:, 0].searchsorted(end)]
            if len(subset) == 5 and abs(subset[-1, 4] - price[-1]) < max(6, 3 * atr):
                norm = prior["hist"][subset[:, 0].astype(int) // 5].sum(axis=0)
                if min(norm) > 0:
                    info.update(
                        clock_vol=min(20, subset[:, 5].sum() / norm[0]),
                        clock_range=min(20, (subset[:, 2] - subset[:, 3]).sum() / norm[1]),
                    )
    if t[0] < 180 and s > 1800:
        info["session_net"] = d * (p - price[0]) / atr
        if s >= CASH:
            at = t.searchsorted(CASH)
            if t[at] - CASH <= 10:
                info["overnight"] = d * (price[at] - price[0]) / atr
    if s >= CASH + 1800:
        at, by = t.searchsorted([CASH, CASH + 1800])
        if t[at] - CASH <= 10 and t[by] - CASH - 1800 <= 10 and by - at >= 400:
            impulse = d * (price[by] - price[at])
            info.update(
                opening_move=impulse / atr,
                opening_seen=1,
                opening_rel=impulse / max(0.25, np.ptp(price[at : by + 1])),
            )
    # Coarser price scale and a realized volatility estimator independent of the last candle.
    if s >= 3600 and t[event["start"]] <= s - 3600:
        ix = t.searchsorted(np.arange(s - 3600, s + 1, 60), side="right") - 1
        moves = np.diff(price[ix])
        info.update(market_rv=np.sqrt(moves @ moves) / p * 1e4, session_rv_known=1)
    return {"market_" + key: float(value) for key, value in info.items()}


def flow_features(flow, s, nq, side):
    """Lagged completed US index flow. A zero value is distinct from unavailable."""
    z = dict(
        known=0,
        estimated=0,
        net1=0,
        net5=0,
        net15=0,
        turn=0,
        activity=0,
        trade_size=0,
        quality=0,
        impact=0,
        rotation=0,
        aligned=0,
    )
    end = (s - 2) // 60
    if flow is not None and end >= 15 and np.isfinite(nq):
        idx = flow[:, 0].searchsorted(end)
        window = flow[max(idx - 15, 0) : idx]
        if (
            len(window) == 15
            and window[0, 0] == end - 15
            and window[-1, 0] == end - 1
            and abs(window[-1, 2] - nq) < 0.003 * nq
        ):
            vol = window[:, 3]
            delta = side * window[:, 6]
            ret = side * 1e4 * (window[-1, 2] / window[-5, 1] - 1)
            total = vol.sum()
            f5 = delta[-5:].sum() / vol[-5:].sum()
            z.update(
                known=1,
                estimated=window[-1, 8],
                net1=delta[-1] / vol[-1],
                net5=f5,
                net15=delta.sum() / total,
                turn=f5 - delta[:-5].sum() / vol[:-5].sum(),
                activity=vol[-5:].sum() / total,
                trade_size=total / max(1, window[:, 7].sum()),
                quality=window[:, 4:6].sum() / total,
                impact=ret / (1 + abs(delta[-5:].sum()) ** 0.5),
                aligned=ret * f5,
            )
            z["rotation"] = np.count_nonzero(delta[:-1] * delta[1:] < 0)
    return {"flow_" + key: float(value) for key, value in z.items()}
