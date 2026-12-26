"""Replay Model 7 or the Model 8 primary at four risk levels on the observed ES archive."""

import argparse
import json
from hashlib import file_digest
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import MAX_GAP, USD, read
from quant.m4_account import daily_pnl, fills, interval
from quant.m5_exits import TICK, _continuous, _last_move, end
from quant.m6_account import STAGES
from quant.m6c_engine import boundaries
from quant.m6c_verify import CALENDAR
from quant.m7_account import IDENTITY, PLANS, summary
from quant.m7_exit import BUFFER, HOLD, eligible
from quant.m7_learn import COST

POLICIES = {"original_refit": "linear", "adaptive_refit": "adaptive", "reaction": "reaction"}
SCENARIOS = {"normal": (6, 372), "both": (12, 622)}  # entry seconds, cents per MES
PROFILES = {
    "base": dict(contracts=1, stop_multiple=1, position_cap=120),
    "wide": dict(contracts=1, stop_multiple=1.5, position_cap=180),
    "double": dict(contracts=2, stop_multiple=1, position_cap=240),
    "wide_double": dict(contracts=2, stop_multiple=1.5, position_cap=360),
}
START, FLOOR, SESSION = 3_000_000, 2_000_000, 30_000  # cents
WIDTHS = (1, 1.5)
M7_DATES = ("2025-10-10", "2026-11-05")
PATH_FIELDS = (
    "entry_s entry stop target barrier_s reason exit_s exit gross low high intra_drawdown"
).split()


def sources(folder, *, current=False):
    names = (
        ("offers.csv.gz", "ledger.csv.gz", "summary.json")
        if current
        else ("offers.csv.gz", "exit-offers.csv.gz", "exit-ledger.csv.gz", "alternatives.json")
    )
    # The Model 8 study can run privately before its release manifest is built.
    path = folder / "sha256.json"
    manifest = json.loads(path.read_bytes()) if path.exists() or not current else None
    digests = {}
    for name in names:
        with (folder / name).open("rb") as f:
            digests[name] = file_digest(f, "sha256").hexdigest()
        if manifest is not None and digests[name] != manifest[name]:
            raise ValueError(f"Source file changed: {name}")
    offers = pd.read_csv(folder / names[0], float_precision="round_trip")
    ledger = pd.read_csv(folder / names[-2], float_precision="round_trip")
    expected = json.loads((folder / names[-1]).read_bytes())
    if (
        offers.duplicated(IDENTITY).any()
        or not offers.date.isin(CALENDAR).all()
        or not offers.plan.isin(PLANS).all()
        or (offers.trigger < offers.s).any()
        or not np.array_equal(offers.window, boundaries(offers.trigger.to_numpy()))
        or not offers.pts.between(6, 20).all()
        or (offers.pts % TICK != 0).any()
    ):
        raise ValueError("Invalid offer clock or width")
    if current:
        if expected["primary"] != "reaction" or [d["date"] for d in expected["days"]] != CALENDAR:
            raise ValueError("Unexpected Model 8 primary or calendar")
        expected = expected["periods"]
        ledger["max_minutes"] = HOLD // 60
    else:
        extra = pd.read_csv(folder / names[1], float_precision="round_trip")
        if not offers[IDENTITY].equals(extra[IDENTITY]):
            raise ValueError("Misaligned offers")
        offers[["adaptive", "adaptive_limit"]] = extra[["adaptive", "adaptive_limit"]]
    return offers, ledger, expected, digests


def signals(offers, policy):
    """Select and order by the original scores. Higher costs do not change the screen."""
    name = POLICIES[policy]
    score = offers[name].abs() - COST
    threshold = offers[name + "_limit"]
    if not np.isfinite(score + threshold).all() or (threshold < 0).any():
        raise ValueError("Invalid forecast")
    a = offers.loc[score > threshold, IDENTITY + ["window", "pts"]].copy()
    a["score"] = score.loc[a.index]
    a["threshold"] = threshold.loc[a.index]
    a["side"] = np.sign(offers.loc[a.index, name]).astype(int)
    a["order"] = a.plan.map(PLANS.index)
    quick = (name == "adaptive") & a.plan.isin(["sweep", "reject"])
    runner = (name == "adaptive") & ~quick
    a.loc[quick, "pts"] = np.ceil(2 * a.loc[quick, "pts"]) * TICK
    a["target_pts"] = np.where(runner, np.inf, a.pts)
    a["max_minutes"] = np.where(quick, 10, 90)
    return a.sort_values(
        ["date", "trigger", "score", "s", "order"],
        ascending=[True, True, False, True, True],
        ignore_index=True,
    )


def paths(t, p, row, delay):
    """Price both widths for one side, preserving the M7 interruption and latency rules."""
    day, s, side = row.date, row.trigger, row.side
    i = t.searchsorted(s)
    if i == len(t) or t[i] != s or not eligible(day, s):
        raise ValueError("No eligible mark at trigger")
    limit = end(day, s)
    latest = min(limit - BUFFER, s + delay + MAX_GAP - 1 + HOLD)
    upper = min(t.searchsorted(latest) + 1, t.searchsorted(limit))
    cut, gap = _continuous(t, p, i, upper, _last_move(day, t, p, i), limit)
    e = t.searchsorted(s + delay)
    if e >= cut:
        return [dict(reason="cancel", exit_s=limit if gap is None else t[gap], gross=0)] * 2

    due = min(t[e] + row.max_minutes * 60, limit - BUFFER)
    timeout = t.searchsorted(due)
    move = side * (p[e + 1 : min(cut, timeout)] - p[e])
    target_hit = move >= row.target_pts

    def exit_at(width):
        k, reason, barrier = timeout, "time", None
        hit = target_hit | (move <= -width)
        if hit.any():
            j = hit.argmax()
            barrier = t[e + 1 + j]
            ready = barrier + delay // 2
            if ready <= due:
                k = t.searchsorted(ready)
                reason = "target" if target_hit[j] else "stop"
        if k >= cut:
            k = gap
            reason = "unresolved" if k is None else "gap"
        result = dict(
            entry_s=t[e],
            entry=p[e],
            stop=p[e] - side * width,
            target=p[e] + side * row.target_pts if np.isfinite(row.target_pts) else None,
            barrier_s=barrier,
            reason=reason,
            exit_s=limit if k is None else t[k],
            exit=None if k is None else p[k],
            gross=None,
        )
        if k is not None:
            marks = side * (p[e : k + 1] - p[e]) * USD
            result.update(
                gross=marks[-1],
                low=marks.min(),
                high=marks.max(),
                intra_drawdown=(np.maximum.accumulate(marks) - marks).max(),
            )
        return result

    return [exit_at(np.ceil(row.pts * factor / TICK) * TICK) for factor in WIDTHS]


def price(candidates, tape):
    """Reuse each path at one and two contracts. Size has no assumed impact on fills."""
    if not candidates.date.is_monotonic_increasing:
        raise ValueError("Unordered sessions")
    results = {(name, factor): [] for name in SCENARIOS for factor in WIDTHS}
    for day, group in candidates.groupby("date", sort=False):
        raw = read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples(index=False):
            for name, (delay, _) in SCENARIOS.items():
                for factor, path in zip(WIDTHS, paths(t, p, row, delay), strict=True):
                    results[name, factor].append(path)
    return {
        k: pd.DataFrame(rows, index=candidates.index, columns=PATH_FIELDS)
        for k, rows in results.items()
    }


def outcomes(candidates, priced, profile, fee):
    if not candidates.index.equals(priced.index):
        raise ValueError("Misaligned paths")
    a = pd.concat([candidates, priced], axis=1)
    n = profile["contracts"]
    a["pts"] = np.ceil(a.pts * profile["stop_multiple"] / TICK) * TICK
    filled = a.reason.ne("cancel")
    if not (a.loc[filled, "entry"] - a.loc[filled, "stop"]).abs().eq(a.loc[filled, "pts"]).all():
        raise ValueError("Stop and reserved risk differ")
    a["risk"] = (a.pts * USD * 100 + fee) * n / 100
    for key in ("gross", "low", "high", "intra_drawdown"):
        a[key] *= n
    a["cost"] = np.where(a.reason.isin(["cancel", "unresolved"]), 0, fee * n / 100)
    a["net"] = (a.gross - a.cost).round(2)
    return a


def account(a, position_cap):
    """Choose the first feasible offer in each window, reading its outcome only after selection."""
    if (
        not a.index.is_unique
        or not pd.MultiIndex.from_frame(a[["date", "trigger"]]).is_monotonic_increasing
    ):
        raise ValueError("Duplicate index or nonchronological account")
    ready = daily = skips = suspended = 0
    cash, day = START, None
    chosen, blocked = [], set()
    for row in a.itertuples():
        if day != row.date:
            day, used = row.date, set()
            ready = daily = 0
        if row.window in used or row.s < ready:
            continue
        if cash < FLOOR:
            suspended += 1
            continue
        if round(100 * row.risk) > min(100 * position_cap, SESSION + daily):
            blocked.add(day)
            skips += 1
            continue
        chosen.append(row.Index)
        if not row.trigger < row.exit_s <= 82800:
            raise ValueError("Invalid execution time")
        if row.reason in ("cancel", "unresolved"):
            ready = 82800
            continue
        if row.reason not in ("time", "target", "stop", "gap"):
            raise ValueError("Unknown execution")
        used.add(row.window)
        net = round(row.net * 100)
        daily += net
        cash += net
        ready = 82800 if row.reason == "gap" else row.exit_s + 300
    rows = a.loc[chosen].copy()
    rows["balance"] = (START / 100 + rows.net.fillna(0).cumsum()).round(2)
    if round(rows.net.sum() * 100) != cash - START or rows.duplicated(["date", "window"]).any():
        raise ValueError("Risk account did not reconcile")
    return rows, dict(
        risk_skips=skips,
        risk_skip_days=len(blocked),
        suspended=cash < FLOOR,
        suspended_skips=suspended,
    )


def risk_stats(rows, dates, cap):
    r = fills(rows)
    result = summary(rows, dates)
    daily = pd.Series(daily_pnl(rows, dates), index=dates).round(2)
    best = daily.nlargest(2)
    net, drawdown = result["net"], result["drawdown"]
    risk = round(float(r.risk.sum()), 2)
    result.update(
        worst_day=float(daily.min()),
        worst_day_date=daily.idxmin(),
        worst_trade=float(r.net.min()) if len(r) else None,
        worst_trade_date=r.loc[r.net.idxmin(), "date"] if len(r) else None,
        unresolved_dates=rows.loc[rows.reason == "unresolved", "date"].tolist(),
        risk_overruns=int((r.net < -r.risk).sum()),
        cap_breaches=int((r.net < -cap).sum()),
        session_breaches=int((daily < -SESSION / 100).sum()),
        planned_risk=risk,
        net_per_risk=net / risk if risk else None,
        net_over_drawdown=net / drawdown if drawdown else None,
        best_two=best.to_dict(),
        net_without_best_two=round(net - float(best.sum()), 2),
        net_without_m7_dates=round(net - float(daily.reindex(M7_DATES, fill_value=0).sum()), 2),
    )
    if len(r):
        # Include round-trip fees from entry. Interruption exits count at the observed return.
        prior = r.net.cumsum() - r.net - r.cost
        prior_peak = np.maximum.accumulate(np.r_[0, (prior + r.high).to_numpy()[:-1]])
        draw = np.maximum(prior_peak - (prior + r.low), r.intra_drawdown)
        day_low = (r.groupby("date").net.cumsum() - r.net - r.cost + r.low).round(2)
        result.update(
            marked_drawdown=round(float(draw.max()), 2),
            marked_session_breaches=int(r.loc[day_low < -SESSION / 100, "date"].nunique()),
            worst_marked_day=float(day_low.min()),
        )
        if result["marked_drawdown"] < drawdown:
            raise ValueError("Marked drawdown excludes an actual exit")
    else:
        result.update(marked_drawdown=0.0, marked_session_breaches=0, worst_marked_day=None)
    return result


def paired(rows, base, all_paths, dates):
    """Decompose the change using every completed base entry, irrespective of feasibility."""
    current, reference = fills(rows), fills(base)
    fixed = all_paths.loc[reference.index]
    keys = IDENTITY + ["side", "entry_s", "entry"]
    if not reference[keys].equals(fixed[keys]):
        raise ValueError("Changed fixed entry or direction")
    delta = daily_pnl(rows, dates) - daily_pnl(base, dates)
    lost = reference.index.difference(current.index)
    new = current.index.difference(reference.index)
    result = dict(
        change=round(float(delta.sum()), 2),
        paired_ci=interval(delta, dates),
        lost_entries=len(lost),
        new_entries=len(new),
        fixed_unresolved=int(fixed.net.isna().sum()),
    )
    if result["fixed_unresolved"] or rows.reason.eq("unresolved").any():
        return dict(result, fixed_change=None, fixed_net=None, availability_change=None)
    change = fixed.net - reference.net
    lost_net = float(fixed.loc[lost].net.sum())
    new_net = float(current.loc[new].net.sum())
    result.update(
        fixed_net=round(float(fixed.net.sum()), 2),
        fixed_change=round(float(change.sum()), 2),
        fixed_improved=int((change > 0).sum()),
        fixed_worse=int((change < 0).sum()),
        lost_entries_net=round(lost_net, 2),
        new_entries_net=round(new_net, 2),
        availability_change=round(new_net - lost_net, 2),
    )
    if round(result["fixed_change"] + result["availability_change"], 2) != result["change"]:
        raise ValueError("Paired changes do not reconcile")
    return result


def verify_control(rows, stats, ledger, expected):
    cols = (
        IDENTITY
        + (
            "window side score threshold pts max_minutes entry_s entry barrier_s stop target exit_s "
            "exit reason risk gross cost net balance"
        ).split()
    )
    pd.testing.assert_frame_equal(
        rows[cols].reset_index(drop=True),
        ledger[cols].reset_index(drop=True),
        check_dtype=False,
        check_exact=True,
    )
    for k in ("n", "net", "gross", "cost", "drawdown", "annual", "unresolved", "counts"):
        if stats[k] != expected[k]:
            raise ValueError(f"Reference mismatch for {k}")


def study(folder, tape, *, current=False):
    offers, ledger, expected, digests = sources(folder, current=current)
    periods = {key: {} for key in STAGES}
    result = dict(
        profiles=PROFILES,
        sources=digests,
        offers=len(offers),
        scored_in={},
        start=START / 100,
        session_limit=SESSION / 100,
        floor=FLOOR / 100,
        periods=periods,
    )
    for policy in ("reaction",) if current else ("original_refit", "adaptive_refit"):
        pool = signals(offers, policy)
        result["scored_in"][policy] = len(pool)
        priced = price(pool, tape)
        for stage, years in STAGES.items():
            dates = [d for d in CALENDAR if int(d[:4]) in years]
            candidates = pool[pool.date.isin(dates)]
            reference = ledger[(ledger.policy == policy) & ledger.date.isin(dates)]
            table = periods[stage][policy] = {name: {} for name in PROFILES}
            for scenario, (_, fee) in SCENARIOS.items():
                for name, profile in PROFILES.items():
                    paths_here = priced[scenario, profile["stop_multiple"]].loc[candidates.index]
                    a = outcomes(candidates, paths_here, profile, fee)
                    rows, blocks = account(a, profile["position_cap"])
                    stats = risk_stats(rows, dates, profile["position_cap"])
                    if name == "base":
                        base = rows
                        verify_control(
                            rows,
                            stats,
                            reference[reference.scenario == scenario],
                            expected[stage][policy][scenario],
                        )
                    stats.update(blocks, **paired(rows, base, a, dates))
                    stats["lost_active_days"] = len(set(fills(base).date) - set(fills(rows).date))
                    table[name][scenario] = stats
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--model7", type=Path)
    source.add_argument("--model8", type=Path)
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    current = args.model8 is not None
    folder = args.model8 or args.model7 or Path("artifacts/model7")
    report = study(folder, args.tape, current=current)
    output = args.output or Path("artifacts/model8") / (
        "current-risk.json" if current else "risk.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
