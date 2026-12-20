"""Closing pressure at one clock. Separate direction, entry lag, stops and funding."""

import numpy as np

from . import m21_stats as shared
from .m21_account import COST, DELAYS, MATCHED
from .m22_stats import _accounts
from .m23_stats import _recent

SEED = 25025
PRIMARY = "full_static"
LONG = "long_static"
CONTROLS = ("cash", "base_static", LONG, "full_dynamic")
KEY = ["date", "s"]
START = 77_380  # 15:29:40 Eastern on the 18:00 session clock
FLAGS = [f"{code}_{side}_trail" for code in ("n", "z") for side in ("long", "short")]


def _portfolios(days, daily, long_daily, slots, *, seed=SEED):
    books, cash, fixed = _accounts(days, daily)
    long_books, long_cash, _ = _accounts(days, long_daily)
    books[LONG] = long_books[PRIMARY]
    differences = {}
    for name in CONTROLS:
        for delay in DELAYS:
            left = cash[PRIMARY, delay]
            if name == "cash":
                delta = left
            else:
                right = long_cash[PRIMARY, delay] if name == LONG else cash[name, delay]
                delta = shared._difference(left, right)
            differences[name, delay] = delta
    primary = shared._comparisons(days, differences, seed=seed)
    matched = shared._comparisons(days, fixed, seed=seed)
    recent = sum(d >= "2025" for d in days)
    for name, scenarios in books.items():
        src, policy = (long_daily, PRIMARY) if name == LONG else (daily, name)
        for label, row in scenarios.items():
            block = src[src.policy.eq(policy) & src.scenario.eq(int(label))]
            if block.n.gt(1).any() or (~block.date.isin(slots) & block.n.gt(0)).any():
                raise ValueError("Expected at most one position per usable closing clock")
            n = block.n[block.date.ge("2025")]
            _recent(row, recent)
            ok = row["available"]
            costs = int(block.cost_cents.sum()) if ok else None
            if ok and (
                block.cost_cents.isna().any()
                or block.gross_cents.isna().any()
                or not block.cost_cents.eq(block.contracts * COST[int(label)]).all()
                or not block.gross_cents.eq(block.net_cents + block.cost_cents).all()
            ):
                raise ValueError("Inconsistent closing costs or gross settlement")
            row.update(
                mean_entries=row["n"] / len(days) if ok else None,
                slot_fraction=row["n"] / len(slots) if ok and len(slots) else None,
                contracts=int(block.contracts.sum()) if ok else None,
                fees=shared._dollars(costs) if ok else None,
                gross=shared._dollars(block.gross_cents.sum()) if ok else None,
                recent_n=int(n.sum()) if ok and recent else None,
                recent_one_to_three=int(n.between(1, 3).sum()) if ok and recent else None,
                recent_mean_entries=float(n.mean()) if ok and recent else None,
            )
    for group in (primary, matched):
        for scenarios in group["comparisons"].values():
            for row in scenarios.values():
                _recent(row, recent)
    return dict(
        books=books,
        primary=dict(challenger=PRIMARY, **primary),
        matched=dict(repriced=MATCHED, **matched),
    )


def _signals(days, events, scores):
    cols = [*KEY, "d", "open_side", "r", "mark", "prev_mark", "open_mark"]
    x = events[cols].merge(scores[[*KEY, "full_side", "base_side", *FLAGS]], on=KEY, validate="1:1")
    if (
        x.empty
        or len(x) != len(events)
        or len(x) != len(scores)
        or x.date.duplicated().any()
        or not x.date.isin(days).all()
        or x.isna().any().any()
        or not shared._integer(x.s).between(START, START + 9).all()
        or not shared._integer(x.r).ge(12).all()
        or any(not shared._integer(x[k]).gt(0).all() for k in ("mark", "prev_mark", "open_mark"))
        or not x.d.eq(np.sign(x.mark - x.prev_mark)).all()
        or not x.open_side.eq(np.sign(x.mark - x.open_mark)).all()
        or not x.full_side.eq(x.d).all()
        or not x.base_side.eq(x.open_side).all()
        or not x[FLAGS].eq(1).all().all()
    ):
        raise ValueError("Expected a single closing signal and both anchor signs per date")
    return x


def _align(x, paths, *, horizon=1800):
    """Keep both market sides on the same delayed clocks, including abstentions."""
    if len(paths) != 4 * len(x):
        raise ValueError("Expected four alternatives per closing clock")
    out = {}
    for delay in DELAYS:
        a = x.copy()
        for side, tag in ((1, "long"), (-1, "short")):
            p = paths[paths.delay.eq(delay) & paths.side.eq(side)]
            z = x[KEY].merge(p, on=KEY, validate="1:1", sort=False)
            if len(z) != len(x):
                raise ValueError("Missing side or execution delay")
            for col in (
                "entry",
                "entry_s",
                "endpoint",
                "endpoint_s",
                "static_net",
                "trail_net",
                "static_gross",
                "trail_gross",
            ):
                z[col] = shared._integer(z[col]).astype(float)
            if (
                not z.entry.isna().equals(z.entry_s.isna())
                or not z.endpoint.isna().equals(z.endpoint_s.isna())
                or (z.entry_s < z.s + delay).any()
                or (z.entry_s >= z.s + horizon).any()
                or (z.endpoint_s < z.s + horizon).any()
                or (z.endpoint.notna() & z.entry.isna()).any()
                or not z.static_reason.isin(["stop", "time", "gap", "unresolved"]).all()
                or not z.static_net.isna().equals(z.static_reason.eq("unresolved"))
                or not z.static_net.equals(z.static_gross - COST[delay])
                or not z.trail_net.equals(z.trail_gross - COST[delay])
                or (z.endpoint.notna() & z.static_reason.isin(["gap", "unresolved"])).any()
                or (
                    z.static_reason.eq("time")
                    & ~z.static_gross.eq(side * 125 * (z.endpoint - z.entry))
                ).any()
            ):
                raise ValueError("Invalid timed settlement or terminal mark")
            for col in ("entry", "entry_s", "endpoint", "endpoint_s"):
                if tag == "long":
                    a[col] = z[col]
                elif not a[col].equals(z[col]):
                    raise ValueError("Opposite sides differ on the same observation clock")
            a[tag + "_net"] = z.static_net / 100
            a[tag + "_trail"] = z.trail_net / 100
            a[tag + "_why"] = z.static_reason
        out[delay] = a
    for col in ("endpoint", "endpoint_s"):
        if not out[6][col].equals(out[12][col]):
            raise ValueError("Inconsistent closing endpoint by delay")
    return out


def _payout(a, sign, field):
    pick = a["long_" + field].where(sign.eq(1), a["short_" + field])
    return pick.where(sign.ne(0), 0)


def _measure(a, sign, delay):
    """One direction's mean over priced active signals, plus an uninterrupted subset."""
    active = sign.ne(0)
    net = _payout(a, sign, "net")
    trail = _payout(a, sign, "trail")
    reason = a.long_why.where(sign.eq(1), a.short_why)
    taken = active & net.notna()
    paired = taken & trail.notna()
    intact = taken & a.endpoint.notna()
    side = sign[intact]
    z = a[intact]
    hypothetical = side * (z.endpoint - z.mark) * 1.25
    lag = side * (z.entry - z.mark) * 1.25
    terminal = side * (z.endpoint - z.entry) * 1.25
    cost = COST[delay] / 100
    stopped = net[intact] + cost
    return dict(
        n=len(a),
        active=int(active.sum()),
        ties=int((~active).sum()),
        long=int(sign.eq(1).sum()),
        short=int(sign.eq(-1).sum()),
        priced=int(taken.sum()),
        missing=int((active & net.isna()).sum()),
        stops=int((taken & reason.eq("stop")).sum()),
        gaps=int((taken & reason.eq("gap")).sum()),
        gross=shared._mean(net[taken] + cost),
        net=shared._mean(net[taken]),
        trail_pairs=int(paired.sum()),
        timed_minus_trail=shared._mean(net[paired] - trail[paired]),
        uninterrupted=dict(
            n=len(z),
            missing=int(active.sum() - len(z)),
            after_cash_close=int(z.endpoint_s.ge(79200).sum()),
            decision_to_end=shared._mean(hypothetical),
            decision_to_fill=shared._mean(lag),
            fill_to_end=shared._mean(terminal),
            stop_effect=shared._mean(stopped - terminal),
            gross=shared._mean(stopped),
            net=shared._mean(net[intact]),
        ),
    )


def _economics(a, delay):
    # Comparisons include ties as abstentions, unlike single-action payoff summaries.
    direction = {"previous": a.d, "open": a.open_side, "long": a.d * 0 + 1}
    payout = {k: _payout(a, side, "net") for k, side in direction.items()}
    known = payout["previous"].notna() & payout["open"].notna() & payout["long"].notna()
    out = {k: _measure(a, side, delay) for k, side in direction.items()}
    out["joint"] = dict(
        n=len(a),
        paired=int(known.sum()),
        disagreements=int(a.d.ne(a.open_side).sum()),
        previous_net=shared._mean(payout["previous"][known]),
        previous_minus_open=shared._mean((payout["previous"] - payout["open"])[known]),
        previous_minus_long=shared._mean((payout["previous"] - payout["long"])[known]),
    )
    return out


def stats(days, daily, long_daily, events, paths, scores):
    """Analyze evaluation dates only. Market signs are fixed before delayed entry."""
    days = shared._validate_days(days)
    signals = _signals(days, events, scores)
    by_delay = _align(signals, paths)
    return dict(
        scope=(
            "Exploratory closing-window ES proxy on reused dates. One possible decision per "
            "scheduled date. Paired month draws omit prior search and cross-month dependence."
        ),
        start=days[0],
        end=days[-1],
        dates=len(days),
        slots=len(signals),
        recent_dates=sum(d >= "2025" for d in days),
        months=len({d[:7] for d in days}),
        seed=SEED,
        draws=shared.DRAWS,
        **_portfolios(days, daily, long_daily, signals.date),
        economics={
            str(delay): dict(
                all=_economics(a, delay), annual=shared._yearly(a, lambda x: _economics(x, delay))
            )
            for delay, a in by_delay.items()
        },
    )
