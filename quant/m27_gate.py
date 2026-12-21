"""Explain the V27 entry gate using frozen scores and the funded decision states."""

from collections import Counter
from math import isclose, isfinite

from .m21_account import COST, TICK
from .m27_control import CAP
from .m27_learn import restore

_FIELDS = (
    "date s d r status limit headroom_cents pnl_cents side qty entry_direct entry_advantage"
).split()
_BLOCKED = ("occupied", "halt", "floor", "loss_budget")
_CATEGORIES = ("neither", "direct_only", "utility_only", "different_actions", "sent")


def _decision(scores):
    """Independent replay. Score order gives priority on exact positive ties."""
    direct = utility = False
    best = (0, 0, 0.0, 0.0)
    for row in scores:
        if not isfinite(row[2]) or not isfinite(row[3]):
            raise ValueError("Non-finite V27 entry forecast")
        direct |= row[2] > 0
        utility |= row[3] > 0
        if row[2] > 0 and row[3] > best[3]:
            best = row
    if best[1]:
        category = "sent"
    elif direct and utility:
        category = "different_actions"
    elif direct:
        category = "direct_only"
    elif utility:
        category = "utility_only"
    else:
        category = "neither"
    return category, best


def _policy(rows, actors, features):
    counts = Counter()
    sizes = Counter()
    actual, possible, direct_days, direct_opening = set(), set(), set(), set()
    total = 0.0
    for row in rows.sort_values(["date", "s"]).itertuples(index=False):
        day = row.date
        actor = actors[day[:4]]
        x = features[day, row.s, 0, 0]
        unit = TICK * row.r + COST[6]
        maximum = min(3, CAP // unit)
        # The first position of every session starts with zero realized day P&L.
        # Ignoring the floor can only enlarge this set of candidate actions.
        scores = actor.entry_scores(x, row.d, row.r, 0, maximum)
        opening, _ = _decision(scores)
        if opening in ("direct_only", "different_actions", "sent"):
            counts["opening_direct"] += 1
            direct_opening.add(day)
        if opening == "sent":
            counts["opening_both"] += 1
            possible.add(day)
        if day in possible:
            counts["remaining"] += 1
        if row.status in _BLOCKED:
            if row.side or row.qty:
                raise ValueError("Blocked V27 clock contains an entry")
            counts[row.status] += 1
            continue
        limit = int(min(CAP, row.headroom_cents) // unit)
        limit = min(3, limit)
        if limit != row.limit or limit <= 0 or row.status not in ("sent", "wait"):
            raise ValueError("Invalid funded V27 decision")
        if limit != maximum or row.pnl_cents != 0:
            scores = actor.entry_scores(x, row.d, row.r, row.pnl_cents, limit)
        category, (side, qty, direct, delta) = _decision(scores)
        if (
            (row.status == "sent") != (category == "sent")
            or (side, qty) != (row.side, row.qty)
            or not isclose(direct, row.entry_direct, abs_tol=1e-10, rel_tol=0)
            or not isclose(delta, row.entry_advantage, abs_tol=1e-10, rel_tol=0)
        ):
            raise ValueError("V27 funded choice or forecast differs from the saved policy")
        counts[category] += 1
        if category in ("direct_only", "different_actions", "sent"):
            direct_days.add(day)
        if category == "sent":
            if day not in possible or (day not in actual and row.pnl_cents != 0):
                raise ValueError("Entry precedes the first possible V27 position")
            actual.add(day)
            counts["follow"] += int(row.d == side)
            sizes[str(qty)] += 1
            total += direct
    return dict(
        clocks=len(rows),
        eligible=sum(counts[k] for k in _CATEGORIES),
        blocked={k: counts[k] for k in _BLOCKED},
        direct_positive=counts["direct_only"] + counts["different_actions"] + counts["sent"],
        direct_dates=len(direct_days),
        utility_positive=counts["utility_only"] + counts["different_actions"] + counts["sent"],
        **{k: counts[k] for k in _CATEGORIES},
        sent_dates=len(actual),
        follow=counts["follow"],
        sizes={k: sizes[k] for k in ("1", "2", "3")},
        predicted_net_usd=total,
        opening=dict(
            direct_positive=counts["opening_direct"],
            direct_dates=len(direct_opening),
            both=counts["opening_both"],
            both_dates=len(possible),
            remaining_clocks=counts["remaining"],
        ),
    )


def audit(ledger, fits, features):
    """Reprice neither a position nor a future opportunity. Check both ordinary books."""
    result = dict(
        scope=(
            "Continuous six-second books. Eligible clocks use actual pre-entry cash and "
            "size ceilings. Opening evaluates each clock at zero prior session P&L under "
            "the $120 cap without the equity floor. Remaining clocks include the first "
            "jointly positive feasible decision each date and every later clock."
        )
    )
    for key in ("joint", "local"):
        actors = {year: restore(data) for year, data in fits[key].items()}
        rows = ledger.loc[
            (ledger.policy == key) & (ledger.delay == 6) & (ledger.funding == "continuous"),
            _FIELDS,
        ]
        expected = {
            (day, s) for day, s, lag, side in features if day[:4] in actors and lag == side == 0
        }
        if (
            not expected
            or len(rows) != len(expected)
            or set(zip(rows.date, rows.s, strict=True)) != expected
            or any(a.joint != (key == "joint") for a in actors.values())
        ):
            raise ValueError("Incomplete V27 clock or policy coverage")
        result[key] = _policy(rows, actors, features)
    return result
