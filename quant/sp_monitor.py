"""Watch a local SPY minute CSV. Simulation only. This program cannot place orders."""

import argparse
import json
import stat
import sys
import time
from datetime import datetime, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc

from .sp_setup import NY, O, attempts, clock, context, decisions, read_bars
from .sp_study import SIZE, execute, money, stale_wick

ET = ZoneInfo(NY)
MINUTE = timedelta(minutes=1)
GRACE = timedelta(seconds=30)  # quant.spy_ibkr accepts completed bars up to 30 seconds late.


def _now():
    return datetime.now(ET)


@lru_cache(maxsize=8)
def _hours(day):
    cal = xc.get_calendar("XNYS", start="2008-01-01", end=max(day, "2027-12-31"))
    if day not in cal.schedule.index:
        return None
    row = cal.schedule.loc[day]
    return row.open.tz_convert(NY).to_pydatetime(), row.close.tz_convert(NY).to_pydatetime()


def _stage(day, bars, event, entry, exit_at, prior_bad):
    # Only the open of an already *completed* minute can be read from this CSV.
    trade = dict(
        side="long" if event.side == 1 else "short",
        signal_known=clock(event.retest + 1),
        entry_time=clock(entry),
        exit_time=clock(exit_at),
        status="pending",
    )
    if entry < len(bars):
        trade.update(status="holding", entry_open=float(bars[entry, O]))
    if exit_at < len(bars):
        fills = execute(day, bars, event, entry, exit_at, prior_bad)
        trade.update(status="closed", exit_open=float(bars[exit_at, O]))
        for key in ("entry", "exit", "gross", "fees", "impact", "net", "mae", "wick_warning"):
            trade[key] = fills[key]
    return trade


def _session(raw, last):
    """Replay only the most recent day, with exactly the study's history and fills."""
    day = last.date().isoformat()
    hours = _hours(day)
    if not hours or not hours[0] <= last < hours[1]:
        raise ValueError("Last timestamp is outside the scheduled XNYS core session.")
    short = hours[1] - hours[0] != 390 * MINUTE
    # The shared reader needs at least one scheduled full session, even if the
    # input consists solely of a shortened day. No later session enters history.
    end = (last.date() + timedelta(days=7)).isoformat() if short else day
    sessions, _ = read_bars(BytesIO(raw), start=day, end=end, live=True)
    result = dict(date=day, setups=[], trades=[], realized_net_usd=0.0)
    if short:
        return result | dict(status="short_session_excluded")
    bars = sessions[day]
    history = [values for d, values in sessions.items() if d < day][-20:]
    ctx = context(history)
    result.update(
        complete_prior_sessions=sum(len(prev) == 390 for prev in history),
        contiguous_minutes=len(bars),
        status="ready" if ctx else "insufficient_history",
    )
    if len(bars) < (last - hours[0]) // MINUTE + 1:
        result.update(status="gap", missing_start=clock(len(bars)))
    if ctx is None:
        return result

    events = attempts(bars, ctx, "prior")
    selected = list(decisions(events))
    for side, level in ((1, ctx.low), (-1, ctx.high)):
        e = next((ev for ev in events if ev.side == side), None)
        setup = dict(
            side="long" if side == 1 else "short",
            level=level,
            state="untouched" if len(bars) < 376 else "window_closed",
        )
        if e:
            setup.update(
                state=e.state,
                sweep=clock(e.sweep),
                extreme=e.extreme,
                trigger=e.trigger,
                reclaimed=e.reclaim,
                selected=any(ev is e for ev, _, _ in selected),
            )
            if e.push is not None:
                setup.update(push=clock(e.push), volume_rank=e.rank, high_volume=e.high_volume)
                if not e.high_volume:
                    setup["state"] = "weak_volume"
            if e.retest is not None:
                setup["retest"] = clock(e.retest)
        result["setups"].append(setup)
    prior_bad = stale_wick(history[-1])
    result["trades"] = [_stage(day, bars, *decision, prior_bad) for decision in selected]
    closed = [t for t in result["trades"] if t["status"] == "closed"]
    result["realized_net_usd"] = money(sum(t["net"] for t in closed))
    return result


class Recording:
    """Read an immutable snapshot of complete lines on change, never a live partial row."""

    def __init__(self, path):
        self.path = path
        self.token = None
        self.raw = b""
        self.last = None
        self.partial = False
        self.session = None

    def refresh(self, now, follow):
        meta = self.path.stat()
        if not stat.S_ISREG(meta.st_mode):
            raise ValueError("Expected a regular CSV file.")
        token = (meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns)
        if self.token == token:
            return False
        if self.token and (self.token[:2] != token[:2] or self.token[2] > token[2]):
            raise ValueError("Recording was replaced or truncated.")
        raw = self.path.read_bytes()
        if not raw.startswith(self.raw):
            raise ValueError("Previously observed CSV rows changed.")
        self.partial = follow and bool(raw) and not raw.endswith(b"\n")
        if self.partial:
            raw = raw[: raw.rfind(b"\n") + 1]
        if raw.rstrip().count(b"\n") == 0:
            if not follow:
                raise ValueError("Expected a header and at least one completed SPY bar.")
        elif raw != self.raw:
            stamp = raw.rstrip().rsplit(b"\n", 1)[1].split(b",", 1)[0].decode("ascii")
            last = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
            if last + MINUTE > now:
                raise ValueError("CSV includes an unfinished or future minute.")
            self.session = _session(raw, last)
            self.last = last
        self.raw, self.token = raw, token
        return True

    def snapshot(self, now, follow=False):
        hours = _hours(now.date().isoformat())
        active = bool(hours and hours[0] <= now < hours[1])
        last_end = self.last + MINUTE if self.last else None
        age = int((now - last_end).total_seconds()) if last_end else None
        if age is not None and age < 0:
            raise ValueError("Local clock moved behind the recording.")
        # Allow the final bar to be published after the closing bell.
        settling = bool(hours and hours[1] <= now <= hours[1] + GRACE and last_end != hours[1])
        freshness = "closed"
        if active or settling:
            through = max(hours[0], last_end or hours[0])
            freshness = "fresh" if through > hours[0] else "waiting"
            if now > through + MINUTE + GRACE:
                freshness = "stale"
        elif hours and now > hours[1] and (not last_end or last_end < hours[1]):
            freshness = "missing_close"
        if self.session and self.session["status"] == "gap":
            freshness = "gap"
        return dict(
            instrument="SPY",
            mode="simulation_only",
            orders_enabled=False,
            shares=SIZE,
            as_of_et=now.isoformat(timespec="seconds"),
            monitor=("following" if active or settling else "closed") if follow else "snapshot",
            market="open" if active else "closed",
            scheduled_close_et=hours[1].strftime("%H:%M") if hours else None,
            input=dict(
                freshness=freshness,
                last_start_et=self.last.isoformat() if self.last else None,
                seconds_since_bar_end=age,
                partial_line_ignored=self.partial,
            ),
            session=self.session,
        )


def _publish(out, snapshot):
    text = json.dumps(snapshot, indent=2, allow_nan=False) + "\n"
    temp = out / ".snapshot.tmp"
    temp.write_text(text, encoding="utf-8")
    temp.replace(out / "snapshot.json")
    print(text, end="", flush=True)


def run(path, out, follow=False):
    out.mkdir(parents=True, exist_ok=False)
    recording = Recording(path)
    snapshot = None
    try:
        while True:
            now = _now()
            changed = recording.refresh(now, follow)
            updated = recording.snapshot(now, follow)
            if follow and (out / "STOP").exists():
                updated["monitor"] = "stopped"
            if (
                changed
                or snapshot is None
                or updated["monitor"] != "following"
                or updated["input"]["freshness"] != snapshot["input"]["freshness"]
                or updated["market"] != snapshot["market"]
            ):
                _publish(out, updated)
            snapshot = updated
            if snapshot["monitor"] != "following":
                return
            time.sleep(1)
    except KeyboardInterrupt:
        _publish(out, recording.snapshot(_now()) | {"monitor": "stopped"})
    except (OSError, ValueError) as exc:
        _publish(out, dict(monitor="error", orders_enabled=False, error=str(exc)))
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new directory for snapshot.json")
    parser.add_argument("--follow", action="store_true", help="watch until close or output/STOP")
    args = parser.parse_args(argv)
    try:
        run(args.csv, args.out, args.follow)
    except (OSError, ValueError) as exc:
        print(f"SPY monitor stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
