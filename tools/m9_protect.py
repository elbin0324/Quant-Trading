"""Reprice three runners with delayed fee-cover and peak-based stops."""

import hashlib
import json
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_three
from quant.m4_freeze import digest
from quant.m5_exits import TICK, _continuous, _last_move, end
from quant.m5_panel import dump
from quant.m7_exit import BUFFER, HOLD
from tools import m8_risk as risk
from tools import m9_partial as pair
from tools.m9_bridge import breakdown

MODES = ("runners", "lock", "trail", "stagger")
INFO = "idx date s trigger plan side score".split()
PLAN = Path("docs/m9-protect.md")


def paths(t, p, row, delay, fee):
    """All legs share the tape prefix and initial risk. Only the protection differs."""
    width, trigger, side = row.pts, row.trigger, row.side
    i, e = t.searchsorted([trigger, trigger + delay])
    if (
        delay not in (6, 12)
        or side not in (-1, 1)
        or not 4 <= width <= 20
        or width % TICK
        or i >= len(t)
        or t[i] != trigger
    ):
        raise ValueError("Invalid signal or width")
    limit = end(row.date, trigger)
    due = min(trigger + delay + risk.MAX_GAP - 1 + HOLD, limit - BUFFER)
    upper = min(t.searchsorted(due) + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)

    def pack(legs):
        groups = [(x, x, x) for x in legs] + [legs]
        return {k: m9_three.combine(t, p, row, v, fee) for k, v in zip(MODES, groups, strict=True)}

    if e >= cut:
        cancelled = dict(
            entry=None,
            entry_s=None,
            stop_pts=width,
            reason="cancel",
            exit_s=limit if gap is None else int(t[gap]),
        )
        return pack((cancelled,) * 3)
    due = min(t[e] + HOLD, limit - BUFFER)
    timeout = int(t.searchsorted(due))
    move = side * (p[e : min(timeout, cut)] - p[e])
    peak = np.maximum.accumulate(move)
    cover = TICK * ceil(fee / (100 * risk.USD * TICK))

    def leg(level, kind):
        hit = move <= level
        j = int(hit.argmax())
        k, reason = timeout, "time"
        if hit[j] and t[e + j] + delay // 2 <= due:
            k = int(t.searchsorted(t[e + j] + delay // 2))
            reason = "stop" if level[j] == -width else "lock" if level[j] == cover else kind
        if k >= cut:
            k, reason = gap, "gap" if gap is not None else "unresolved"
        return dict(
            entry_s=int(t[e]),
            entry=float(p[e]),
            stop_pts=width,
            exit_s=limit if k is None else int(t[k]),
            exit=None if k is None else float(p[k]),
            gross=None if k is None else side * (p[k] - p[e]) * risk.USD,
            reason=reason,
        )

    fixed = np.full(len(move), -width)
    locked = np.where(peak >= width, cover, fixed)
    trail = np.where(peak >= width, np.maximum(cover, peak - width), fixed)
    return pack((leg(fixed, "stop"), leg(locked, "lock"), leg(trail, "trail")))


def price(offers, tape):
    blocks = {s: {k: [] for k in MODES} for s in risk.SCENARIOS}
    for day, group in offers.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples(index=False):
            for scenario, (delay, fee) in risk.SCENARIOS.items():
                for k, r in paths(t, p, row, delay, fee).items():
                    blocks[scenario][k].append(r)
    return {
        s: {
            k: pd.concat([offers[INFO], pd.DataFrame(records, index=offers.index)], axis=1)
            for k, records in group.items()
        }
        for s, group in blocks.items()
    }


def measure(a, rows, skips, dates, base):
    if rows.reason.eq("unresolved").any():
        raise ValueError("Unpriced position")
    done = risk.fills(rows)
    stats = pair.free_stats(rows, dates)
    stats.update(pair.detail(rows), **skips)
    stats["passing"] = len(a)
    stats["settlement_drawdown"] = m9_three.realized_drawdown(done)
    stats["exit_mix"] = done.last_reason.value_counts().to_dict()
    stats["peak_giveback"] = round(float((done.high - done.gross).sum()), 2)
    paired = stats["vs_runners"] = risk.paired(rows, base, a, dates)
    prior = risk.fills(base)
    same = a.loc[prior.index]
    if not paired["fixed_unresolved"]:
        paired["effects"] = breakdown(prior.net, same.net)
        paired["fixed_ci"] = risk.interval(
            risk.daily_pnl(same, dates) - risk.daily_pnl(prior, dates), dates
        )
        paired["fixed_peak_giveback"] = round(float((same.high - same.gross).sum()), 2)
    return stats


def study(root=Path("artifacts/model9"), tape=Path("data/m2")):
    src = "ladder.csv.gz"
    data = pd.read_csv(
        root / src,
        float_precision="round_trip",
        usecols=lambda k: k not in ("early_choice", "touch_choice", "fill_choice"),
    )
    selected = data[data.policy.eq("runners") & data.refit.eq(1)]
    reference = {
        s: selected[selected.scenario.eq(s)].reset_index(drop=True) for s in risk.SCENARIOS
    }
    ordinary = reference["normal"]
    fixed = INFO + ["pts", "stage", "est_gross", "train_n"]
    if (
        not ordinary[fixed].equals(reference["both"][fixed])
        or not ordinary.idx.is_monotonic_increasing
        or not ordinary.idx.is_unique
        or not ordinary.est_gross.gt(11.16).all()
        or not ordinary.date.isin(risk.CALENDAR).all()
    ):
        raise ValueError("Changed refit screen or ordering")
    paths_by_scenario = price(ordinary, tape)
    result = dict(
        contracts=3,
        passing=len(ordinary),
        sources={k: digest(root / k) for k in (src, "ladder.json")},
        protocol_sha256=hashlib.sha256(
            PLAN.read_text().partition("\n## Results")[0].rstrip().encode()
        ).hexdigest(),
        periods={},
    )
    old = json.loads((root / "ladder.json").read_bytes())["periods"]
    for stage, years in risk.STAGES.items():
        dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
        period = ordinary.date.isin(dates)
        if not period.equals(ordinary.stage.eq(stage)):
            raise ValueError("Period mismatch")
        out = result["periods"][stage] = {}
        for scenario, panels in paths_by_scenario.items():
            table = out[scenario] = {}
            for name, panel in panels.items():
                a = panel[period]
                rows, skip = pair.free_account(a)
                if name == "runners":
                    original = reference[scenario].loc[period]
                    pd.testing.assert_frame_equal(
                        a, original[a.columns], check_dtype=False, check_exact=True
                    )
                    if not rows.index.equals(original.index[(original.selected & 4) != 0]):
                        raise ValueError("Runner dispatch changed")
                    base = rows
                table[name] = measure(a, rows, skip, dates, base)
            prior = old[stage][scenario]["refit"]["runners"]
            for key in (
                "n",
                "net",
                "cost",
                "gross",
                "drawdown",
                "settlement_drawdown",
                "marked_drawdown",
                "annual",
                "counts",
            ):
                if table["runners"][key] != prior[key]:
                    raise ValueError(f"Changed original account: {key}")
    return result


if __name__ == "__main__":
    report = study()
    dump(Path("artifacts/model9/protect.json"), report)
    for stage, block in report["periods"].items():
        for scenario, methods in block.items():
            print(
                stage,
                scenario,
                [
                    (k, v["n"], v["net"], v["vs_runners"]["fixed_change"])
                    for k, v in methods.items()
                ],
            )
