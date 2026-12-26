"""Close a hypothetical position when a later approved forecast opposes it.

Entries and primary training labels retain Model 13 execution. Only the
secondary account uses these alternative, earlier settlements.
"""

from bisect import bisect_right

import numpy as np
import pandas as pd

from .m2_sim import USD
from .m5_exits import end
from .m12_account import ID, RISK_FIELDS, SCENARIOS
from .m12_execution import DELAYS, _settle, _tape
from .m13_account import ordered
from .m13_execution import HOLD, OUTCOMES, _windows, distance

KEY = [*ID, "scenario"]
FIELDS = [*OUTCOMES, "stop_s", *RISK_FIELDS]
COLUMNS = [*KEY, "side", "opposite_s", *FIELDS]
NAMES = {1: "long", -1: "short"}


def _qualified(offers):
    if (
        offers.duplicated(ID).any()
        or not offers.v14_side.isin([-1, 0, 1]).all()
        or not np.isfinite(offers.edge_r).all()
    ):
        raise ValueError("Invalid decisions")
    return ordered(offers.loc[offers.v14_side.ne(0)])


def _times(group):
    # The same priority as entry, including the tie-break at one decision second.
    first = group.drop_duplicates("trigger")
    return {s: first.loc[first.v14_side.eq(s), "trigger"].tolist() for s in NAMES}


def _next(times, filled, delay, deadline):
    """Only a fresh forecast after entry can shorten the scheduled deadline."""
    i = bisect_right(times, filled)
    if i < len(times) and times[i] + delay < deadline:
        return times[i]
    return None


def alternatives(offers, load):
    """Replay qualified directions on private marks, saving only altered exits.

    The inputs omit all published execution outcomes. A stop stays live during
    the close delay. The original gap and stale-price rules still apply.
    """
    fields = [*ID, "mark", "current_atr", "pts", "edge_r", "v14_side"]
    changes = []
    for day, group in _qualified(offers[fields]).groupby("date"):
        t, p = _tape(load(day))
        times = _times(group)
        for r in group.itertuples(index=False):
            if r.pts != distance(r.current_atr):
                raise ValueError("Stop disagrees with decision-time range")
            w, _ = _windows(day, t, p, r.trigger, r.mark)
            for scenario, (prefix, _) in SCENARIOS.items():
                delay = DELAYS[prefix]
                e = int(t.searchsorted(r.trigger + delay))
                if e >= w.cut:
                    continue
                at = _next(times[-r.v14_side], t[e], delay, w.due)
                if at is None or t.searchsorted(at) >= w.cut:
                    continue
                due = at + delay
                early = w._replace(due=due, deadline=int(t.searchsorted(due)))
                outcome = _settle(t, p, early, e, delay, r.v14_side, r.pts)
                if outcome.reason != "time":
                    # A stop, gap, or missing price yields the original result.
                    continue
                changes.append(
                    {
                        **{k: getattr(r, k) for k in ID},
                        "scenario": scenario,
                        "side": r.v14_side,
                        "opposite_s": at,
                        **{k: getattr(outcome, k) for k in FIELDS},
                        "reason": "opposite",
                    }
                )
    return pd.DataFrame(changes, columns=COLUMNS).astype({"stop_s": float})


def _public_changes(offers):
    """Check timing and price without the private tape.

    An opposite close and the opposing proposal's hypothetical entry wait
    exactly the same time on the same marks. Its price is therefore public.
    """
    rows = []
    fields = [*ID, "v14_side", "edge_r"]
    for prefix in DELAYS:
        fields.extend([prefix + "_entry_s", prefix + "_entry"])
        for side in NAMES.values():
            fields.extend(f"{prefix}_{side}_{k}" for k in ("exit_s", "stop_s", "reason"))
    for day, group in _qualified(offers[fields]).groupby("date"):
        times = _times(group)
        events = group.to_dict("records")
        first = {}
        for r in events:
            first.setdefault(r["trigger"], r)
        for r in events:
            side, start = r["v14_side"], r["trigger"]
            deadline = min(start + HOLD, end(day, start) - 30)
            for scenario, (prefix, cents) in SCENARIOS.items():
                delay = DELAYS[prefix]
                key = f"{prefix}_{NAMES[side]}_"
                stamp = prefix + "_entry_s"
                if pd.isna(r[stamp]):
                    continue
                at = _next(times[-side], r[stamp], delay, deadline)
                if at is None:
                    continue
                other = first[at]
                fill = other[stamp]
                stop = r[key + "stop_s"]
                if (
                    pd.isna(fill)
                    or fill > r[key + "exit_s"]
                    or (fill == r[key + "exit_s"] and r[key + "reason"] == "gap")
                    or (pd.notna(stop) and stop + delay // 2 <= at + delay)
                ):
                    continue
                price = other[prefix + "_entry"]
                gross = side * USD * (price - r[prefix + "_entry"])
                rows.append(
                    {
                        **{k: r[k] for k in ID},
                        "scenario": scenario,
                        "side": side,
                        "opposite_s": at,
                        "exit_s": fill,
                        "exit": price,
                        "reason": "opposite",
                        "gross": gross,
                        "net": round(gross - cents / 100, 2),
                        "stop_s": stop if pd.notna(stop) and stop < at + delay else np.nan,
                    }
                )
    return rows


def apply(offers, changes):
    """Validate the sparse alternative outcomes and substitute before routing."""
    if changes.duplicated(KEY).any():
        raise ValueError("Duplicate adaptive exit")
    fields = [k for k in COLUMNS if k not in RISK_FIELDS]
    expected = pd.DataFrame(_public_changes(offers), columns=fields).set_index(KEY)
    actual = changes[fields].set_index(KEY)
    try:
        pd.testing.assert_frame_equal(
            actual.sort_index(), expected.sort_index(), check_dtype=False, check_exact=True
        )
    except AssertionError as error:
        raise ValueError("Opposite exits disagree with qualified decisions") from error

    result = offers.copy().reset_index(drop=True)
    index = pd.MultiIndex.from_frame(result[ID])
    for (scenario, side), a in changes.groupby(["scenario", "side"]):
        prefix = f"{SCENARIOS[scenario][0]}_{NAMES[side]}_"
        positions = index.get_indexer(pd.MultiIndex.from_frame(a[ID]))
        low, high, draw = (a[k].to_numpy(float) for k in RISK_FIELDS)
        gross = a.gross.to_numpy(float)
        original = result.iloc[positions]
        if (
            not np.isfinite([low, high, draw]).all()
            or (low > np.minimum(0, gross)).any()
            or (high < np.maximum(0, gross)).any()
            or (draw < np.maximum(-low, high - gross)).any()
            or (draw > high - low).any()
            or (low < original[prefix + "low"].to_numpy()).any()
            or (high > original[prefix + "high"].to_numpy()).any()
            or (draw > original[prefix + "intra_drawdown"].to_numpy()).any()
        ):
            raise ValueError("Impossible bounds for shortened trade")
        for field in FIELDS:
            result.loc[positions, prefix + field] = a[field].to_numpy()
    return result
