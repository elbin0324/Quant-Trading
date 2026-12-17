"""Diagnostic market entry after a pullback and reclaim. See docs/m2-pullback.md."""

from bisect import bisect_left
from datetime import date
from math import ceil
from pathlib import Path

from .m2_eval import advice
from .m2_price import TICK
from .m2_sim import MAX_GAP, USD, Limits, jump, path, read, segment

DELAY = 6
WINDOW = 120
RESERVE = DELAY + WINDOW + DELAY + MAX_GAP + 20
KEYS = ("date", "s", "mark", "kind", "source", "level", "stop", "target", "horizon", "side", "risk")


def _cancel(s):
    return dict(reason="cancel", exit_s=s, gross=0.0, cost=0.0, net=0.0)


def _attempt(trade, times, prices, i):
    side = trade["side"]
    distance = TICK * ceil(0.25 * trade["risk"] / USD / TICK)
    trigger = trade["mark"] - side * distance
    active = trade["s"] + DELAY
    deadline = active + WINDOW
    tested = False
    last_s, last = times[i], prices[i]
    for j in range(i + 1, len(times)):
        s, p = times[j], prices[j]
        if s > deadline or s - last_s > MAX_GAP:
            return _cancel(min(deadline, last_s + MAX_GAP + 1))
        if jump(p, last) or side * (p - trade["stop"]) <= 0:
            return _cancel(s)
        if s >= active:
            move = side * (p - last)
            displacement = side * (p - trigger)
            if move < 0 and displacement <= 0:
                tested = True
            elif tested and move > 0 and displacement >= TICK:
                # From here the market request is committed. Do not inspect
                # the later entry before deciding whether to include it.
                order = dict(trade, s=s, mark=p)
                return path(order, times, prices, j, DELAY)
        last_s, last = s, p
    return _cancel(min(deadline, last_s + MAX_GAP + 1))


def simulate(rows, folder: Path) -> list[dict]:
    """Replay the already-ranked choice. Keep the original forecast and signal time."""
    ledger = []
    previous = None
    for row in rows:
        key = day, s = row["date"], row["s"]
        if previous and key <= previous:
            raise ValueError("Candidates must be strictly chronological")
        if previous is None or day != previous[0]:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError("Expected ISO trade date")
            limits = Limits()
            times = None
        previous = key
        if not limits.allows(s) or segment(s) - s < RESERVE:
            continue
        enter, net, rank = advice(row, "two", rank_only=True)
        if not enter:
            continue
        fade = row["scores"]["two"]["fade"]
        action = row["fade" if fade else "follow"]
        # Explicitly ignore the attached exit, entry and delayed outcomes.
        trade = {k: action[k] for k in KEYS}
        if (
            (trade["date"], trade["s"]) != key
            or trade["mark"] != row["mark"]
            or trade["target"] is not None
            or trade["side"] not in (-1, 1)
            or not 0 < trade["risk"] <= 60
            or trade["risk"] != USD * trade["side"] * (trade["mark"] - trade["stop"])
        ):
            raise ValueError("Invalid paired decision")
        if times is None:
            tape = read(Path(folder) / (day + ".npy"))
            times = tape[:, 0].astype(int).tolist()
            prices = tape[:, 1].tolist()
        i = bisect_left(times, s)
        if i == len(times) or times[i] != s or prices[i] != trade["mark"]:
            raise ValueError(f"Signal does not match the ES tape for {day}")
        trade.update(_attempt(trade, times, prices, i))
        trade.update(expected=net, rank=rank, fade=fade)
        limits.record(trade)
        ledger.append(trade)
    return ledger
