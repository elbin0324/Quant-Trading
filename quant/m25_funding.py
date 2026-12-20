"""Audit closing signals, timed settlements and changes in capital at risk."""

from collections import Counter, defaultdict
from math import isqrt

import pandas as pd

from .m21_reconcile import verify
from .m21_risk import risk

_FEES = {6: 372, 12: 622}
_INITIAL = 3000000


def _require(ok, reason):
    if not ok:
        raise ValueError("Timed funding: " + reason)


def _whole(x):
    _require(pd.notna(x) and int(x) == x, "missing or fractional tick, cent or clock")
    return int(x)


def _directions(events, scores):
    """Independent reconstruction of signs and reserve from the published grid."""
    _require(not events.date.duplicated().any(), "more than one closing decision per date")
    joined = events.merge(scores, on=["date", "s"], validate="one_to_one")
    _require(len(joined) == len(scores) == len(events), "missing closing decision")
    for row in joined.itertuples(index=False):
        _require(
            77380 <= _whole(row.s) <= 77389
            and row.prev_date < row.date
            and 79194 <= _whole(row.prev_s) < 79200,
            "closing clocks",
        )
        prices = []
        for i in range(72):
            at = _whole(getattr(row, f"grid_s_{i:02d}"))
            _require(0 <= 55800 + 300 * i - at <= 9, "future or stale grid price")
            prices.append(_whole(getattr(row, f"grid_tick_{i:02d}")))
        _require(
            row.open_s == row.grid_s_00 and row.open_mark == prices[0] and min(prices) > 0,
            "opening price",
        )
        # R squared before rounding is 27/142 times the 71 squared tick moves.
        # Check both sides of the rounding threshold with integer arithmetic.
        squared = 27 * sum((x - y) ** 2 for x, y in zip(prices[1:], prices[:-1], strict=True))
        width = max(12, 1 + isqrt((squared - 1) // 142) if squared else 0)
        mark, prev = _whole(row.mark), _whole(row.prev_mark)
        _require(row.r == width and min(mark, prev) > 0, "invalid price or reserve")
        _require(
            row.d == row.full_side == (mark > prev) - (mark < prev)
            and row.open_side == row.base_side == (mark > prices[0]) - (mark < prices[0]),
            "side or abstention disagrees with price",
        )


def _timed(events, paths, horizon):
    """Include both directions, unchosen trades and proposals too large for a single MES."""
    risks = {(e.date, e.s): int(e.r) for e in events.itertuples(index=False)}
    result = {}
    for p in paths.itertuples(index=False):
        key = p.date, p.s, p.side, p.delay
        _require(
            (p.date, p.s) in risks and p.side in (-1, 1) and p.delay in _FEES and key not in result,
            "missing or duplicate potential order",
        )
        result[key] = p
        why = p.static_reason
        _require(
            why in ("time", "stop", "gap", "unresolved")
            and p.static_floor == -risks[p.date, p.s]
            and bool(p.static_gap) == (why in ("gap", "unresolved")),
            "expected initial stop and uncapped timed exit",
        )
        if why == "unresolved":
            _require(
                all(
                    pd.isna(v)
                    for v in (p.static_exit_s, p.static_exit, p.static_gross, p.static_net)
                ),
                "unresolved order assigned a value",
            )
            continue
        _require(
            p.s + p.delay <= _whole(p.entry_s) <= _whole(p.static_exit_s)
            and _whole(p.static_due_s) <= p.static_exit_s,
            "premature settlement",
        )
        gross = 125 * p.side * (_whole(p.static_exit) - _whole(p.entry))
        _require(p.static_gross == gross and p.static_net == gross - _FEES[p.delay], "unit cash")
        if why in ("stop", "time"):
            deadline = int(p.s) + horizon
            if pd.notna(p.static_trigger_s):
                at = _whole(p.static_trigger_s)
                _require(p.entry_s < at < deadline, "trigger outside exposure")
                deadline = min(deadline, at + p.delay)
            _require(
                not p.entry_gap
                and deadline == p.static_due_s
                and (why == "time") == (deadline == p.s + horizon),
                "wrong stop or deadline",
            )
            if why == "time":
                _require(
                    p.static_exit_s == p.endpoint_s and p.static_exit == p.endpoint,
                    "timed settlement disagrees with endpoint",
                )
    _require(len(result) == len(events) * 4, "incomplete path grid")
    return result


def _potential(orders, fee, limit=None):
    """One unit, or up to three under the specified cap. Ignore the changing cash floor."""
    qty = Counter()
    unpriced = total = 0
    for reserve, p in orders:
        n = 1 if limit is None else min(3, limit // reserve)
        if not n:
            continue
        qty[n] += 1
        if pd.isna(p.static_gross):
            unpriced += 1
        else:
            total += n * _whole(p.static_gross)
    contracts = sum(n * count for n, count in qty.items())
    return dict(
        n=sum(qty.values()),
        qty={str(n): qty[n] for n in range(1, 4)},
        unpriced=unpriced,
        contracts=contracts,
        gross_cents=None if unpriced else total,
        cost_cents=None if unpriced else contracts * fee,
        net_cents=None if unpriced else total - contracts * fee,
    )


def _capacity(delay, ledger, paths, accounts):
    fee = _FEES[delay]
    orders = [
        (125 * _whole(row.r) + fee, paths[row.date, row.s, row.side, delay])
        for row in ledger[ledger.policy == "full_static"].itertuples(index=False)
    ]
    bands = {
        "fits120": [(u, p) for u, p in orders if u <= 12000],
        "extra240": [(u, p) for u, p in orders if 12000 < u <= 24000],
        "over240": [(u, p) for u, p in orders if u > 24000],
    }
    info = {k: _potential(group, fee) for k, group in bands.items()}
    info["caps"] = {}
    for cap in (120, 240):
        limit = 100 * cap
        policy = f"full_fixed{cap}"
        actual = accounts[policy][str(delay)]
        feasible = [(u, p) for u, p in orders if u <= limit]
        one = _potential(feasible, fee)
        scaled = _potential(feasible, fee, limit)
        before, after = scaled["net_cents"], actual["net_cents"]
        effect = None if before is None or after is None else after - before
        # Equity can reduce the last order from three to one without rejecting it.
        # Only an identical number of contracts rules out a funding effect here.
        if actual["complete"]:
            _require(actual["contracts"] <= scaled["contracts"], "size exceeds position limit")
            if actual["contracts"] == scaled["contracts"]:
                _require(
                    effect == 0 and actual["qty"] == scaled["qty"], "unexplained funding effect"
                )
        info["caps"][str(cap)] = dict(
            max_ticks_by_quantity={str(q): (limit // q - fee) // 125 for q in (1, 2, 3)},
            blocked_by_cap=len(orders) - len(feasible),
            one=one,
            scaled=scaled,
            funding_effect_cents=effect,
        )
    return info


def _funded(days, rows, actual):
    """Actual start-of-year capital carries over. Include all scheduled idle dates."""
    if not actual["complete"]:
        return dict(available=False)
    annual = defaultdict(list)
    for day in days:
        annual[day[:4]].append(day)
    ordered = sorted(rows, key=lambda r: r.date)
    positions = {r.date: r for r in ordered if r.status == "sent"}
    cash = _INITIAL
    years = {}
    for year, dates in annual.items():
        opened = high = cash
        risked = dd = count = units = 0
        for day in dates:
            if day not in positions:
                continue
            r = positions[day]
            risked += _whole(r.risk_cents)
            dd = max(dd, high - cash + _whole(r.mae_cents), _whole(r.drawdown_cents))
            high = max(high, cash + _whole(r.mfe_cents))
            count += 1
            units += _whole(r.qty)
            cash += _whole(r.net_cents)
        years[year] = dict(
            days=len(dates),
            positions=count,
            contracts=units,
            reserve_sum_cents=risked,
            start_cents=opened,
            end_cents=cash,
            net_cents=cash - opened,
            return_pct=100 * (cash - opened) / opened if opened > 0 else None,
            marked_drawdown_cents=dd,
        )
    _require(cash == actual["ending_cents"] and len(positions) == actual["n"], "annual balance")
    tail = sorted(_whole(r.net_cents) for r in positions.values())[: (len(positions) + 19) // 20]
    return dict(
        available=True,
        return_pct=100 * (cash - _INITIAL) / _INITIAL,
        marked_drawdown_vs_initial_pct=100 * actual["marked_drawdown_cents"] / _INITIAL,
        worst_five_pct_n=len(tail),
        worst_five_pct_total_cents=sum(tail) if tail else None,
        annual=years,
    )


def _audit(events, paths, scores, ledger, daily, accounts, *, long, horizon):
    """Shared funding arithmetic for one timed opportunity per scheduled day."""
    _require(type(long) is bool, "expected a boolean long-only selector")
    days = sorted(daily.date.unique().tolist())
    alternatives = _timed(events, paths, horizon)
    scored = scores.assign(full_side=1, base_side=0) if long else scores
    verify(
        days, events, paths, scored, ledger, daily, accounts, horizon=horizon, deterministic=True
    )
    actual = accounts["policies"]
    capacity = {
        str(d): _capacity(d, ledger[ledger.scenario == d], alternatives, actual) for d in _FEES
    }
    groups = defaultdict(list)
    for r in ledger.itertuples(index=False):
        groups[r.policy, str(r.scenario)].append(r)
    funded = {
        name: {z: _funded(days, groups[name, z], book) for z, book in delays.items()}
        for name, delays in actual.items()
    }
    return dict(
        dates=len(days),
        eligible=len(events),
        approvals=int(scored.full_side.ne(0).sum()),
        capacity=capacity,
        funded=funded,
        risk=risk(ledger),
    )


def check(events, paths, scores, ledger, daily, accounts, *, long=False):
    """Verify the main or long-only book and return a JSON-ready exposure analysis.

    Always supply the original scores, including for the long-only comparison.
    The calendar is the complete daily table and inputs are evaluation rows only.
    """
    _directions(events, scores)
    return _audit(events, paths, scores, ledger, daily, accounts, long=long, horizon=1800)
