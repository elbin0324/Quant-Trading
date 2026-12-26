"""Verify the overnight volume trigger, the price comparator and their timed portfolios."""

from math import isqrt

from .m25_funding import _audit, _require, _whole


def _decisions(events, scores):
    """Check both long-only selectors before allowing either to request capital."""
    _require(not events.date.duplicated().any(), "duplicate overnight decision")
    joined = events.merge(scores, on=["date", "s"], validate="one_to_one")
    _require(len(joined) == len(scores) == len(events), "missing overnight decision")
    for row in joined.itertuples(index=False):
        _require(
            row.prev_date < row.date
            and 76494 <= _whole(row.open_s) <= 76500
            and 80094 <= _whole(row.prev_s) < 80100
            and 27000 <= _whole(row.s) <= 27009,
            "previous hour or overnight clock",
        )
        volume, buy, sell, delta = map(
            _whole, (row.nq_volume, row.nq_buy, row.nq_sell, row.nq_delta)
        )
        _require(
            row.nq_minutes == 60
            and row.nq_estimated == 0
            and min(buy, sell) >= 0
            and 60 <= buy + sell <= volume
            and buy - sell == delta,
            "incomplete, estimated or inconsistent NQ volume",
        )
        close, mark = _whole(row.nq_close), _whole(row.nq_mark)
        _require(
            min(close, mark) > 0 and 1000 * abs(close - mark) < 3 * mark,
            "prior NQ closes disagree",
        )
        first, last = _whole(row.open_mark), _whole(row.prev_mark)
        _require(
            min(first, last, _whole(row.mark)) > 0
            and row.full_side == row.d == int(delta < 0)
            and row.base_side == row.open_side == int(last < first),
            "overnight signal disagrees with classified flow or price change",
        )
        grid = []
        for i in range(18):
            at = _whole(getattr(row, f"grid_s_{i:02d}"))
            _require(0 <= 21600 + 300 * i - at <= 9, "future or stale overnight grid")
            grid.append(_whole(getattr(row, f"grid_tick_{i:02d}")))
        # (1.5 squared) x (120/85) = 54/17. Round outward exactly in integer ticks.
        total = sum((x - y) ** 2 for x, y in zip(grid[1:], grid[:-1], strict=True))
        r = max(12, 1 + isqrt((54 * total - 1) // 17) if total else 0)
        _require(min(grid) > 0 and total == row.sum_sq and row.r == r, "overnight reserve")


def check(events, paths, scores, ledger, daily, accounts, *, long=False):
    """Use the original overnight signals, even for the unconditional long benchmark."""
    _decisions(events, scores)
    return _audit(events, paths, scores, ledger, daily, accounts, long=long, horizon=7200)
