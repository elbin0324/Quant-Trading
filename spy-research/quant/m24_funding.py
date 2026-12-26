"""Cross-check the V24 review against the original legs and funded order ledger."""

from math import isfinite

import pandas as pd


def _require(test, message):
    if not test:
        raise ValueError("V24 funding: " + message)


def _same(x, y):
    return (pd.isna(x) and pd.isna(y)) or (pd.notna(x) and pd.notna(y) and x == y)


def _equal(a, b, keys):
    for k in keys:
        _require(_same(getattr(a, k), getattr(b, k)), f"unexpected change in {k}")


def _leg(a, b, source, dest, fields, early_floor=None):
    for k in fields:
        expected = (
            early_floor if k == "floor" and early_floor is not None else getattr(a, source + k)
        )
        _require(_same(expected, getattr(b, dest + k)), f"sale disagrees at {dest + k}")


def _decision(event, incumbent, review, action, variant, fields):
    """Classify an outward commitment without looking at the eventual optimal action."""
    _require(
        event.d == review.d == incumbent.side and event.r == review.r,
        "changed original direction or risk",
    )
    _require(
        action.eligible == review.eligible and action.eligible in (0, 1), "eligibility mismatch"
    )
    prediction = action.predicted_gain
    _require(
        pd.isna(prediction) or (review.eligible and isfinite(prediction)),
        "forecast without an eligible state",
    )
    flatten = pd.notna(prediction) and prediction <= 0
    _require(action.flatten == int(flatten), "chosen action differs from forecast")
    _require(
        _same(review.hold_gross, incumbent.trail_gross)
        and _same(review.hold_net, incumbent.trail_net),
        "changed hold payment",
    )
    at = review.review_s
    if not review.eligible:
        _require(pd.isna(at) and pd.isna(review.gain), "ineligible gain or timestamp")
        _leg(incumbent, review, "trail_", "flat_", fields)
        return False
    _require(
        review.s + 60 <= at <= review.s + 69
        and int(at) == at
        and not incumbent.entry_gap
        and incumbent.entry_s < at
        and all(
            pd.isna(stamp) or stamp > at
            for stamp in (incumbent.trail_trigger_s, incumbent.trail_exit_s, incumbent.trail_gap_s)
        ),
        "review preempts a protective trigger, sale or interruption",
    )
    _require(
        review.flat_trigger_s == at
        and review.flat_due_s == at + review.delay
        and review.flat_reason in ("review", "gap", "unresolved"),
        "review order clock or reason",
    )
    if review.flat_reason == "unresolved":
        _require(
            all(
                pd.isna(x)
                for x in (review.flat_exit_s, review.flat_exit, review.flat_gross, review.flat_net)
            ),
            "unpriced review has value",
        )
    else:
        gross = 125 * event.d * (review.flat_exit - incumbent.entry)
        cost = {6: 372, 12: 622}[review.delay]
        _require(
            review.flat_exit_s >= review.flat_due_s
            and review.flat_gross == gross
            and review.flat_net == gross - cost,
            "review price, timing or cost",
        )
    if pd.isna(incumbent.trail_gross) or pd.isna(review.flat_gross):
        _require(pd.isna(review.gain), "unpriced gain")
    else:
        _require(
            review.gain == (incumbent.trail_gross - review.flat_gross) / 100,
            "paired gain disagrees with prices",
        )
    return variant == "flat" or (variant == "learned" and flatten)


def _funded(ledger, events, adjusted):
    """A review may amend an unsent sale. The initial side and quantity stay committed."""
    names = {
        "full_static",
        "full_dynamic",
        "full_trail",
        *(f"full_{rule}{cap}" for rule in ("fixed", "runner", "split") for cap in (120, 240)),
    }
    _require(
        len(ledger) == len(events) * len(names) * 2
        and ledger.policy.isin(names).all()
        and ledger.scenario.isin((6, 12)).all()
        and not ledger.duplicated(["date", "s", "policy", "scenario"]).any(),
        "missing or duplicate funded instruction",
    )
    legs = ("trigger_s", "due_s", "exit_s", "exit", "reason")
    for row in ledger.itertuples(index=False):
        event = events.get((row.date, row.s))
        _require(
            event is not None and row.side == event.d and row.r == event.r,
            "order is not the original sweep",
        )
        if row.status != "sent":
            continue
        path = adjusted[row.date, row.s, row.side, row.scenario]
        fixed = row.policy == "full_static" or row.policy.startswith("full_fixed")
        arm = "static" if fixed else "trail"
        partial = row.qty >= 2 and row.policy.startswith("full_split")
        _require(
            row.runner == arm and row.early_qty == int(partial),
            "wrong management or partial quantity",
        )
        _equal(row, path, ("entry_s", "entry", "touch_s"))
        _leg(path, row, arm + "_", "", legs)
        if partial:
            _leg(path, row, "early_", "early_", legs)


def check(events, paths, adjusted, reviews, actions, ledger, *, variant="learned"):
    """Audit one evaluation book. Always pass original actions, even for the controls.

    The separate funding reconstruction validates admission, chronological cash,
    drawdowns and all ordinary and scaled controls. This check verifies the
    instructions before and after the review, including every skipped proposal.
    """
    _require(variant in ("learned", "flat", "hold"), "unknown management variant")
    ids = ["date", "s"]

    def index(frame, keys):
        _require(not frame.duplicated(keys).any(), "duplicate observation")
        return {tuple(getattr(row, k) for k in keys): row for row in frame.itertuples(index=False)}

    signals = index(events, ids)
    keys = [*ids, "delay"]
    states = index(reviews, keys)
    decisions = index(actions, keys)
    original = index(paths, [*ids, "side", "delay"])
    result = index(adjusted, [*ids, "side", "delay"])
    expected = {(day, s, z) for day, s in signals for z in (6, 12)}
    _require(states.keys() == decisions.keys() == expected, "incomplete review population")
    _require(
        original.keys()
        == result.keys()
        == {(day, s, d, z) for day, s, z in expected for d in (-1, 1)}
        and paths.columns.equals(adjusted.columns),
        "changed path population",
    )
    fields = [k.removeprefix("trail_") for k in paths if k.startswith("trail_")]
    fixed = [k for k in paths if k.startswith("static_") or k.startswith("entry")]
    features = [k for k in paths if k.startswith("m_") or k == "touch_s"]
    for key, before in original.items():
        day, s, side, delay = key
        after = result[key]
        event = signals[day, s]
        _require(
            event.d in (-1, 1)
            and event.d == event.rule
            and event.s == event.sweep_s
            and event.mark == event.sweep_mark
            and event.d * (event.mark - event.level_tick) >= event.band,
            "invalid initial outward commitment",
        )
        review = states[day, s, delay]
        amend = side == event.d and _decision(
            event, before, review, decisions[day, s, delay], variant, fields
        )
        if not amend:
            _equal(before, after, paths.columns)
            continue
        _equal(before, after, fixed)
        _leg(review, after, "flat_", "trail_", fields)
        if pd.notna(before.early_trigger_s) and before.early_trigger_s <= review.review_s:
            # The early target may be in flight or already paid.
            _leg(before, after, "early_", "early_", fields)
        else:
            _leg(review, after, "flat_", "early_", fields, early_floor=-event.r)
        if pd.notna(before.touch_s) and before.touch_s > review.review_s:
            _require(
                all(pd.isna(getattr(after, k)) for k in features), "post-review touch retained"
            )
        else:
            _equal(before, after, features)
    _funded(ledger, signals, result)
