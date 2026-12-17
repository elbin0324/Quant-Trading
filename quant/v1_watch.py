"""Replay the last session of a local SPY recording with a frozen Model 1 fit."""

import argparse
import gzip
import json
import sys
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import numpy as np
import pandas as pd

from . import v1_eval, v1_fit, v1_panel
from .output import dump, save
from .sp_chains import HEADER
from .sp_gamma import Surface
from .sp_setup import NY, C, clock, read_bars
from .sp_study import SIZE
from .v1_exits import mark_exits

ET = ZoneInfo(NY)
MINUTE = timedelta(minutes=1)


def _recording(path, now):
    # Hold one immutable copy even if another process is appending to the recorder.
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    stamps = pd.read_csv(BytesIO(raw), usecols=["timestamp"], dtype=str).timestamp
    if stamps.empty or not stamps.str.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:00", na=False).all():
        raise ValueError("Expected whole minute starts in New York time")
    starts = pd.DatetimeIndex(pd.to_datetime(stamps, format="%Y-%m-%d %H:%M:%S")).tz_localize(NY)
    if not starts.is_monotonic_increasing or starts.has_duplicates:
        raise ValueError("Expected increasing timestamps without duplicates")
    end = starts[-1].to_pydatetime() + MINUTE
    if end > now:
        raise ValueError("Recording includes an unfinished or future minute")
    day = end.date().isoformat()
    cal = xc.get_calendar("XNYS", start="2008-01-01", end=max(day, "2027-12-31"))
    if not starts.isin(cal.sessions_minutes(starts[0].date(), day).tz_convert(NY)).all():
        raise ValueError("Expected scheduled XNYS regular hours")
    hours = cal.schedule.loc[day]
    short = hours.close - hours.open != 390 * MINUTE
    # The shared reader selects only full dates and requires at least one on its calendar.
    until = (end.date() + timedelta(days=7)).isoformat() if short else day
    days, _ = read_bars(BytesIO(raw), end=until, live=True)
    return day, end, days, short


def _history(days, day):
    history = []
    gap = 0
    for d, tape in days.items():
        if d >= day:
            break
        if len(tape) == 390:
            history = (history + [tape])[-20:]
            gap = 0
        else:
            gap += 1
            if gap > 5:
                history.clear()
    return history


def _surface(days, chains):
    if chains is None:
        return None, "no_archive"
    first = pd.read_csv(chains, nrows=1)
    if first.empty or list(first) != HEADER.decode("ascii").strip().split(","):
        raise ValueError("Expected a historical SPY daily chain archive")
    dates = list(days)[-3:]
    previous = days[dates[-2]]
    if len(previous) != 390:
        return None, "missing_previous_close"
    _, _, (day, recent, older) = v1_panel.lagged(dates, [chains])
    if recent is None or older is None:
        return None, "missing_prior_books"
    surface = Surface.prepare(day, previous[-1, C], recent, older)
    return surface, "integrated" if surface else "insufficient_book_coverage"


def _panel(day, bars, history, t, surface, schema):
    chart, gamma, info, risk = v1_panel.design(day, bars, history, t, surface)

    def matrix(group, names):
        if not group:
            return np.full((len(t), len(names)), np.nan)
        if list(group) != names:
            raise ValueError("Feature schema differs from the fitted model")
        return np.column_stack(list(group.values()))

    stop, target = v1_panel.widths(risk)
    marks = [
        mark_exits(bars, t[:, None], v1_panel.SIDES, stop, target, v1_panel.HORIZON, delay=i)
        for i in (1, 2)
    ]
    return v1_panel.Panel(
        np.full(len(t), day),
        t,
        bars[t - 1, C],
        risk,
        matrix(chart, schema[0]),
        matrix(gamma, schema[1]),
        matrix(info, schema[2]),
        *marks,
        schema,
        {day: {"minutes": len(bars), "decisions": len(t)}},
    )


def _unresolved(row, marks):
    pending = row["missing"] == "entry"
    result = row | dict(
        status="pending" if pending else "open",
        scheduled_entry=clock(row["entry_at"]),
        time_limit=clock(row["entry_at"] + row["horizon"]),
    )
    if not pending:
        opening = float(marks.entry_px[row["signal_row"], row["action"]])
        result["entry_open"] = opening
        for name, sign in (("stop", -1), ("target", 1)):
            cents = row[name + "_cents"]
            result[name] = round(opening + sign * row["side"] * cents / 100, 6) if cents else None
    return result


def _reason(t, edge, trades, net):
    """Explain simulate's actual decision, ignoring exits at or after that boundary."""
    last = trades[-1] if trades else None
    if last and last["minute"] == t:
        return "selected"
    if edge < 1.0:
        return "below_net_hurdle"
    if last and ("exit_at" not in last or last["exit_at"] >= t):
        return "prior_attempt_active"
    if len(trades) >= 8:
        return "attempt_limit"
    if net <= -150:
        return "daily_loss_limit"
    if last and t < last["exit_at"] + 2:
        return "cooldown"
    raise RuntimeError("Latest decision disagrees with simulation")


def _latest(panel, gross, net, trades, realized):
    i = len(panel.t) - 1
    t = int(panel.t[i])
    k = int(net[i].argmax())
    reason = _reason(t, net[i, k], trades, realized)
    forecasts = []
    for j, value in enumerate(net[i]):
        ticket = v1_eval.ticket(panel, i, j, value)
        # Do not expose alternative outcomes as information available at decision time.
        forecasts.append(
            dict(
                action=j,
                policy=ticket["policy"],
                side=ticket["side"],
                horizon=ticket["horizon"],
                stop_cents=ticket["stop_cents"],
                target_cents=ticket["target_cents"],
                gross_r=float(gross[i, j]),
                expected_net_usd=float(value),
            )
        )
    return dict(
        time=clock(t),
        spot=float(panel.spot[i]),
        risk_per_share=float(panel.risk[i]),
        best_action=k,
        taken=reason == "selected",
        reason=reason,
        forecasts=forecasts,
    )


def replay(path: Path, model: Path, chains: Path | None = None, *, now=None):
    """Score the supplied recording through its last closed minute, without fitting."""
    day, end, days, short = _recording(path, now or datetime.now(ET))
    with gzip.open(model, "rt", encoding="utf-8") as stream:
        fit = json.load(stream)
    if (
        fit["version"] != v1_fit.VERSION
        or fit["year"] != end.year
        or end.year < 2020
        or date.fromisoformat(fit["asof"]).year >= end.year
    ):
        raise ValueError("Expected a matching annual Model 1 fit trained through an earlier year")
    history = _history(days, day)
    result = dict(
        mode="offline_simulation",
        orders_enabled=False,
        instrument="SPY",
        shares=SIZE,
        date=day,
        recording_end_et=end.isoformat(),
        model_year=fit["year"],
        trained_through=fit["asof"],
        complete_prior_sessions=len(history),
        decisions=0,
        latest=None,
        realized_net_usd=0.0,
        trades=[],
    )
    if short:
        return result | dict(status="short_session_excluded")
    bars = days[day]
    prefix_end = end.replace(hour=9, minute=30) + len(bars) * MINUTE
    gap = prefix_end != end
    result.update(as_of_et=prefix_end.isoformat(), contiguous_minutes=len(bars))
    if gap:
        result["missing_start"] = clock(len(bars))
    if len(history) < 20:
        return result | dict(status="insufficient_history")
    t = v1_panel.GRID[v1_panel.GRID <= len(bars)]
    if not len(t):
        return result | dict(status="gap" if gap else "before_first_clock")
    surface, context = _surface(days, chains)
    panel = _panel(day, bars, history, t, surface, fit["schema"])
    gross = v1_fit.score(fit, panel.chart, panel.gamma)[3]
    if gross.shape != (len(t), 6) or not np.isfinite(gross).all():
        raise ValueError("Invalid model forecasts")
    net = v1_eval.expected(panel, gross)
    daily, closed, missing, opportunities = v1_eval.simulate(panel, net)
    trades = [r | dict(status="closed") for r in closed]
    trades.extend(_unresolved(r, panel.marks) for r in missing)
    return result | dict(
        status="gap" if gap else "replayed",
        options_context=context,
        chain_asof=surface.asof if surface else None,
        decisions=len(t),
        above_hurdle=opportunities,
        realized_net_usd=daily[day],
        trades=trades,
        latest=_latest(panel, gross, net, trades, daily[day]),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="recorded SPY minute bars in New York time")
    parser.add_argument("--model", type=Path, required=True, help="annual fitted JSON.gz")
    parser.add_argument("--chains", type=Path, help="historical SPY daily chain archive")
    parser.add_argument("--out", type=Path, required=True, help="new directory for summary.json")
    args = parser.parse_args(argv)
    try:
        text = dump(replay(args.csv, args.model, args.chains))
        args.out.mkdir(parents=True, exist_ok=False)
        save(args.out / "summary.json", text)
    except (OSError, EOFError, KeyError, IndexError, TypeError, ValueError) as exc:
        print(f"SPY replay stopped. {exc}", file=sys.stderr)
        return 1
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
