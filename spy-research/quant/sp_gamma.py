"""Time-stamped SPY options surfaces. Unsigned dollar gamma per 1% spot move."""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from .sp_setup import C, H, L, O, V, clock


@dataclass(frozen=True)
class Book:
    asof: str
    keys: np.ndarray  # date ordinal * 1e7 + strike in thousandths
    expiry: np.ndarray
    strikes: np.ndarray
    oi: np.ndarray  # N x 2, columns are calls and puts
    iv: np.ndarray

    @classmethod
    def from_frame(cls, asof, frame):
        """Preserve expiry / strike pairs. Do not convert missing observations to zero."""
        exp = frame.expiry.to_numpy(dtype="datetime64[D]").astype(np.int64)
        k = frame.strike.to_numpy(float)
        right = frame.right.to_numpy()
        oi = frame.open_interest.to_numpy(float)
        vol = frame.iv.to_numpy(float)
        if (
            not np.isin(right, ["C", "P"]).all()
            or not np.isfinite(k).all()
            or np.any((k <= 0) | (k >= 10000))
            or np.any(exp < 0)
        ):
            raise ValueError(f"Invalid SPY option series on {asof}")
        keys, inv = np.unique(
            exp * 10_000_000 + np.rint(k * 1000).astype(np.int64), return_inverse=True
        )
        put = (right == "P").astype(int)
        if np.unique(inv * 2 + put).size != len(exp):
            raise ValueError(f"Duplicate SPY series on {asof}")
        positions = np.full((len(keys), 2), np.nan)
        iv = positions.copy()
        positions[inv, put] = oi
        iv[inv, put] = vol
        return cls(asof, keys, keys // 10_000_000, (keys % 10_000_000) / 1000.0, positions, iv)


def books(path):
    """Read in bounded chunks. Each block can end in the middle of a date."""
    columns = ["date", "expiry", "right", "strike", "open_interest", "iv"]
    tail = None
    for frame in pd.read_csv(path, usecols=columns, chunksize=300_000):
        frame = pd.concat([tail, frame], ignore_index=True)
        if not frame.date.is_monotonic_increasing:
            raise ValueError("Expected daily chains in ascending date order")
        final = frame.date.iloc[-1]
        tail = frame[frame.date == final]
        for day, sub in frame[frame.date != final].groupby("date", sort=False):
            yield day, Book.from_frame(day, sub)
    if tail is not None and len(tail):
        day = tail.date.iloc[0]
        yield day, Book.from_frame(day, tail)


def pair_books(path, dates):
    """Keep only the last two *scheduled* sessions, regardless of archive gaps."""
    stream = iter(books(path))
    nxt = next(stream, None)
    previous = older = None
    for day in dates:
        while nxt and nxt[0] < day:
            nxt = next(stream, None)
        yield day, previous, older
        older = previous
        previous = nxt[1] if nxt and nxt[0] == day else None


def gamma(spot, strike, sigma, years):
    """Zero-carry European approximation, N'(d1)/(S sigma sqrt(T))."""
    width = sigma * np.sqrt(years)
    d = np.log(spot / strike) / width + 0.5 * width
    return np.exp(-0.5 * d * d) / (np.sqrt(2 * np.pi) * spot * width)


@dataclass
class Surface:
    asof: str
    day: str
    expiry_days: np.ndarray
    strikes: np.ndarray
    iv: np.ndarray
    current: np.ndarray
    change: np.ndarray
    coverage: float
    matched: float

    @classmethod
    def prepare(cls, day, prior_spot, recent, older):
        if recent is None or older is None:
            return None
        if not older.asof < recent.asof < day:
            raise ValueError("Option data must strictly precede the SPY trading date")
        dte = recent.expiry - int(np.datetime64(day, "D").astype(np.int64))
        eligible = (
            (dte >= 0) & (dte <= 30) & (np.abs(recent.strikes / prior_spot - 1) <= 0.07 + 1e-12)
        )
        valid = np.isfinite(recent.oi).all(axis=1) & (recent.oi >= 0).all(axis=1)
        mask = eligible & valid
        if mask.sum() < 8:
            return None
        strikes = recent.strikes[mask]
        dte = dte[mask]
        positions = recent.oi[mask]
        # A single IV per strike, based on the earlier close. Favor the OTM side
        # rather than the often ill-conditioned intrinsic-value dominated quote.
        iv = recent.iv[mask, np.asarray(recent.strikes[mask] < prior_spot, dtype=int)]
        usable = (iv >= 0.03) & (iv <= 3) & np.isfinite(iv)
        iv[~usable] = np.nan
        for days in np.unique(dte):
            indices = dte == days
            support = indices & usable
            if support.sum() >= 2:
                iv[indices] = np.interp(strikes[indices], strikes[support], iv[support])
            else:
                iv[indices] = np.nan
        good = np.isfinite(iv)
        if good.sum() < 8 or good.sum() / eligible.sum() < 0.80:
            return None
        keys = recent.keys[mask][good]
        current = positions[good]
        if (current.sum(axis=0) <= 0).any():
            return None
        _, here, there = np.intersect1d(keys, older.keys, assume_unique=True, return_indices=True)
        previous = older.oi[there]
        common = np.isfinite(previous).all(axis=1) & (previous >= 0).all(axis=1)
        if not common.any():
            return None
        delta = np.zeros_like(current)
        delta[here[common]] = current[here[common]] - previous[common]
        return cls(
            recent.asof,
            day,
            dte[good],
            strikes[good],
            iv[good],
            current,
            delta,
            float(good.sum() / eligible.sum()),
            float(common.sum() / len(keys)),
        )

    def reprice(self, minutes, spots):
        """One vectorized valuation for each timestamp. No cross-time input."""
        minutes = np.asarray(minutes)
        spots = np.asarray(spots, dtype=float)
        if (
            len(spots) != len(minutes)
            or (spots <= 0).any()
            or not np.isfinite(spots).all()
            or ((minutes < 0) | (minutes >= 390)).any()
        ):
            raise ValueError("Need positive SPY prices and session times before the close")
        years = (self.expiry_days[None, :] + (390 - minutes[:, None]) / 1440.0) / 365.0
        s = spots[:, None]
        # Gamma per $1, 100 shares, 1% shock. Output in millions of USD.
        factor = gamma(s, self.strikes[None, :], self.iv[None, :], years) * s * s / 1_000_000
        levels, inv = np.unique(self.strikes, return_inverse=True)

        def aggregate(values):
            return np.vstack(
                [np.bincount(inv, weights=row, minlength=len(levels)) for row in values]
            )

        calls = aggregate(factor * self.current[:, 0])
        puts = aggregate(factor * self.current[:, 1])
        if (calls.sum(axis=1) <= 0).any() or (puts.sum(axis=1) <= 0).any():
            raise ValueError("Degenerate gamma surface")
        return dict(
            spot=spots,
            minutes=minutes,
            levels=levels,
            calls=calls,
            puts=puts,
            call_wall=levels[calls.argmax(axis=1)],
            put_wall=levels[puts.argmax(axis=1)],
            oi_call=aggregate(self.current[:, 0][None, :])[0],
            oi_put=aggregate(self.current[:, 1][None, :])[0],
            delta_call=(factor * self.change[:, 0]).sum(axis=1),
            delta_put=(factor * self.change[:, 1]).sum(axis=1),
            zero=(factor * (self.current.sum(axis=1) * (self.expiry_days == 0))).sum(axis=1),
        )


def display(surface, table):
    frames = []
    for i, minute in enumerate(table["minutes"]):
        calls, puts = table["calls"][i], table["puts"][i]
        strikes = table["levels"]
        top = np.argsort(calls + puts)[-15:]
        keep = np.unique(
            np.r_[top, calls.argmax(), puts.argmax(), np.argmin(abs(strikes - table["spot"][i]))]
        )
        bars = [
            [float(strikes[j]), round(float(calls[j]), 4), round(float(puts[j]), 4)] for j in keep
        ]
        frames.append(
            dict(
                time=clock(int(minute)),
                spot=float(table["spot"][i]),
                call=float(table["call_wall"][i]),
                put=float(table["put_wall"][i]),
                calls=round(float(calls.sum()), 4),
                puts=round(float(puts.sum()), 4),
                bars=bars,
            )
        )
    return dict(date=surface.day, asof=surface.asof, frames=frames)


def features(bars, ctx, surface):
    """One row per clock boundary using bars closed before that instant.

    Returns four consecutive feature groups. A leading 09:55 surface supplies
    walls that were observable before the first five-minute signal window.
    """
    times = np.arange(25, min(len(bars), 380) + 1, 5)
    if len(times) < 2:
        return None
    prev = times - 1
    s = bars[prev, C]
    table = surface.reprice(times, s)
    k = table["levels"]
    times = times[1:]
    end = times - 1
    p = s[1:]
    window = end[:, None] - np.arange(4, -1, -1)
    low = bars[window, L].min(axis=1)
    high = bars[window, H].max(axis=1)
    change = p / s[:-1] - 1
    price = dict(
        session=times / 390,
        weekday=np.full(len(times), date.fromisoformat(surface.day).weekday()),
        intraday=(p / bars[0, O] - 1) * 10000,
        move1=(p / bars[end - 1, C] - 1) * 10000,
        move5=change * 10000,
        move20=(p / bars[end - 20, C] - 1) * 10000,
        span=(high - low) / p * 10000,
        close_location=(p - low) / np.maximum(high - low, 0.01),
        volatility=np.full(len(times), ctx.volatility),
        relative_volume=np.log(
            bars[window, V].sum(axis=1) / np.median(ctx.volumes[:, window].sum(axis=2), axis=0)
        ),
        prior_high=(p / ctx.high - 1) * 10000,
        prior_low=(p / ctx.low - 1) * 10000,
        low_rejection=((low < ctx.low) & (p > ctx.low)) * 1.0,
        high_rejection=((high > ctx.high) & (p < ctx.high)) * 1.0,
    )
    for interval in (1, 5, 10):
        price[f"round_{interval}"] = (p / interval - np.round(p / interval)) * interval
    oi, enriched, signed = {}, {}, {}
    ca = table["calls"]
    pu = table["puts"]
    gross = (ca + pu).sum(axis=1)
    near = np.abs(k[None, :] / p[:, None] - 1) <= 0.005
    for side, weights in (("call", ca), ("put", pu)):
        raw = table["oi_" + side]
        top = k[raw.argmax()]
        oi[side + "_strike"] = (top / p - 1) * 10000
        oi[side + "_concentration"] = np.full(len(p), raw.max() / raw.sum())
        oi[side + "_near"] = (near * raw).sum(axis=1) / raw.sum()
        wall = table[side + "_wall"]
        enriched[side + "_distance"] = (wall[1:] / p - 1) * 10000
        enriched[side + "_shift"] = np.diff(wall) / p * 10000
        enriched[side + "_share"] = weights[1:].max(axis=1) / weights[1:].sum(axis=1)
        enriched[side + "_oi_change"] = table["delta_" + side][1:] / gross[1:]
        # Compare the traversed range to the previously fixed strike.
        if side == "call":
            rejected = (s[:-1] < wall[:-1]) & (high >= wall[:-1]) & (p < wall[:-1])
        else:
            rejected = (s[:-1] > wall[:-1]) & (low <= wall[:-1]) & (p > wall[:-1])
        enriched[side + "_rejection"] = rejected * 1.0
        enriched[side + "_volume_interaction"] = rejected * price["relative_volume"]
    oi["put_call"] = np.full(len(p), np.log(table["oi_put"].sum() / table["oi_call"].sum()))
    enriched["gross_log"] = np.log(gross[1:])
    enriched["near_share"] = ((ca[1:] + pu[1:]) * near).sum(axis=1) / gross[1:]
    enriched["expiry_share"] = table["zero"][1:] / gross[1:]
    enriched["gamma_change"] = np.diff(np.log(gross))
    signature = (ca - pu).sum(axis=1) / gross
    signed["signed_scenario"] = signature[1:]
    signed["signed_shift"] = np.diff(signature)
    signed["signed_trend"] = signature[1:] * change * 10000
    groups = [price, oi, enriched, signed]
    x = np.column_stack([col for family in groups for col in family.values()])
    if not np.isfinite(x).all():
        raise ValueError("Invalid SPY model input")
    return times, x, [list(group) for group in groups], table
