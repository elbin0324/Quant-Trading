"""Replay one SPY decision from settled files. This module never routes orders."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import exchange_calendars as xc
import numpy as np
import pandas as pd

from ..m28 import context, learning, structure, tape
from ..m28.execution import Config, expected_cost
from ..m28.learning import peers
from ..m28.risk import RESEARCH
from ..m28.structure import auction, combined
from . import confirmation

OPEN_MINUTE = 9 * 60 + 30
WARMUP = 40


def _minute(as_of):
    clock = datetime.strptime(as_of, "%H:%M")
    t = clock.hour * 60 + clock.minute - OPEN_MINUTE - 1
    if not 0 <= t <= 389:
        raise ValueError("Expected a settled minute end from 09:31 through 16:00 Eastern")
    return t


def _prefix(src, date, t, prior):
    dates = src["dates"]
    if dates.ndim != 1 or dates.dtype.kind != "i" or not (np.diff(dates) > 0).all():
        raise ValueError("Expected chronological integer YYYYMMDD dates")
    i = int(np.searchsorted(dates, date))
    if i == len(dates) or dates[i] != date or i < WARMUP:
        raise ValueError("Need the requested day and 40 preceding full session rows")
    window = slice(i - WARMUP, i + 1)
    keys = ("dates", "bars", "valid", "prev", "prev5", *structure.LEVELS)
    data = {k: src[k][window].copy() for k in keys}
    d, bars, good = (data[k] for k in keys[:3])
    if (
        bars.shape != (WARMUP + 1, 390, 5)
        or good.shape != bars.shape[:2]
        or good.dtype.kind != "b"
        or any(data[k].shape != d.shape for k in keys[3:])
    ):
        raise ValueError("Invalid SPY tape dimensions or validity flags")
    cal = xc.get_calendar(
        "XNYS", start=pd.Timestamp(str(d[0])), end=pd.Timestamp(str(date))
    ).schedule
    full = (cal.close - cal.open) == pd.Timedelta(minutes=390)
    schedule = cal.index[full].strftime("%Y%m%d").to_numpy(dtype=int)
    if not np.array_equal(d, schedule):
        raise ValueError("Missing or unexpected XNYS full session in the replay window")
    if prior["last"] != int(d[-2]) or len(prior["moments"]) != WARMUP:
        raise ValueError("Need the immediately preceding full session's 40-day peer state")
    # Destroy even the availability flags of unreleased bars before building any features.
    good[-1, t + 1 :] = False
    bars[-1, t + 1 :, :4] = bars[-1, t, 3]
    bars[-1, t + 1 :, 4] = 0
    if not good[-1, : t + 1].all():
        return None
    if not tape.clean(bars)[good].all() or not good[:-1, -1].all():
        raise ValueError("Invalid settled SPY bars or incomplete historical day")
    return data


def _marks(directory, date, t, closing):
    marks = np.full((1, 390, 4), np.nan)
    if peers.roll_window(np.array([date]))[0]:
        return marks, "quarterly_exclusion"
    if directory is None:
        return marks, "disabled"
    path = Path(directory) / (datetime.strptime(str(date), "%Y%m%d").date().isoformat() + ".npy")
    if not path.is_file():
        return marks, "missing_file"
    rows = np.load(path, allow_pickle=False)
    if rows.ndim != 2 or rows.shape[1] != 5:
        raise ValueError("Expected five dated peer snapshot columns")
    # Calibration at 16:00 may include the final mark. Decisions have an extra minute lag.
    cutoff = peers.OPEN + 60 * (t + int(closing)) - 1
    rows = rows[rows[:, 0] <= cutoff]
    if not len(rows):
        return marks, "no_elapsed_marks"
    marks[0] = peers.minute_marks(rows)[0]
    valid = np.isfinite(marks[0, :, :3])
    usable = valid[:, 0] & valid[:, 1:].any(axis=1)
    fresh = usable.any() if closing else usable[t - 1]
    return marks, "observed" if fresh else "no_fresh_marks"


def _panel(data, cboe, t):
    features, _ = context.build(data, Path(cboe))
    zones = structure.build(
        data["dates"], data["bars"], data["valid"], levels={k: data[k] for k in structure.LEVELS}
    )
    times = learning.TIMES[learning.TIMES <= t]
    p = learning.make_panel(data, zones, features, times=times, labels=False)
    # Warmup prices inform seasonality only. No historical day gets a new forecast.
    one = replace(
        p,
        dates=p.dates[-1:],
        valid=p.valid[-1:],
        risk=p.risk[-1:],
        spot=p.spot[-1:],
        features={k: v[-1:] for k, v in p.features.items()},
    )
    return one


def _signals(data, p, raw, q):
    """Use the same confirmation and failed-auction code as the funded study."""
    t = int(p.times[-1])
    vote, allowed, cost = confirmation.signals(p, q, "repeat")
    orders, controls = confirmation.plan(p, q, "repeat", "reverse")
    obs = auction.record(data, p)
    failures = combined.failure_orders(p, obs, RESEARCH)
    both = combined.union(p, orders, controls, failures, avoid_opposite=True)
    current = both.loc[both.t == t]
    failure = failures.loc[failures.t == t]
    side = int(vote[0, -1])
    eligible = bool(allowed[0, -1]) and t <= 359
    hurdle = float(cost[0, -1])
    auction_hurdle = float(expected_cost(p.spot, p.risk, config=RESEARCH)[0, -1])
    if t > 359:
        reason = "entry_window_closed"
    elif not np.isfinite(hurdle):
        reason = "unfundable_reference"
    elif not side:
        reason = "below_cost"
    elif not eligible:
        reason = "awaiting_confirmation"
    else:
        reason = "confirmed"
    return dict(
        ready=True,
        reason=reason,
        spot=float(p.spot[0, -1]),
        risk_per_share=float(p.risk[0, -1]),
        raw_long=float(raw[0, -1, 0]),
        raw_short=float(raw[0, -1, 1]),
        peer_adjustment_long=float(q[0, -1, 0] - raw[0, -1, 0]),
        adjusted_long=float(q[0, -1, 0]),
        adjusted_short=float(q[0, -1, 1]),
        reference_cost=hurdle if np.isfinite(hurdle) else None,
        auction_cost=auction_hurdle if np.isfinite(auction_hurdle) else None,
        vote=side,
        previous_5=int(confirmation.lag(vote)[0, -1]),
        previous_10=int(confirmation.lag(vote, 2)[0, -1]),
        primary=side if eligible else 0,
        exit_long=bool(controls["exit_long"][0, t]),
        exit_short=bool(controls["exit_short"][0, t]),
        auction_failure=float(obs["failed"][0, -1]),
        auction_veto=bool(not failure.empty and int(failure.side.iloc[0]) == -side),
        combined=0 if current.empty else int(current.side.iloc[0]),
        combined_source=None if current.empty else str(current.kind.iloc[0]),
    )


def replay(*, source, date, as_of, annual, peer_state, cboe, snapshots=None, save_next=None):
    """Evaluate an Eastern minute end or advance an explicitly completed session.

    The caller attests that all observations through as_of have settled. A state
    update requires 16:00 and a new output path. An intraday replay has no labels.
    """
    t = _minute(as_of)
    closing = save_next is not None
    if closing and t != 389:
        raise ValueError("Peer state may advance only at 16:00 on a settled full session")
    reference = Config()
    report = dict(
        mode="offline_signal",
        date=int(date),
        as_of=as_of,
        zone="America/New_York",
        t=t,
        ready=False,
        primary=0,
        combined=0,
        fees=dict(
            currency="USD",
            schedule=reference.fee,
            starting_cash=reference.cash,
            model_position_risk=reference.position_risk,
            auction_position_risk=RESEARCH.position_risk,
            adverse_per_share_per_fill=reference.slip,
        ),
    )
    prior = peers.load_state(peer_state)
    with np.load(source, allow_pickle=False) as src:
        data = _prefix(src, date, t, prior)
    if data is None:
        if closing:
            raise ValueError("Cannot advance peer state across a gap in the supplied day")
        return report | dict(reason="missing_bar")
    if t not in learning.TIMES and not closing:
        return report | dict(reason="off_grid")
    year = str(date // 10000)
    models = learning.load_models(annual)
    if year not in models or models[year].get("variant") != "integrated":
        raise ValueError("Need the matching integrated annual forecast vintage")
    if models[year]["training_last"] // 10_000 != int(year) - 1:
        raise ValueError("Annual training history ends before the preceding year")
    p = _panel(data, cboe, t)
    if not p.valid.all():
        if closing:
            raise ValueError("Insufficient historical coverage to advance peer state")
        return report | dict(reason="insufficient_history")
    day = {k: v[-1:] for k, v in data.items()}
    raw = learning.predict(p, {year: models[year]}).raw[:, :, 2]
    if not np.isfinite(raw).all():
        raise ValueError("Invalid forecast")
    marks, status = _marks(snapshots, date, t, closing)
    report.update(
        peer_status=status,
        peer_state_through=int(prior["last"]),
        annual_training_through=int(models[year]["training_last"]),
    )
    next_state = {} if closing else None
    if closing:
        p.y = learning.make_labels(day, p)
    q, _ = peers.score(
        p, raw, marks, prior=prior, mask_roll=True, learn=closing, snapshot=next_state
    )
    if not np.isfinite(q).all():
        raise ValueError("Invalid adjusted forecast")
    if closing:
        # Refuse replacement of any existing artifact, including the source state.
        payload = json.dumps(next_state, sort_keys=True, allow_nan=False, separators=(",", ":"))
        with Path(save_next).open("x", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        return report | dict(mode="offline_close", reason="state_saved", state_through=int(date))
    return report | _signals(day, p, raw, q)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tape", dest="source", type=Path, required=True)
    parser.add_argument("--date", required=True, type=int, help="YYYYMMDD, full XNYS session")
    parser.add_argument("--as-of", required=True, help="settled minute END, HH:MM Eastern")
    parser.add_argument("--annual", required=True, type=Path)
    parser.add_argument("--peer-state", required=True, type=Path)
    parser.add_argument("--cboe", required=True, type=Path)
    parser.add_argument("--snapshots", type=Path, help="directory of YYYY-MM-DD.npy files")
    parser.add_argument("--save-next", type=Path, help="new 16:00 state file, no signal")
    args = parser.parse_args()
    try:
        print(json.dumps(replay(**vars(args)), indent=2, sort_keys=True, allow_nan=False))
    except (ValueError, KeyError, OSError, IndexError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
