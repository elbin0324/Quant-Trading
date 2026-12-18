"""Offline ES direction and execution-clock diagnostics on 2020–23 regular minutes."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m5_market, m5_quality, m7_exit
from quant.m2_sim import COST, MAX_GAP, USD, sessions
from quant.m3_replay import tape

DATA = Path("data")
CLOCK = 60 * np.arange(931, 1230) + 2  # 09:31:02 through 14:29:02, Eastern.
OUTCOMES = ("before_entry", "to_12s", "to_60s", "to_10m", "to_90m", "barriers")
SIGNS = ("fade_last_move", "catch_up", "minute", "half_hour", "peers_5m", "volume_burst", "nq_flow")


def minutes(day, name):
    raw = np.load(DATA / name / f"{day}.npy", allow_pickle=False)
    out = np.full((1380, raw.shape[1]), np.nan)
    out[raw[:, 0].astype(int)] = raw
    return out


def signs(a, i, start, bars, flow):
    """Use only observed prices and minute rows ending at least two seconds earlier."""
    t, p, nq, rty = a[:, :4].T
    s = t[i]
    m = (s.astype(int) - 2) // 60

    def past(seconds):
        j = t.searchsorted(s - seconds, side="right") - 1
        return np.where(j >= start[i], j, i)

    one, five, thirty = past(60), past(300), past(1800)
    dn = np.sign(nq[i] - nq[i - 1])
    dr = np.sign(rty[i] - rty[i - 1])
    together = (p[i] == p[i - 1]) & (dn == dr)
    peers = (nq[i] / nq[five] + rty[i] / rty[five]) / 2
    both_moved = (nq[i] != nq[five]) & (rty[i] != rty[five])
    volume = bars[:, 5]
    burst = volume[m - 1] > 2 * volume[m[:, None] - np.arange(2, 17)].mean(axis=1)
    previous = t.searchsorted(m * 60) - 1
    paired = (m * 60 - t[previous] <= 6) & (abs(flow[m - 1, 2] - nq[previous]) <= 10)
    trend = np.sign(p[i] - p[one])
    return dict(
        fade_last_move=-np.sign(p[i] - p[i - 1]),
        catch_up=np.where(together, dn, 0),
        minute=trend,
        half_hour=np.sign(p[i] - p[thirty]),
        peers_5m=np.where(both_moved, np.sign(peers - p[i] / p[five]), 0),
        volume_burst=np.where(burst, trend, 0),
        nq_flow=np.where(paired, np.sign(flow[m - 1, 6]), 0),
    )


def observations(day, counts):
    counts["scheduled"] += 1
    if m5_quality.roll_window(day):
        counts["roll"] += 1
        return
    if not (DATA / "m2" / f"{day}.npy").exists():
        counts["missing"] += 1
        return
    a, _ = tape(DATA, day, False)
    t, p = a[:, 0].astype(int), a[:, 1]
    candidate = t.searchsorted(CLOCK)
    candidate = candidate[candidate < len(t)]
    timely = t[candidate] <= CLOCK[: len(candidate)] + MAX_GAP
    quality = m5_quality.assess(day, a, candidate, data=DATA)
    i = candidate[timely & quality.ok.to_numpy()]
    if not len(i):
        return
    start, _ = m5_market._history(t, p, np.r_[True, np.diff(t) > MAX_GAP])
    directions = signs(a, i, start, minutes(day, "m3bars"), minutes(day, "m4flow"))
    features = m5_market.features(day, a, i)
    values = np.full((len(i), len(OUTCOMES)), np.nan)

    # Replay the barriers on all eligible decisions with a usable range estimate.
    # This includes gaps that would invalidate the fixed-horizon diagnostic below.
    for n, (k, atr, stale) in enumerate(zip(i, features.g_atr, features.g_stale, strict=True)):
        if stale:
            counts["no_range"] += 1
            continue
        trade = m7_exit.replay(day, t, p, k, m7_exit.distance(atr))
        counts[trade["reason"]] += 1
        if trade["reason"] not in ("cancel", "unresolved"):
            values[n, -1] = trade["gross"] / USD

    # Compare clock horizons on a common, retrospectively complete set of paths.
    j = t.searchsorted(t[i, None] + [6, 12, 60, 600, 5400])
    complete = (j[:, -1] < len(t)) & (start[np.minimum(j[:, -1], len(t) - 1)] == start[i])
    marks = p[j[complete]]
    values[complete, 0] = marks[:, 0] - p[i[complete]]
    values[complete, 1:-1] = marks[:, 1:] - marks[:, :1]
    out = pd.DataFrame(values, columns=OUTCOMES)
    return out.assign(day=day, s=t[i], **directions)


def report(frame, counts):
    x = frame[list(OUTCOMES)]
    complete = x.to_90m.notna()
    counts.update(
        eligible=len(x),
        eligible_dates=frame.day.nunique(),
        complete=int(complete.sum()),
        complete_dates=frame.day[complete].nunique(),
        resolved=int(x.barriers.notna().sum()),
    )
    counts.setdefault("unresolved", 0)
    month = frame.day.str[:7]
    n = month.nunique()
    draws = np.random.default_rng(701).integers(n, size=(5000, n))

    def measure(direction):
        oriented = x.mul(direction.replace(0, np.nan), axis=0)
        # The two exit clocks have different coverage. Difference requires both endpoints.
        oriented["paired_change"] = oriented.barriers - oriented.to_90m
        groups = oriented.groupby(month)
        totals = groups.sum().to_numpy()[draws].sum(axis=1)
        sizes = groups.count().to_numpy()[draws].sum(axis=1)
        low, high = np.quantile(totals / sizes, [0.025, 0.975], axis=0)
        return dict(
            windows=oriented.count().to_dict(),
            points=oriented.mean().to_dict(),
            low=dict(zip(oriented, low, strict=True)),
            high=dict(zip(oriented, high, strict=True)),
            yearly=oriented.groupby(frame.day.str[:4]).mean().to_dict(),
        )

    # With a position on every observed outcome, gross move = (2*q - 1) * mean |move|,
    # where q is the correctly signed share of absolute movement.
    width = x.drop(columns="before_entry").abs().mean()
    opening = frame.s < 57660  # 09:31 through 10:00, inclusive of the 10:00 decision.
    return dict(
        coverage=dict(counts),
        months=n,
        mean_absolute_points=width.to_dict(),
        required_share={
            str(cost): (0.5 + cost / (2 * USD * width)).to_dict() for cost in (COST, 6.22)
        },
        directions={name: measure(frame[name]) for name in SIGNS},
        exploratory=dict(
            early_trend=measure(frame.half_hour.where(opening)),
            later_trend=measure(frame.half_hour.where(~opening)),
            later_volume=measure(frame.volume_burst.where(~opening)),
        ),
    )


def main():
    counts = Counter()
    days = sessions("2020-01-01", "2023-12-31")
    frame = pd.concat((observations(day, counts) for day in days), ignore_index=True)
    print(json.dumps(report(frame, counts), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
