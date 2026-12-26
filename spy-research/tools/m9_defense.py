"""One decision halfway to a two-contract stop. Compare matched and rerouted runner exits."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_exit as exits
from quant.m5_exits import _continuous, _last_move, end
from quant.m5_panel import dump
from tools import m8_risk as risk
from tools import m9_partial as partial
from tools.m9_bridge import breakdown, load_context, paired_daily, usd

METHODS = ("runners", "one", "both", "adaptive")
PROTOCOL = Path(__file__).resolve().parents[1] / "docs/m9-defense.md"
RIDGE = 0.20
TICK_USD = risk.TICK * risk.USD


def checkpoint(t, p, row, runner, delay):
    """First half-stop loss before the ordinary stop. Return its index and one early leg."""
    if delay not in (6, 12):
        raise ValueError("Unknown delay")
    if runner["entry_s"] is None:
        return None, runner
    limit = end(row.date, row.trigger)
    due = min(runner["entry_s"] + exits.HOLD, limit - exits.BUFFER)
    i, e, k = t.searchsorted([row.trigger, runner["entry_s"], due])
    upper = min(k + 1, t.searchsorted(limit))
    cut, _ = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    loss = row.side * (runner["entry"] - p[e : min(cut, k)])
    hits = np.flatnonzero(loss >= runner["stop_pts"] / 2)
    if not len(hits) or loss[hits[0]] >= runner["stop_pts"]:
        return None, runner
    j = int(e + hits[0])
    now = int(t[j])
    if runner["barrier_s"] is not None and runner["barrier_s"] <= now:
        raise ValueError("Original stop already pending")
    ready = now + delay // 2
    fill = int(t.searchsorted(ready))
    if ready > due or fill >= cut:
        # A deadline or interruption beats the new order and also beats
        # any later stop. Never synthesize a fill at the checkpoint mark.
        return j, dict(runner, barrier_s=now)
    if t[fill] > runner["exit_s"]:
        raise ValueError("Closing early delayed a fill")
    marks = row.side * (p[e : fill + 1] - runner["entry"]) * risk.USD
    return j, dict(
        runner,
        reason="reduce",
        barrier_s=now,
        exit_s=int(t[fill]),
        exit=float(p[fill]),
        gross=float(marks[-1]),
        low=float(marks.min()),
        high=float(marks.max()),
        intra_drawdown=float((np.maximum.accumulate(marks) - marks).max()),
    )


def fit_predict(x, meta):
    """Expanding prior calendar years only. Ordinary labels only, equal weight per date."""
    if not x.index.equals(meta.index) or not x.columns.is_unique or not x.index.is_unique:
        raise ValueError("Checkpoint alignment")
    values = x.to_numpy(float)
    if not np.isfinite(values).all() or not meta.scenario.isin(risk.SCENARIOS).all():
        raise ValueError("Invalid features or scenario")
    score = pd.Series(0.0, index=x.index)
    fits = {}
    for year, block in meta.groupby(meta.date.str[:4]):
        train = meta.loc[(meta.date < year) & meta.scenario.eq("normal") & meta.delta.notna()]
        days = train.date.nunique()
        fit = fits[year] = dict(
            n=len(train), days=days, cold=days < 20, latest=train.date.max() if days else None
        )
        if days < 20:
            continue
        w = 1 / (days * train.groupby("date").date.transform("size").to_numpy(float))
        a = x.loc[train.index].to_numpy(float)
        center = w @ a
        scale = np.sqrt(w @ ((a - center) ** 2))
        scale[scale < 1e-8] = 1.0

        def design(index):
            z = (x.loc[index].to_numpy(float) - center) / scale
            return np.column_stack((np.ones(len(index)), np.clip(z, -4, 4)))

        z = design(train.index)
        penalty = RIDGE * np.eye(z.shape[1])
        penalty[0, 0] = 0
        y = train.delta.to_numpy() / (risk.USD * train.width.to_numpy())
        beta = np.linalg.solve(z.T @ (w[:, None] * z) + penalty, z.T @ (w * y))
        scores = (design(block.index) @ beta) * risk.USD * block.width.to_numpy()
        score.loc[block.index] = scores
        fit.update(center=center.tolist(), scale=scale.tolist(), beta=beta.tolist())
    if not np.isfinite(score).all():
        raise ValueError("Invalid score")
    return score, fits


def close_count(score):
    """An improvement above one tick justifies closing the second contract too."""
    return (score > 0).astype(int) + (score > TICK_USD).astype(int)


def price(pool, tape):
    from quant.m9_state import features

    legs = {(s, k): [] for s in risk.SCENARIOS for k in METHODS[:3]}
    examples, obs = [], []
    if not pool.index.equals(pd.RangeIndex(len(pool))) or not pool.date.is_monotonic_increasing:
        raise ValueError("Signal order")
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples():
            k = int(t.searchsorted(row.trigger, side="right"))
            width = exits.plans(t[:k], p[:k], row)["runner"]["stop_pts"]
            for scenario, (delay, fee) in risk.SCENARIOS.items():
                runner = exits.replay(t, p, row, delay)["runner"]
                if runner["stop_pts"] != width:
                    raise ValueError("Revised initial stop")
                j, early = checkpoint(t, p, row, runner, delay)
                if j is not None:
                    now = int(t[j])
                    # Remove the entire future before constructing market predictors.
                    obs.append(features(raw[: j + 1], row, runner["entry_s"], now, width))
                    delta = None
                    if scenario == "normal" and runner["gross"] is not None:
                        delta = early["gross"] - runner["gross"]
                    examples.append(
                        dict(
                            idx=row.Index,
                            date=day,
                            scenario=scenario,
                            now=now,
                            width=width,
                            delta=delta,
                        )
                    )
                base = partial.combine(t, p, row, runner, runner, width, fee)
                one = both = base
                if j is not None:
                    one = partial.combine(t, p, row, early, runner, width, fee)
                    both = partial.combine(t, p, row, early, early, width, fee)
                    if (
                        base["gross"] is not None
                        and 2 * one["gross"] != base["gross"] + both["gross"]
                    ):
                        raise ValueError("Split arithmetic")
                for name, path in zip(METHODS[:3], (base, one, both), strict=True):
                    legs[scenario, name].append(path)
    meta, x = pd.DataFrame(examples), pd.DataFrame(obs)
    meta["forecast"], fits = fit_predict(x, meta)
    meta["chosen"] = close_count(meta.forecast)
    for year, block in meta.groupby(meta.date.str[:4]):
        fits[year]["checkpoints"] = {
            s: dict(n=len(v), days=v.date.nunique(), first=v.date.min(), last=v.date.max())
            for s, v in block.groupby("scenario")
        }
    tables = {key: pd.DataFrame(v, index=pool.index) for key, v in legs.items()}
    for scenario in risk.SCENARIOS:
        checkpoints = meta[meta.scenario == scenario].set_index("idx")
        base = tables[scenario, "runners"]
        adaptive = base.copy()
        for j, name in enumerate(METHODS[1:3], 1):
            idx = checkpoints.index[checkpoints.chosen == j]
            adaptive.loc[idx] = tables[scenario, name].loc[idx]
        tables[scenario, "adaptive"] = adaptive
        for count, name in enumerate(METHODS):
            b = tables[scenario, name]
            b["decision_s"] = checkpoints.now
            b["forecast"] = checkpoints.forecast
            b["closed"] = 0
            b.loc[checkpoints.index, "closed"] = checkpoints.chosen if name == "adaptive" else count
    return tables, fits, list(x.columns)


def actions(a):
    take = risk.fills(a)
    decisions = take[take.decision_s.notna()]
    return dict(
        checkpoints=len(decisions),
        days=decisions.date.nunique(),
        counts=np.bincount(decisions.closed.to_numpy(int), minlength=3).tolist(),
        predicted_change=usd((decisions.forecast * decisions.closed).sum()),
        reduced=int((decisions.first_reason == "reduce").sum()),
    )


def compare(pool, paths, scenario, dates):
    report = {}
    for name in METHODS:
        path = paths[scenario, name].loc[pool.index]
        a = pd.concat([pool.drop(columns=["pts", "target_pts"]), path], axis=1)
        rows, skips = partial.free_account(a)
        completed = risk.fills(rows)
        if name == "runners":
            baseline = rows
            ref = completed
        same = a.loc[ref.index]
        if rows.reason.eq("unresolved").any() or same.reason.isin(["cancel", "unresolved"]).any():
            raise ValueError("Unpriced exposure in comparison")
        stats = partial.free_stats(rows, dates)
        stats.update(partial.detail(rows), **skips)
        stats["settlement_drawdown"] = partial.realized_drawdown(completed)
        stats["actions"] = actions(rows)
        stats["annual_actions"] = {
            y: actions(b) for y, b in completed.groupby(completed.date.str[:4])
        }
        stats["runner_entries"] = dict(
            **partial.detail(same),
            actions=actions(same),
            change=breakdown(ref.net, same.net),
            paired_ci=paired_daily(same, ref, dates)["paired_ci"],
        )
        stats["vs_runners"] = risk.paired(rows, baseline, a, dates)
        report[name] = stats
    return report


def study(folder, private, tape, reference):
    text = PROTOCOL.read_text().partition("\n## Replay results")[0].rstrip()
    offers, _, _, digests = risk.sources(folder, current=True)
    pool = partial.free_signals(offers, load_context(private))
    original = json.loads(reference.read_text())
    if (
        not original["unrestricted"]
        or len(pool) != original["passing"]
        or original["sources"] != digests
    ):
        raise ValueError("Unexpected runner baseline")
    priced, fits, fields = price(pool, tape)
    result = dict(
        protocol_sha256=hashlib.sha256(text.encode()).hexdigest(),
        sources=digests,
        contracts=2,
        passing=len(pool),
        periods={},
        fits=fits,
        fields=fields,
        position_cap=partial.CAP,
        session_limit=risk.SESSION / 100,
    )
    for stage, years in risk.STAGES.items():
        dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
        candidates = pool[pool.date.isin(dates)]
        result["periods"][stage] = {}
        for scenario in risk.SCENARIOS:
            report = compare(candidates, priced, scenario, dates)
            old = original["periods"][stage][scenario]["runners"]
            for key, v in old.items():
                if key != "runner_entries" and report["runners"][key] != v:
                    raise ValueError(f"Runner mismatch on {key}")
            result["periods"][stage][scenario] = report
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model8", type=Path, default=Path("artifacts/model8"))
    parser.add_argument("--private", type=Path, default=Path("artifacts/m8_private"))
    parser.add_argument("--tape", type=Path, default=Path("data/m2"))
    parser.add_argument(
        "--reference", type=Path, default=Path("artifacts/model9/partial-open.json")
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/model9/defense.json"))
    args = parser.parse_args()
    dump(args.output, study(args.model8, args.private, args.tape, args.reference))
