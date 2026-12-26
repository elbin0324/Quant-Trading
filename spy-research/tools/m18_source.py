"""Reprice frozen one-second ES decisions on the alternate M2 observation clock."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import MAX_GAP, read
from quant.m5_exits import _continuous, _last_move, end
from quant.m12_execution import HOLD, _settle, _tape, _Window
from quant.m18_basis import CASES
from tools.m16_account import read as table
from tools.m18_basis import pilot

KEY = ["date", "s", "d", "delay"]
COLUMNS = [
    *KEY,
    "exact",
    "entry_s",
    "entry_ticks",
    "early_s",
    "early_ticks",
    "early_reason",
    "fixed_s",
    "fixed_ticks",
    "fixed_reason",
    "early_gross",
    "fixed_gross",
]
LEGS = ("early", "fixed")
KNOWN = ("time", "gap")


def contacts(root, prior):
    """Only the exact-pair audit uses future availability, never the trade clock."""
    days, events = pilot(prior)
    frame = table(prior, "cadence")
    q = frame.loc[frame.arm.eq("one"), ["date", "s", "d", "visit", "trigger"]]
    basis = pd.read_csv(root / "basis.csv", float_precision="round_trip")
    keys = [(day, s, d, delay) for day, s, d, _ in events for delay, fee in CASES.values()]
    if list(basis[KEY].itertuples(index=False, name=None)) != keys:
        raise ValueError("Expected every frozen decision and both delays")
    exact = basis.entry_status.eq("paired") & basis.exit_status.eq("paired")
    if not exact.equals(basis.es_gross.notna()):
        raise ValueError("Inconsistent original endpoint availability")
    basis = basis[KEY].assign(exact=exact.astype(int), original=basis.es_gross)
    return days, basis.merge(q, on=KEY[:3], validate="many_to_one")


def price(day, t, p, s, d, delay, visit, trigger):
    """Use only the prior M2 observation to initialize continuity at the external clock."""
    if (
        delay not in (6, 12)
        or d not in (-1, 1)
        or (pd.notna(trigger) and trigger <= s)
        or end(day, s) <= s + HOLD
    ):
        raise ValueError("Invalid visit or early release")
    i = t.searchsorted(s, side="right") - 1
    if i < 0 or s - t[i] > MAX_GAP:
        return dict(early_reason="missing", fixed_reason="missing")
    limit = end(day, s)
    fixed = s + HOLD
    deadline = t.searchsorted(fixed)
    upper = min(deadline + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    w = _Window(fixed, deadline, limit, cut, gap)
    e = t.searchsorted(s + delay)
    result = {}
    if e < cut:
        result.update(entry_s=t[e], entry_ticks=4 * (p[e] - visit))
    early = min(fixed, trigger + delay) if pd.notna(trigger) else fixed
    for leg, due in (("early", early), ("fixed", fixed)):
        window = w._replace(due=due, deadline=t.searchsorted(due))
        a = _settle(t, p, window, e, delay, d, None)
        result[leg + "_s"] = a.exit_s
        result[leg + "_reason"] = a.reason
        if a.exit is not None:
            result[leg + "_ticks"] = 4 * (a.exit - visit)
        result[leg + "_gross"] = a.gross
    return result


def rebuild(q, data):
    rows = []
    for day, block in q.groupby("date", sort=False):
        path = data / f"{day}.npy"
        t, p = _tape(read(path)) if path.exists() else (np.array([], dtype=int), np.array([]))
        for r in block.itertuples(index=False):
            rows.append(
                dict(
                    date=day,
                    s=r.s,
                    d=r.d,
                    delay=r.delay,
                    exact=r.exact,
                    **price(day, t, p, r.s, r.d, r.delay, r.visit, r.trigger),
                )
            )
    frame = pd.DataFrame(rows, columns=COLUMNS)
    for field in frame.select_dtypes(include="object"):
        if field != "date" and not field.endswith("_reason"):
            frame[field] = frame[field].astype(float)
    return frame


def validate(q, marks):
    checks = [*KEY, "exact"]
    if not marks[checks].equals(q[checks]) or not q.index.equals(marks.index):
        raise ValueError("Incomplete or misaligned source control")
    for k in ("entry_ticks", "early_ticks", "fixed_ticks", "entry_s", "early_s", "fixed_s"):
        if marks[k].dropna().mod(1).ne(0).any():
            raise ValueError("Expected integer seconds and ticks")
    for reason in ("missing", "cancel"):
        if not marks.early_reason.eq(reason).equals(marks.fixed_reason.eq(reason)):
            raise ValueError("Inconsistent entry availability")
    entered = ~marks.early_reason.isin(["missing", "cancel"])
    earliest = q.s + q.delay
    if (
        not entered.equals(marks.entry_s.notna())
        or not entered.equals(marks.entry_ticks.notna())
        or (marks.entry_s < earliest).any()
        or (marks.entry_s >= earliest + MAX_GAP).any()
        or (marks.early_s > marks.fixed_s).any()
        or (
            marks.early_s.eq(marks.fixed_s)
            & marks.early_ticks.ne(marks.fixed_ticks)
            & marks.early_ticks.notna()
        ).any()
    ):
        raise ValueError("Unmatched entry or exit clocks")
    for leg in LEGS:
        reason = marks[leg + "_reason"]
        clock, ticks = marks[leg + "_s"], marks[leg + "_ticks"]
        gross = 1.25 * q.d * (ticks - marks.entry_ticks)
        due = q.s + HOLD
        if leg == "early":
            due = np.fmin(due, q.trigger + q.delay)
        if (
            not reason.isin([*KNOWN, "missing", "cancel", "unresolved"]).all()
            or not clock.isna().equals(reason.eq("missing"))
            or not ticks.notna().equals(reason.isin(KNOWN))
            or (clock <= q.s).any()
            or (clock < marks.entry_s).any()
            or (reason.eq("time") & ((clock < due) | (clock >= due + MAX_GAP))).any()
            or not np.array_equal(
                gross.mask(reason.eq("cancel"), 0), marks[leg + "_gross"], equal_nan=True
            )
        ):
            raise ValueError("Invalid source settlement")


def _summary(rows, fee):
    out = dict(contacts=len(rows), days=int(rows.date.nunique()))
    for leg in LEGS:
        status = rows[leg + "_reason"]
        paid = status.isin(KNOWN)
        gross = float(rows.loc[paid, leg + "_gross"].sum())
        n = int(paid.sum())
        out[leg] = dict(
            n=n,
            cancel=int(status.eq("cancel").sum()),
            gap=int(status.eq("gap").sum()),
            unresolved=int(status.eq("unresolved").sum()),
            missing=int(status.eq("missing").sum()),
            gross=gross,
            net=round(gross - fee * n, 2),
        )
    matched = rows.fixed_reason.isin(KNOWN) & rows.original.notna()
    change = rows.loc[matched, "fixed_gross"] - rows.loc[matched, "original"]
    out["paired"] = dict(
        n=int(matched.sum()),
        original=float(rows.loc[matched, "original"].sum()) if len(change) else None,
        difference=float(change.sum()) if len(change) else None,
        mean_absolute=float(abs(change).mean()) if len(change) else None,
    )
    return out


def study(days, q, marks):
    validate(q, marks)
    report = dict(days=days)
    joined = marks.assign(original=q.original)
    for name, (delay, cents) in CASES.items():
        x = joined[joined.delay.eq(delay)]
        report[name] = {
            seg: _summary(rows, cents / 100)
            for seg, rows in (
                ("all", x),
                ("exact", x[x.exact.eq(1)]),
                ("missing", x[x.exact.eq(0)]),
            )
        }
    return report


def run(root, prior, data=None):
    days, q = contacts(root, prior)
    marks = table(root, "source") if data is None else rebuild(q, data)
    report = study(days, q, marks)
    if data is not None:
        marks.to_csv(
            root / "source.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
        )
    (root / "source.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model18"))
    cli.add_argument("--prior", type=Path, default=Path("artifacts/model15"))
    cli.add_argument("--data", type=Path, default=Path("data/m2"))
    cli.add_argument("--rebuild", action="store_true")
    args = cli.parse_args()
    run(args.root, args.prior, args.data if args.rebuild else None)
