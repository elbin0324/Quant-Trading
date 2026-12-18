"""Reprice the frozen Model 6 seconds replay on matched MES transaction closes."""

import json

import numpy as np
import pandas as pd

from quant import m6_account as accounts
from quant import m6_learn as ml
from quant import m6_train as train
from quant.m2_sim import USD
from quant.m3_replay import days_from, tape
from quant.m5_quality import roll_window
from quant.m6_panel import BOOKS, DATA, STORE, read

ASOF = "2026-01-01"
FEE_CENTS = accounts.SCENARIOS["normal"][1]


def score(events):
    x = train.inputs(events)
    model, calibration = train.load(ASOF)
    if (
        events.empty
        or not x.date.between(ASOF, "2026-07-01", inclusive="left").all()
        or model["asof"] != ASOF
        or calibration["asof"] != ASOF
        or model["features"] != list(x.drop(columns=train.KEY))
    ):
        raise ValueError("Expected the January 2026 fold and its original predictors")
    raw = ml.raw(model, x)
    scored = pd.concat([x[train.KEY].assign(asof=ASOF), raw], axis=1)
    ev = ml.predict(calibration, scored).add_prefix("ev_")
    if not np.isfinite(ev).all().all():
        raise ValueError("Nonfinite calibrated estimates")
    return pd.concat([events, raw, ev], axis=1, verify_integrity=True), model["trained_through"]


def load_marks(events):
    coverage = json.loads((STORE / "seconds.json").read_bytes())
    days = days_from(DATA, True)
    closes = {}
    samples = paired = rolls = 0
    for day in days:
        observations, micro = tape(DATA, day, True)
        t, p = observations[:, 0], observations[:, 1]
        prices = np.r_[p, micro[~np.isnan(micro)]]
        if (
            len(t) != len(micro)
            or not np.isfinite(t).all()
            or (t % 1 != 0).any()
            or (np.diff(t) <= 0).any()
            or not np.isfinite(prices).all()
            or (prices <= 0).any()
            or (prices % 0.25 != 0).any()
        ):
            raise ValueError(f"Invalid seconds for {day}")
        samples += len(t)
        if roll_window(day):
            rolls += 1
            continue
        paired += int(np.isfinite(micro).sum())
        closes[day] = pd.DataFrame({"es": p, "mes": micro}, index=t.astype(int))
    if (len(days), samples, rolls, len(events)) != tuple(
        coverage[k] for k in ("days", "samples", "roll_days", "usable")
    ):
        raise ValueError("Seconds coverage disagrees with panel build")
    marks = pd.concat(closes, names=["date", "s"], verify_integrity=True)
    lookup(marks, events, "s", "mark")
    return marks, dict(
        first=days[0],
        last=days[-1],
        calendar_days=len(days),
        roll_days=rolls,
        calendar_es_seconds=samples,
        nonroll_es_seconds=len(marks),
        nonroll_paired_seconds=paired,
        contact_days=int(events.date.nunique()),
        contacts=len(events),
    )


def lookup(marks, rows, clock, field):
    """Exact day and second, including ES identity. A missing MES mark stays missing."""
    keys = pd.MultiIndex.from_arrays([rows.date, rows[clock]])
    source = marks.loc[keys]
    if not np.array_equal(source.es.to_numpy(), rows[field].to_numpy()):
        raise ValueError("ES prices disagree with the recorded clocks")
    return source.mes.to_numpy()


def compare(rows, marks):
    closed = rows.loc[~rows.reason.isin(train.NONFILLS)]
    if not (
        closed.side.isin([-1, 1]).all()
        and (closed.s < closed.entry_s).all()
        and (closed.entry_s < closed.exit_s).all()
        and (closed.cost == FEE_CENTS / 100).all()
    ):
        raise ValueError("Invalid side, clock or cost")
    entry = lookup(marks, closed, "entry_s", "entry")
    exit_price = lookup(marks, closed, "exit_s", "exit")
    left, right = np.isfinite(entry), np.isfinite(exit_price)
    both = left & right
    side = closed.side.to_numpy()
    es = side * (closed.exit.to_numpy() - closed.entry.to_numpy()) * USD
    if not np.array_equal(es, closed.gross.to_numpy()):
        raise ValueError("ES gross mismatch")
    es = np.rint(es * 100).astype(int) - FEE_CENTS
    if not np.array_equal(es / 100, closed.net.to_numpy()):
        raise ValueError("ES net mismatch")
    mes = side[both] * (exit_price[both] - entry[both]) * USD
    mes = np.rint(mes * 100).astype(int) - FEE_CENTS
    gap = mes - es[both]
    return dict(
        attempts=len(rows),
        attempts_by_plan=rows.plan.value_counts().to_dict(),
        skips=int((rows.reason == "skip").sum()),
        cancelled=int((rows.reason == "cancel").sum()),
        unresolved=int((rows.reason == "unresolved").sum()),
        closed=len(closed),
        gap_exits=int((closed.reason == "gap").sum()),
        matched=len(gap),
        entry_only=int((left & ~right).sum()),
        exit_only=int((~left & right).sum()),
        neither=int((~left & ~right).sum()),
        es_all_usd=int(es.sum()) / 100,
        matched_es_usd=int(es[both].sum()) / 100 if len(gap) else None,
        matched_mes_usd=int(mes.sum()) / 100 if len(gap) else None,
        mes_minus_es_usd=int(gap.sum()) / 100 if len(gap) else None,
        identical_net=int((gap == 0).sum()),
        max_abs_difference_usd=int(abs(gap).max()) / 100 if len(gap) else None,
    )


def run():
    events, through = score(read("events", ["seconds"]))
    # Complete all ES decisions before opening either instrument's valuation tape.
    ledgers = {
        name: accounts.account(events, name, "normal", accounts.choose(events, name))
        for name in accounts.POLICIES
        if name not in BOOKS
    }
    marks, coverage = load_marks(events)
    return dict(
        asof=ASOF,
        trained_through=through,
        cost_usd=FEE_CENTS / 100,
        highest_engine_ev_usd=float(events[train.EV].to_numpy().max()),
        coverage=coverage,
        policies={name: compare(rows, marks) for name, rows in ledgers.items()},
    )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
