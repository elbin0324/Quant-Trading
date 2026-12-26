"""Re-fund the same observed instructions at each month start over twelve calendar months."""

from dataclasses import dataclass
from statistics import median

import numpy as np

from .m12_execution import _tape
from .m21_account import COST, DAY, FLOOR, START, TICK, _Book, _mark, _row_index

_DATES = [f"{year}-{month:02d}" for year in range(2021, 2027) for month in range(1, 13)]
_STARTS = _DATES[:61]


@dataclass
class _Year:
    cash: int = START
    high: int = START
    dd: int = 0
    n: int = 0
    contracts: int = 0
    gross: int = 0
    floor_blocks: int = 0
    available: bool = True

    def add(self, day):
        if day is None:
            self.available = False
            return
        row, peak, thresholds = day
        self.floor_blocks += sum(self.cash < needed for needed in thresholds)
        self.dd = max(
            self.dd,
            self.high - self.cash + row["peak_deficit_cents"],
            row["marked_drawdown_cents"],
        )
        self.high = max(self.high, self.cash + peak)
        self.n += row["n"]
        self.contracts += row["contracts"]
        self.cash += row["net_cents"]
        self.gross += row["gross_cents"]

    def record(self, i, dates):
        fields = dict(
            n=self.n,
            contracts=self.contracts,
            gross_cents=self.gross,
            net_cents=self.cash - START,
            marked_drawdown_cents=self.dd,
            floor_blocks=self.floor_blocks,
        )
        return dict(
            start=_STARTS[i],
            end=dates[-1],
            days=len(dates),
            partial=i == 60,
            available=self.available,
            **(fields if self.available else dict.fromkeys(fields)),
        )


def _session(name, z, balance, day, offers, paths, t, p):
    """Reproduce one date with a flat starting position and the supplied capital."""
    book = _Book(name, z, True, balance=balance, marked_peak=balance, settled_peak=balance)
    book.session(day, offers, paths, t, p)
    if book.locked:
        return None
    # A denial can involve both limits. Preserve the floor's priority in the
    # reported reason even when a larger account also denied the same order.
    thresholds = []
    pnl = 0
    for r in book.records:
        if r["status"] == "sent":
            pnl += r["net_cents"]
        elif r["status"] in ("floor", "loss_budget"):
            thresholds.append(FLOOR + TICK * r["r"] + COST[z] - pnl)
    return book.daily[0], book.marked_peak - balance, thresholds


def _summary(rows):
    regular = [r for r in rows if not r["partial"]]
    net = [r["net_cents"] for r in regular if r["available"]]
    dd = [r["marked_drawdown_cents"] for r in regular if r["available"]]
    whole = len(net) == len(regular)
    return dict(
        complete=len(regular),
        available=len(net),
        positive=sum(v > 0 for v in net) if whole else None,
        median_net_cents=median(net) if whole else None,
        min_net_cents=min(net) if whole else None,
        max_net_cents=max(net) if whole else None,
        median_marked_drawdown_cents=median(dd) if whole else None,
        max_marked_drawdown_cents=max(dd) if whole else None,
        with_floor_blocks=sum(r["floor_blocks"] > 0 for r in regular) if whole else None,
    )


def windows(days, events, paths, scores, loader, primary):
    """Each start receives USD 30,000 once and inherits only the frozen decisions.

    The last start ends in a partial December 2026. Keep it visible and out of
    the summary. Each policy and delay independently replays all funded entries.
    """
    days = list(days)
    if primary not in ("full_dynamic", "full_static"):
        raise ValueError("Expected the one-contract dynamic or timed rule")
    if sorted({d[:7] for d in days}) != _DATES:
        raise ValueError("Supply every evaluation month of 2021 through 2026")
    flags = ["n_long_trail", "n_short_trail", "z_long_trail", "z_short_trail"]
    if not scores[flags].eq(1).all().all():
        raise ValueError("Expected already priced deterministic exit alternatives")
    family = "full_fixed" if primary == "full_static" else "full_runner"
    names = [primary, family + "120", family + "240", "full_split240"]
    groups, alternatives = _row_index(events, paths, scores, days)
    years = {(k, z): [_Year() for _ in _STARTS] for k in names for z in COST}
    calendar = [[] for _ in _STARTS]
    months = {m: i for i, m in enumerate(_DATES)}
    for day in days:
        j = months[day[:7]]
        active = range(max(0, j - 11), min(j, 60) + 1)
        for i in active:
            calendar[i].append(day)
        offers = [e for e in groups[day] if e.full_side]
        if not offers:
            continue
        t, points = _tape(np.asarray(loader(day)))
        p = (points * 4).astype(np.int64)
        for e in offers:
            _mark(t, p, e.s, e.mark)
        for (name, z), group in years.items():
            cache = {}
            for i in active:
                state = group[i]
                if not state.available:
                    continue
                # Both the day allowance and the floor headroom move one-for-one
                # with realized P&L. Above $20,300 the day allowance always binds
                # at least as tightly. Below that level replay this exact balance.
                balance = START if state.cash >= FLOOR + DAY else state.cash
                if balance not in cache:
                    cache[balance] = _session(name, z, balance, day, offers, alternatives, t, p)
                state.add(cache[balance])
    policies = {name: {} for name in names}
    for (name, z), group in years.items():
        rows = [state.record(i, calendar[i]) for i, state in enumerate(group)]
        policies[name][str(z)] = dict(summary=_summary(rows), windows=rows)
    return dict(starts=_STARTS.copy(), policies=policies)
