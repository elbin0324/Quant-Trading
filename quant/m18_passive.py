"""What a posted MES order at a price range edge could have earned on a fixed clock."""

from collections import Counter

import numpy as np
import pandas as pd

GRID = tuple(range(59400, 77401, 1800))
OHLC = ["open", "high", "low", "close"]
SHIFTS = {"real": 0, "near": 0.5, "far": -0.5}
MODES = ("now", "delay")
FEES = (247, 122, 372)
TAKER = 372
COLUMNS = [
    "date",
    "s",
    "symbol",
    "prior_n",
    "low",
    "high",
    "close",
    "open",
    "window_n",
    "first",
    "later",
    "exit",
    "side",
    "level",
    "status",
    "market_gross",
    *(f"{name}_{k}" for name in SHIFTS for k in ("limit", "gross", *MODES)),
]


def contracts(raw):
    """Select the previous ES volume leader's MES expiry. No backfill or switch on gaps."""
    from tools.m3_volume_check import local_minutes, validate

    b = raw.loc[raw.symbol.str.fullmatch(r"M?ES[HMUZ][0-9]", na=False)].copy()
    validate(b)
    b.index = local_minutes(pd.to_datetime(b.ts_event, utc=True))
    shifted = b.index + pd.Timedelta(hours=6)
    b["day"] = shifted.normalize()
    if (
        b.empty
        or not b.rtype.eq(33).all()
        or not b.publisher.eq(1).all()
        or not b.instrument.gt(0).all()
        or not b.index.is_monotonic_increasing
        or b.duplicated(["ts_event", "symbol"]).any()
        or b.groupby("symbol").instrument.nunique().ne(1).any()
        or (b.index.hour == 17).any()
        or (shifted.dayofweek >= 5).any()
    ):
        raise ValueError("Unexpected dated futures schema or timestamps")
    es = b.loc[b.symbol.str.startswith("ES")]
    totals = es.groupby(["day", "symbol"]).volume.sum().unstack().sort_index(axis=1)
    leaders = totals.idxmax(axis=1).shift(1).dropna()
    b["minute"] = shifted.hour * 60 + shifted.minute
    mes = b.loc[b.symbol.eq("M" + b.day.map(leaders))]
    groups = {day: group for day, group in mes.groupby("day")}
    for day, leader in leaders.items():
        bars = np.full((1380, 4), np.nan)
        if day in groups:
            g = groups[day]
            bars[g.minute.to_numpy()] = g[OHLC].to_numpy()
        yield day.date().isoformat(), "M" + leader, bars


def proposal(low, high, close):
    """Fade the nearer extreme, choosing the side without seeing the opening print."""
    if close <= low or close >= high:
        return "outside", None, None
    if close - low == high - close:
        return "tie", None, None
    return ("ready", 1, low) if close - low < high - close else ("ready", -1, high)


def orders(side, level, opening, first, later, terminal):
    """Classify three separate orders without resolving uncertain queues by assumption."""
    if side not in (-1, 1) or side * (opening - level) <= 0.5:
        raise ValueError("Opening trade does not permit all three orders")
    out = {"market_gross": 5 * side * (terminal - opening)}
    for name, shift in SHIFTS.items():
        limit = level + side * shift
        later_distance = side * (later - limit)
        distance = min(side * (first - limit), later_distance)
        out[name + "_limit"] = limit
        out[name + "_gross"] = 5 * side * (terminal - limit)
        out[name + "_now"] = "must" if distance < 0 else "may" if distance == 0 else "none"
        out[name + "_delay"] = "must" if later_distance < 0 else "may" if distance <= 0 else "none"
    return out


def opportunity(day, symbol, bars, s):
    """Use [T−31,T−1) for the signal and [T,T+5) for execution, in minutes."""
    if s not in GRID or bars.shape != (1380, 4):
        raise ValueError("Unexpected clock or OHLC grid")
    t = s // 60
    prior, live = bars[t - 31 : t - 1], bars[t : t + 5]
    n = int(np.isfinite(prior).all(axis=1).sum())
    m = int(np.isfinite(live).all(axis=1).sum())
    row = dict(date=day, symbol=symbol, s=s, prior_n=n, window_n=m)
    if n != 30:
        return dict(row, status="prior_gap")
    low, high, close = prior[:, 2].min(), prior[:, 1].max(), prior[-1, 3]
    row.update(low=low, high=high, close=close)
    status, side, level = proposal(low, high, close)
    if status != "ready":
        return dict(row, status=status)
    row.update(side=side, level=level)
    opening = live[0, 0]
    if not np.isfinite(opening):
        return dict(row, status="open_gap")
    row.update(open=opening)
    if side * (opening - level) <= 0.50:
        return dict(row, status="crossed")
    if m != 5:
        return dict(row, status="window_gap")
    adverse = live[:, 2 if side == 1 else 1]
    first, later = adverse[0], side * min(side * adverse[1:])
    row.update(first=first, later=later)
    terminal = bars[t + 15, 0]
    if not np.isfinite(terminal):
        return dict(row, status="exit_gap")
    row.update(exit=terminal, status="ok")
    row.update(orders(side, level, opening, first, later, terminal))
    return row


def panel(raw):
    rows = [opportunity(day, symbol, bars, s) for day, symbol, bars in contracts(raw) for s in GRID]
    return pd.DataFrame(rows, columns=COLUMNS).astype({"side": "Int64"})


def _validate(frame):
    """Recover the order decision and queue status from the exported clock evidence."""
    if (
        list(frame) != COLUMNS
        or frame.duplicated(["date", "s"]).any()
        or not frame.s.isin(GRID).all()
        or not frame.symbol.str.fullmatch(r"MES[HMUZ][0-9]", na=False).all()
        or frame.groupby("date").symbol.nunique().ne(1).any()
        or not frame.prior_n.isin(range(31)).all()
        or not frame.window_n.isin(range(6)).all()
        or frame.date.isna().any()
    ):
        raise ValueError("Unexpected MES contract, clock or counts")
    prices = frame[["low", "high", "close", "open", "first", "later", "exit"]].to_numpy(float)
    present = prices[~np.isnan(prices)]
    if not np.isfinite(present).all() or (present <= 0).any() or (present % 0.25).any():
        raise ValueError("Expected positive MES ticks")
    for r in frame.itertuples(index=False):
        if r.prior_n != 30:
            status = "prior_gap"
        else:
            if not r.low <= r.close <= r.high:
                raise ValueError("Invalid trailing range")
            status, side, level = proposal(r.low, r.high, r.close)
            if status == "ready":
                if r.side != side or r.level != level:
                    raise ValueError("Changed side or limit")
                if np.isnan(r.open):
                    status = "open_gap"
                elif side * (r.open - level) <= 0.5:
                    status = "crossed"
                elif r.window_n != 5:
                    status = "window_gap"
                else:
                    if not side * (r.open - r.first) >= 0 or np.isnan(r.later):
                        raise ValueError("Invalid adverse prices")
                    status = "exit_gap" if np.isnan(r.exit) else "ok"
        if r.status != status:
            raise ValueError("Inconsistent order status")
        if status == "ok":
            expected = orders(side, level, r.open, r.first, r.later, r.exit)
            if any(getattr(r, k) != v for k, v in expected.items()):
                raise ValueError("Inconsistent execution evidence")
    inactive = frame.loc[frame.status.ne("ok"), "market_gross":]
    if inactive.notna().any().any():
        raise ValueError("Unexpected outcomes outside supported orders")


def _bounds(gross, states, fee, n):
    """Dollars on one lot. Optional fill dollars are split by payoff sign."""
    y = np.rint(gross.to_numpy() * 100).astype(np.int64) - fee
    must = states.eq("must").to_numpy()
    may = states.eq("may").to_numpy()
    a = int(y[must].sum())
    w = int(y[may & (y > 0)].sum())
    loss = -int(y[may & (y < 0)].sum())
    lo, hi = a - loss, a + w
    return dict(
        must=int(must.sum()),
        may=int(may.sum()),
        none=int((~must & ~may).sum()),
        A=a / 100,
        W=w / 100,
        L=loss / 100,
        bounds=[lo / 100, hi / 100],
        selection_upper=(a + max(0, w - loss)) / 100,
        per_opportunity=[lo / (100 * n), hi / (100 * n)],
    )


def study(frame):
    """Keep all supported inactive slots in the denominator. Gaps remain unsupported."""
    frame = frame.reset_index(drop=True)
    _validate(frame)
    q = frame.loc[frame.status.eq("ok")]
    unsupported = frame.status.str.endswith("_gap")
    n = len(frame) - int(unsupported.sum())
    if not n:
        raise ValueError("No supported opportunities")
    coverage = dict(
        days=int(frame.date.nunique()),
        slots=len(frame),
        supported=n,
        unsupported=len(frame) - n,
        statuses=dict(Counter(frame.status)),
        active_dates=int(q.date.nunique()),
        contracts=dict(Counter(frame.drop_duplicates("date").symbol)),
    )
    gross = round(float(q.market_gross.sum()) * 100)
    market = dict(
        n=len(q),
        gross=gross / 100,
        fee=TAKER / 100,
        net=(gross - TAKER * len(q)) / 100,
        per_opportunity=(gross - TAKER * len(q)) / (100 * n),
    )
    scenarios = {}
    for mode in MODES:
        result = scenarios[mode] = {}
        for fee in FEES:
            books = {
                name: _bounds(q[name + "_gross"], q[name + "_" + mode], fee, n) for name in SHIFTS
            }
            # Independent feasible queue choices yield conservative half-cent contrasts.
            delta = [
                round(
                    books["real"]["bounds"][i]
                    - 0.5 * (books["near"]["bounds"][1 - i] + books["far"]["bounds"][1 - i]),
                    3,
                )
                for i in (0, 1)
            ]
            books["contrast"] = dict(bounds=delta, per_opportunity=[v / n for v in delta])
            result[f"{fee / 100:.2f}"] = books
    daily = []
    for day, rows in frame.groupby("date"):
        tally = {
            mode + "_" + k: int(rows["real_" + mode].eq(k).sum())
            for mode in MODES
            for k in ("must", "may")
        }
        daily.append(
            dict(
                date=day,
                ok=int(rows.status.eq("ok").sum()),
                unsupported=int(unsupported.loc[rows.index].sum()),
                **tally,
            )
        )
    return dict(coverage=coverage, market=market, scenarios=scenarios, daily=daily)
