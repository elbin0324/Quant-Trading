"""Validated Python interface and auditable account reports."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from .config import Config
from .native import kernel, market_arrays


@dataclass
class Replay:
    decisions: pd.DataFrame
    trades: pd.DataFrame
    fills: pd.DataFrame
    stops: pd.DataFrame
    daily: pd.DataFrame
    summary: dict


# Column order matches account.cpp.
_PLAN = [
    "day",
    "t",
    "side",
    "risk",
    "hold",
    "parts",
    "first",
    "second",
    "third",
    "trail",
    "activate",
    "weight",
    "review_after",
    "review_exit",
    "notional_weight",
]
_ROW = [
    "status",
    "cash_before",
    "day_before",
    "qty",
    "reserve",
    "entry_t",
    "entry",
    "exit_t",
    "reason",
    "gross",
    "friction",
    "fees",
    "net",
    "equity",
    "initial_stop",
    "final_stop",
    "amendments",
    "ambiguous",
    "wicks",
    "min_mark",
    "max_mark",
    "mark_dd",
    "exits",
    "deadline",
    "floor_hit",
    "daily_hit",
    "gap_t",
    "over_risk",
    "entry_s",
    "exit_s",
    "gap_s",
    "review_event",
    "margin_hit",
]
_FILL = [
    "minute",
    "reason",
    "qty",
    "reference",
    "price",
    "gross",
    "friction",
    "fees",
    "net",
    "stop",
    "second",
]
_STATUS = [
    "unknown",
    "filled",
    "busy",
    "short_disabled",
    "missing",
    "too_late",
    "floor",
    "unfunded",
    "cancel_gap",
    "excess_gross",
    "cooldown",
    "unresolved",
    "frozen",
    "daily_halt",
]
_ACTION = [
    "none",
    "entry",
    "target1",
    "target2",
    "target3",
    "stop",
    "trail",
    "timeout",
    "cutoff",
    "signal",
    "trim",
    "gap",
    "unresolved",
    "review",
]
_CONTROL = [
    "exit_long",
    "exit_short",
    "trim_long",
    "trim_short",
    "stop_long",
    "stop_short",
]


_DEFAULT = Config()


@lru_cache
def _verify_layout():
    sizes = np.empty(5, dtype=np.int32)
    kernel("account", "I", "execution_layout")(sizes)
    expected = [len(_PLAN), len(_ROW), len(_FILL), len(_CONTROL), len(_DEFAULT.array())]
    if sizes.tolist() != expected:
        raise RuntimeError("Execution layouts disagree. Reload Python and rebuild local kernels.")


def _plans(orders, days):
    _verify_layout()
    df = pd.DataFrame(orders).copy()
    if len(df) == 0:
        df = pd.DataFrame(columns=_PLAN)
    required = set(_PLAN[:4]) - set(df)
    if required:
        raise ValueError(f"missing order fields {required}")
    if "review_exit" not in df and "review_event" in df:
        df["review_exit"] = df["review_event"].eq(1.0)
    defaults = {
        "review_after": 45 if "review_exit" in df else 0,
        "review_exit": False,
        "hold": 45,
        "parts": 1,
        "first": 0.0,
        "second": 0.0,
        "third": 0.0,
        "trail": 0.0,
        "activate": df["risk"],
        "weight": 1.0,
        "notional_weight": 1.0,
    }
    for k, v in defaults.items():
        if k not in df:
            df[k] = v
    matrix = df[_PLAN].to_numpy(dtype=np.float64)
    if not np.isfinite(matrix).all():
        raise ValueError("all order fields must be finite")
    (
        day,
        t,
        side,
        risk,
        hold,
        parts,
        a,
        b,
        c,
        trail,
        activate,
        weight,
        review,
        flag,
        cap,
    ) = matrix.T
    invalid = (
        (day < 0)
        | (day >= days)
        | (day != np.floor(day))
        | (t < 0)
        | (t >= 390)
        | (t != np.floor(t))
        | (np.abs(side) != 1)
        | (risk <= 0)
        | (hold < 1)
        | (hold > 390)
        | (hold != np.floor(hold))
        | (parts < 1)
        | (parts > 3)
        | (parts != np.floor(parts))
        | (a < 0)
        | (b < 0)
        | (c < 0)
        | ((b > 0) & ((a <= 0) | (b <= a) | (parts < 2)))
        | ((c > 0) & ((b <= 0) | (c <= b) | (parts < 3)))
        | (cap <= 0.0)
        | (cap > 1.0)
        | (review < 0)
        | (review > 390)
        | (review != np.floor(review))
        | ((flag != 0) & (flag != 1))
        | ((flag != 0) & (review < 1))
        | (trail < 0)
        | (activate < 0)
        | (weight <= 0)
        | (weight > 1)
    )
    if invalid.any():
        raise ValueError(f"invalid order at input row {np.flatnonzero(invalid)[0]}")
    ix = np.lexsort((t, day))
    if len(ix) and (np.diff((day * 390 + t)[ix]) == 0).any():
        raise ValueError("select one proposal per decision minute before simulation")
    return ix, np.ascontiguousarray(matrix[ix])


def _control_matrix(controls, days):
    result = np.zeros((days, 390, len(_CONTROL)))
    if controls is None:
        return result
    for key, value in controls.items():
        if key not in _CONTROL:
            raise ValueError(f"unknown control {key}")
        arr = np.asarray(value)
        if arr.shape != (days, 390):
            raise ValueError(f"expected (D,390) for {key}")
        col = _CONTROL.index(key)
        if col < 4 and arr.dtype != bool and ((arr != 0) & (arr != 1)).any():
            raise ValueError(f"control {key} must be boolean")
        result[..., col] = arr
    return result


def _frames(dates, ix, plan, out, ledger, amendments, cfg):
    dec = pd.DataFrame(np.column_stack((plan, out)), columns=_PLAN + _ROW)
    # Keep the future-valued input out of the returned order ledger.
    dec.drop(columns="review_exit", inplace=True)
    for col in ("day", "t", "side", "hold", "parts", "review_after"):
        dec[col] = dec[col].astype(np.int64)
    dec.insert(0, "order_id", ix)
    dec.insert(2, "date", dates[dec["day"].to_numpy()])
    dec["status"] = np.take(_STATUS, dec["status"].to_numpy(dtype=int))
    dec["reason"] = np.take(_ACTION, dec["reason"].fillna(0).to_numpy(dtype=int))
    trades = dec.loc[dec["status"].isin(["filled", "unresolved"])].copy().reset_index(drop=True)
    trades["qty"] = trades["qty"].astype(int)
    trades["entry_t"] = trades["entry_t"].astype(int)
    trades["exit_t"] = trades["exit_t"].astype(int)
    indices, legs = np.where(np.isfinite(ledger[..., 0]))
    fills = pd.DataFrame(ledger[indices, legs], columns=_FILL)
    for col in ("minute", "qty"):
        fills[col] = fills[col].astype(int)
    fills["reason"] = np.take(_ACTION, fills["reason"].to_numpy(dtype=int))
    fills["leg"] = legs
    fills["side"] = plan[indices, 2].astype(int) * np.where(legs == 0, 1, -1)
    stops = pd.DataFrame(amendments[:, 1:], columns=["effective_t", "stop"])
    stops["effective_t"] = stops["effective_t"].astype(int)
    stops.insert(0, "requested_t", stops["effective_t"] - cfg.delay)
    for frame, indexes in ((fills, indices), (stops, amendments[:, 0].astype(int))):
        days = plan[indexes, 0].astype(int)
        frame.insert(0, "order_id", ix[indexes])
        frame.insert(1, "day", days)
        frame.insert(2, "date", dates[days])
    return dec, trades, fills, stops


def _rollup(trades, dates, cfg):
    n = len(dates)
    days = trades["day"].to_numpy(dtype=int)
    counts = np.bincount(days, minlength=n)
    daily = pd.DataFrame({"day": np.arange(n), "date": dates, "trades": counts})
    for field in (
        "gross",
        "friction",
        "fees",
        "net",
        "wicks",
        "ambiguous",
        "over_risk",
    ):
        daily[field] = np.bincount(days, weights=trades[field], minlength=n).round(2)
    daily["equity"] = (cfg.cash + np.cumsum(daily["net"].to_numpy())).round(2)
    unknown = trades["status"].eq("unresolved").any()
    if unknown:
        daily.loc[days[-1] :, ["net", "gross", "fees", "friction", "equity"]] = np.nan
    starts = trades["cash_before"].to_numpy()
    tops = starts + trades["max_mark"].to_numpy()
    lows = starts + trades["min_mark"].to_numpy()
    prior_peak = np.maximum.accumulate(np.r_[cfg.cash, tops])[:-1]
    path_dd = np.maximum(prior_peak - lows, trades["mark_dd"].to_numpy())
    daily_dd = np.zeros(n)
    np.maximum.at(daily_dd, days, path_dd)
    daily["marked_drawdown"] = np.maximum.accumulate(daily_dd).round(2)
    if unknown:
        daily.loc[days[-1] :, "marked_drawdown"] = np.nan
    pnl = trades["net"].to_numpy()
    final = None if unknown else round(float(cfg.cash + pnl.sum()), 2)
    summary = {
        "resolved": not bool(unknown),
        "trades": len(days),
        "days": n,
        "active_days": int((counts > 0).sum()),
        "starting_equity": cfg.cash,
        "ending_equity": final,
        "net": None if unknown else round(final - cfg.cash, 2),
        "marked_drawdown": None if unknown else round(float(path_dd.max(initial=0.0)), 2),
        "ambiguous": int(trades["ambiguous"].sum()),
        "wicks": int(trades["wicks"].sum()),
        "over_risk": int(trades["over_risk"].sum()),
        "gaps": int((trades["gap_t"] >= 0).sum()),
    }
    return daily, summary


def _sample_arrays(samples, days):
    if samples is None:
        return (0, np.empty(0, np.int64), np.empty(0, np.int32), np.empty(0))
    offset = np.ascontiguousarray(samples["offset"], dtype=np.int64)
    sec = np.ascontiguousarray(samples["sec"], dtype=np.int32)
    price = np.ascontiguousarray(samples["price"], dtype=float)
    if (
        offset.shape != (days + 1,)
        or offset[0]
        or np.any(np.diff(offset) < 0)
        or sec.shape != (offset[-1],)
        or price.shape != sec.shape
    ):
        raise ValueError("provide aligned offset, sec and price for all days")
    backward = np.diff(sec) <= 0
    backward[(offset[1:-1][(offset[1:-1] > 0) & (offset[1:-1] < len(sec))] - 1)] = False
    if (
        backward.any()
        or np.any(sec < 0)
        or np.any(sec >= 23400)
        or not np.isfinite(price).all()
        or np.any(price <= 0)
    ):
        raise ValueError("samples need chronological seconds and positive prices")
    return 1, offset, sec, price


def simulate(data, orders, config=_DEFAULT, controls=None, samples=None):
    """Run one continuous account over the supplied dates, sorted by day and t."""
    bars, valid = market_arrays(data)
    dates = np.asarray(data["dates"], dtype=np.int64)
    if dates.shape != (len(bars),) or (np.diff(dates) <= 0).any():
        raise ValueError("dates must be a strictly increasing vector of length D")
    ix, plan = _plans(orders, len(dates))
    ctl = _control_matrix(controls, len(dates))
    out = np.full((len(ix), len(_ROW)), np.nan)
    ledger = np.full((len(ix), 4, len(_FILL)), np.nan)
    # Exclusivity means at most one live amendment per minute across all orders.
    amendments = np.empty((390 * min(len(ix), len(dates)), 3))
    count = np.zeros(1, dtype=np.int32)
    kernel("account", "DDBDiDDDDIiLID", "account_v3")(
        config.array(),
        bars,
        valid,
        plan,
        len(ix),
        ctl,
        out,
        ledger,
        amendments,
        count,
        *_sample_arrays(samples, len(dates)),
    )
    dec, trades, fills, stops = _frames(
        dates, ix, plan, out, ledger, amendments[: count[0]], config
    )
    daily, summary = _rollup(trades, dates, config)
    return Replay(dec, trades, fills, stops, daily, summary)


@dataclass
class Counterfactual:
    paths: pd.DataFrame
    fills: pd.DataFrame
    stops: pd.DataFrame


def matched(data, positions, config=_DEFAULT, controls=None, samples=None):
    """Change exits on a copy of Replay.trades. Paths may overlap, no account.

    Keep original date, clock, side, entry, order_id and quantity. Update
    hold, parts, targets or trail in the copy before passing it here.
    """
    bars, valid = market_arrays(data)
    dates = np.asarray(data["dates"], dtype=np.int64)
    if dates.shape != (len(bars),) or (np.diff(dates) <= 0).any():
        raise ValueError("dates must match data")
    ix, plan = _plans(positions, len(dates))
    src = positions.iloc[ix]
    out = np.full((len(ix), len(_ROW)), np.nan)
    keys = ["cash_before", "day_before", "qty", "reserve", "entry_t", "entry"]
    if samples is not None:
        keys += ["entry_s"]
    values = src[keys].to_numpy(dtype=float)
    if (
        not np.isfinite(values).all()
        or src["order_id"].duplicated().any()
        or not np.array_equal(src["date"].to_numpy(), dates[plan[:, 0].astype(int)])
        or not np.all(src["entry_t"].to_numpy() == plan[:, 1] + config.delay)
        or np.any(src["entry_t"] >= config.cutoff)
        or np.any(src["qty"] < src["parts"])
        or np.any(src["qty"] != np.floor(src["qty"]))
        or np.any(src["qty"] > 1e7)
        or np.any(src["entry"] <= 0)
        or src["status"].ne("filled").any()
    ):
        raise ValueError("need same dates, arrival clock and valid quantities for all paths")
    out[:, [_ROW.index(k) for k in keys]] = values
    ledger = np.full((len(ix), 4, len(_FILL)), np.nan)
    # Alternatives can overlap. Count one change per bar on *each* path.
    amendments = np.empty((int(plan[:, 4].sum()), 3))
    count = np.zeros(1, dtype=np.int32)
    ctl = _control_matrix(controls, len(dates))
    kernel("account", "DDBDiDDDDIiLID", "matched_v3")(
        config.array(),
        bars,
        valid,
        plan,
        len(ix),
        ctl,
        out,
        ledger,
        amendments,
        count,
        *_sample_arrays(samples, len(dates)),
    )
    if np.isnan(out[:, 0]).any():
        raise ValueError("a frozen entry does not match this tape")
    _, paths, fills, stops = _frames(
        dates,
        src["order_id"].to_numpy(),
        plan,
        out,
        ledger,
        amendments[: count[0]],
        config,
    )
    paths = paths.drop(columns=["equity", "floor_hit", "daily_hit", "over_risk"])
    return Counterfactual(paths, fills, stops)
