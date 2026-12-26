"""Post-study SPY maintenance sensitivity using only saved decisions and local tapes.

Run in the project environment with the quant package on the Python path.
The CSV reports risk diagnostics only. A breach invalidates the path, and the
simulator cannot determine a broker liquidation price or account eligibility.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m28.execution import simulate
from quant.m29.capital import ASSUMPTIONS, PROFILES

ALTERNATE = {
    "bars": "049d144feed9dbe7b5070ae4de31e1142fea030656d8fec5858c4ee6cb75751c",
    "valid": "c21d171f0638997c5b2eb22fd4891fea5a93fc04f54967b0c42e502301b65243",
}


def market(path, hashes):
    with np.load(path, allow_pickle=False) as src:
        data = {k: src[k] for k in ("dates", "bars", "valid")}
    for key, values in data.items():
        if hashlib.sha256(values.tobytes()).hexdigest() != hashes[key]:
            raise ValueError(f"Unexpected {key} array in {path}")
    return data


def saved(folder, valid):
    orders = pd.read_csv(folder / "opportunities.csv.gz")
    votes = pd.read_csv(folder / "changes.csv.gz")
    if not votes.side.isin([-1, 1]).all() or votes.duplicated(["day", "t"]).any():
        raise ValueError("Unexpected exit votes")
    if not (votes.day.between(0, len(valid) - 1) & votes.t.between(0, 389)).all():
        raise ValueError("Exit vote outside the tape")
    controls = {}
    for name, opposite in (("exit_long", -1), ("exit_short", 1)):
        rows = votes.loc[votes.side == opposite]
        controls[name] = np.zeros_like(valid)
        controls[name][rows.day, rows.t] = True
    return orders, controls, pd.read_csv(folder / "summary.csv")


def check(book, archived, scenario, name):
    ref = archived.loc[(archived.name == name) & (archived.scenario == scenario)]
    if len(ref) != 1 or len(book.trades) != ref.trades.item():
        raise ValueError(f"Trade count mismatch for {scenario} {name}")
    for key in ("gross", "fees", "friction", "net"):
        if round(book.trades[key].sum(), 2) != ref[key].item():
            raise ValueError(f"Archived {key} mismatch for {scenario} {name}")


def diagnostic(book, cfg):
    if not book.summary["resolved"]:
        raise ValueError("Unresolved position")
    t = book.trades
    hit = t.loc[t.margin_hit == 1]
    unfilled = book.decisions.loc[book.decisions.date > t.date.iloc[-1]]
    tail = int(unfilled.status.eq("unfunded").sum())
    # The hypothetical shock uses the study's recorded transaction costs.
    # Revalue the shares upwards on shorts and downwards on longs.
    gross = t.qty * t.entry
    equity = t.cash_before - 0.03 * gross - t.fees - t.friction
    requirement = cfg.maintenance * gross * (1 - 0.03 * t.side)
    shock = equity < requirement
    report = dict(
        gross_cap=cfg.gross_limit,
        maintenance_pct=round(100 * cfg.maintenance),
        trades=len(t),
        short_trades=int((t.side < 0).sum()),
        last_trade=int(t.date.iloc[-1]),
        later_unfunded=tail,
        floor_hits=int(t.floor_hit.sum()),
        maintenance_hits=len(hit),
        first_breach="",
        breach_side="",
        breach_shares="",
        shock3_short=int((shock & (t.side < 0)).sum()),
        shock3_long=int((shock & (t.side > 0)).sum()),
    )
    if len(hit):
        trade = hit.iloc[0]
        report.update(
            first_breach=int(trade.date),
            breach_side="short" if trade.side < 0 else "long",
            breach_shares=int(trade.qty),
        )
    return report


def run(results, tape, alternate=None):
    hashes = json.loads((results / "tape.json").read_text())["arrays"]
    main = market(tape, hashes)
    alt = market(alternate, hashes | ALTERNATE) if alternate else None
    for stage in ("recent", "history"):
        orders, controls, archived = saved(results / stage, main["valid"])
        for case in ("normal", "stress"):
            for name in ("fixed150", "below_two", "two", "three"):
                cfg = replace(PROFILES[name], **ASSUMPTIONS[case])
                model = "primary" if name == "fixed150" else name
                base = simulate(main, orders, cfg, controls)
                check(base, archived, case, model)
                row = dict(stage=stage, fills="main", scenario=case, profile=model)
                yield row | diagnostic(base, cfg)
                if name in ("fixed150", "two"):
                    stricter = replace(cfg, maintenance=0.50)
                    book = simulate(main, orders, stricter, controls)
                    yield row | diagnostic(book, stricter)
                if name == "two" and alt is not None and stage == "recent":
                    # Same decisions on a second price tape, under both maintenance rates.
                    for rate in (0.30, 0.50):
                        other = replace(cfg, maintenance=rate)
                        book = simulate(alt, orders, other, controls)
                        yield row | dict(fills="alternate") | diagnostic(book, other)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("artifacts/model29"))
    parser.add_argument("--tape", type=Path, required=True, help="study all.npz")
    parser.add_argument("--alternate", type=Path, help="optional study alternate.npz")
    parser.add_argument("--out", type=Path, help="new CSV file, default standard output")
    args = parser.parse_args()
    frame = pd.DataFrame(run(args.results, args.tape, args.alternate))
    frame.to_csv(args.out or sys.stdout, mode="x", index=False)
