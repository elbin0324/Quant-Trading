"""Two whole MES per position. Compare taking both, neither or one at a half-B target."""

import argparse
import hashlib
import json
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_exit as exits
from quant.m4_account import stats as account_stats
from quant.m5_exits import _continuous, _last_move, end
from tools import m8_risk as risk
from tools.m9_bridge import POLICY, PROFILE, align, breakdown, load_context, usd

METHODS = ("runners", "targets", "split", "tighten")
CAP = 240
PROTOCOL = Path(__file__).resolve().parents[1] / "docs/m9-partial.md"


def lock_points(fee):
    return risk.TICK * ceil(fee / (100 * risk.USD * risk.TICK))


def tighten(t, p, row, first, runner, delay, fee):
    """Use only a completed target fill to arm. Keep any stop already submitted."""
    now, pending = first["exit_s"], runner["barrier_s"]
    if (
        first["reason"] != "target"
        or now >= runner["exit_s"]
        or (pending is not None and pending <= now)
    ):
        return runner
    limit = end(row.date, row.trigger)
    due = min(runner["entry_s"] + exits.HOLD, limit - exits.BUFFER)
    i, j, k = t.searchsorted([row.trigger, now, due])
    upper = min(k + 1, t.searchsorted(limit))
    cut, _ = _continuous(t, p, i, upper, _last_move(row.date, t, p, i), limit)
    marks = (p[j : min(cut, k)] - runner["entry"]) * row.side
    crossed = np.flatnonzero(marks <= lock_points(fee))
    if not len(crossed):
        return runner
    trigger = int(t[j + crossed[0]])
    ready = trigger + delay // 2
    fill = t.searchsorted(ready)
    # An earlier deadline or interruption determines the same fill as the runner.
    if ready > due or fill >= cut:
        return runner
    if t[fill] > runner["exit_s"]:
        raise ValueError("Tightening delayed an existing exit")
    return dict(
        runner,
        reason="lock",
        barrier_s=trigger,
        exit_s=int(t[fill]),
        exit=float(p[fill]),
        gross=(p[fill] - runner["entry"]) * row.side * risk.USD,
    )


def combine(t, p, row, first, second, width, fee):
    """Stop marking each leg when it trades. All orders share a single entry."""
    if (
        any(first[k] != second[k] for k in ("entry_s", "entry"))
        or first["exit_s"] > second["exit_s"]
    ):
        raise ValueError("Misaligned exit legs")
    reason = second["reason"]
    event = dict(
        entry_s=first["entry_s"],
        entry=first["entry"],
        first_s=first["exit_s"],
        first_reason=first["reason"],
        exit_s=second["exit_s"],
        reason="stop" if reason == "lock" else reason,
        last_reason=reason,
        risk=2 * (width * risk.USD * 100 + fee) / 100,
        pts=width,
    )
    if reason in ("cancel", "unresolved"):
        value = 0 if reason == "cancel" else None
        return dict(event, cost=0, gross=value, net=value)
    e, a, b = t.searchsorted([first["entry_s"], first["exit_s"], second["exit_s"]])
    leg = (p[e : b + 1] - first["entry"]) * row.side * risk.USD
    if leg[a - e] != first["gross"] or leg[-1] != second["gross"]:
        raise ValueError("Exit does not match tape")
    marks = leg.copy()
    marks[: a - e] *= 2
    marks[a - e :] += first["gross"]
    return dict(
        event,
        cost=2 * fee / 100,
        net=usd(marks[-1] - 2 * fee / 100),
        gross=marks[-1],
        first_net=usd(first["gross"] - fee / 100),
        last_net=usd(second["gross"] - fee / 100),
        low=marks.min(),
        high=marks.max(),
        intra_drawdown=(np.maximum.accumulate(marks) - marks).max(),
    )


def paths(t, p, row, delay, fee, width):
    plans = exits.replay(t, p, row, delay)
    a, b = plans["scalp"], plans["runner"]
    if width != a["stop_pts"] or width != b["stop_pts"]:
        raise ValueError("Initial stop changed after the decision")
    c = tighten(t, p, row, a, b, delay, fee)
    legs = {"runners": (b, b), "targets": (a, a), "split": (a, b), "tighten": (a, c)}
    out = {key: combine(t, p, row, x, y, width, fee) for key, (x, y) in legs.items()}
    if b["reason"] != "unresolved":
        if 2 * out["split"]["gross"] != out["targets"]["gross"] + out["runners"]["gross"]:
            raise ValueError("A split must average the two simultaneous-exit controls")
    out["original"] = {name: plans["base"][name] for name in risk.PATH_FIELDS}
    return out


def price(pool, tape):
    if not pool.date.is_monotonic_increasing:
        raise ValueError("Signals out of order")
    result = {(s, k): [] for s in risk.SCENARIOS for k in (*METHODS, "original")}
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples(index=False):
            j = t.searchsorted(row.trigger, side="right")
            width = exits.plans(t[:j], p[:j], row)["runner"]["stop_pts"]
            for scenario, (delay, fee) in risk.SCENARIOS.items():
                for name, path in paths(t, p, row, delay, fee, width).items():
                    result[scenario, name].append(path)
    return {k: pd.DataFrame(rows, index=pool.index) for k, rows in result.items()}


def realized_drawdown(rows):
    """Realize simultaneous exits together and partial fills at their separate prices."""
    changes = []
    for row in rows.itertuples():
        if row.first_s == row.exit_s:
            changes.append(round(row.net * 100))
        else:
            changes.extend((round(row.first_net * 100), round(row.last_net * 100)))
    path = np.cumsum([0, *changes])
    if path[-1] != round(100 * rows.net.sum()):
        raise ValueError("Leg settlements do not reconcile")
    return float((np.maximum.accumulate(path) - path).max() / 100)


def detail(rows):
    filled = risk.fills(rows)
    lock = filled.last_reason.eq("lock")
    return dict(
        n=len(filled),
        gross=usd(filled.gross.sum()),
        cost=usd(filled.cost.sum()),
        net=usd(filled.net.sum()),
        partial=int((filled.first_s < filled.exit_s).sum()),
        first=filled.first_reason.value_counts().to_dict(),
        last=filled.last_reason.value_counts().to_dict(),
        lock_losses=int((lock & (filled.last_net < 0)).sum()),
        risk_overruns=int((filled.net < -filled.risk).sum()),
        overrun_usd=usd((-filled.net - filled.risk).clip(lower=0).sum()),
    )


def free_signals(offers, context):
    a = align(offers.assign(reaction_limit=0.0), context)
    if not (a.reaction.abs() > 3.72).all() or len(a) != (offers.reaction.abs() > 3.72).sum():
        raise ValueError("Expected every gross forecast above ordinary cost")
    return a.sort_values(
        ["date", "trigger", "score", "s", "plan"],
        ascending=[True, True, False, True, True],
        ignore_index=True,
    )


def free_account(a):
    """Release at the final exit itself. The next reaction can use the same contact."""
    if (
        not a.index.is_unique
        or not pd.MultiIndex.from_frame(a[["date", "trigger"]]).is_monotonic_increasing
    ):
        raise ValueError("Misordered account")
    chosen, blocked, cash, day = [], set(), risk.START, None
    skips = suspended = 0
    for row in a.itertuples():
        if row.date != day:
            day, daily, ready = row.date, 0, 0
        if row.trigger < ready:
            continue
        if cash < risk.FLOOR:
            suspended += 1
            continue
        if round(row.risk * 100) > min(100 * CAP, risk.SESSION + daily):
            blocked.add(day)
            skips += 1
            continue
        chosen.append(row.Index)
        if not row.trigger < row.exit_s <= 82800:
            raise ValueError("Invalid release clock")
        if row.reason in ("cancel", "unresolved"):
            ready = 82800
            continue
        daily += round(row.net * 100)
        cash += round(row.net * 100)
        ready = 82800 if row.reason == "gap" else row.exit_s
    rows = a.loc[chosen].copy()
    if round(rows.net.sum() * 100) != cash - risk.START:
        raise ValueError("Unreconciled cash")
    return rows, dict(
        risk_skips=skips,
        risk_skip_days=len(blocked),
        suspended=cash < risk.FLOOR,
        suspended_skips=suspended,
    )


def free_stats(rows, dates):
    result = account_stats(rows, dates)
    done = risk.fills(rows)
    counts = done.groupby("date").size().reindex(dates, fill_value=0)
    daily = risk.daily_pnl(rows, dates).round(2)
    prior = done.net.cumsum() - done.net - done.cost
    peak = np.maximum.accumulate(np.r_[0, (prior + done.high).to_numpy()[:-1]])
    draw = np.maximum(peak - (prior + done.low), done.intra_drawdown)
    day_low = (done.groupby("date").net.cumsum() - done.net - done.cost + done.low).round(2)
    result.update(
        counts=np.bincount(counts).tolist(),
        max_per_day=int(counts.max()),
        coverage=float((counts > 0).mean()),
        worst_trade=usd(done.net.min()) if len(done) else None,
        marked_drawdown=usd(draw.max()) if len(done) else 0,
        marked_session_breaches=int(done.loc[day_low < -risk.SESSION / 100, "date"].nunique()),
        cap_breaches=int((done.net < -CAP).sum()),
        session_breaches=int((daily < -risk.SESSION / 100).sum()),
        net_without_best_two=usd(daily.sum() - np.sort(daily)[-2:].sum()),
        annual={},
    )
    if len(done):
        fields = "date s trigger plan side entry_s entry first_s first_reason exit_s last_reason risk net".split()
        result["worst_position"] = done.loc[done.net.idxmin(), fields].to_dict()
    for year, group in counts.groupby(counts.index.str[:4]):
        result["annual"][year] = dict(
            trades=int(group.sum()),
            frequency=float(group.mean()),
            coverage=float((group > 0).mean()),
            net=usd(done.loc[done.date.str.startswith(year), "net"].sum()),
        )
    return result


def compare(candidates, priced, scenario, fee, dates, ledger, expected, unrestricted=False):
    def path(key):
        return priced[scenario, key].loc[candidates.index]

    field = "runner_entries" if unrestricted else "original_entries"
    if not unrestricted:
        source = risk.outcomes(candidates, path("original"), PROFILE, fee)
        original, _ = risk.account(source, PROFILE["position_cap"])
        risk.verify_control(original, risk.summary(original, dates), ledger, expected)
        ref = risk.fills(original)
    accounts, fixed, report = {}, {}, {}
    for name in METHODS:
        a = pd.concat([candidates.drop(columns=["pts", "target_pts"]), path(name)], axis=1)
        rows, skips = free_account(a) if unrestricted else risk.account(a, CAP)
        if unrestricted and name == "runners":
            ref = risk.fills(rows)
        same = a.loc[ref.index]
        if rows.reason.eq("unresolved").any() or same.reason.isin(["cancel", "unresolved"]).any():
            raise ValueError("Cannot report a two-contract comparison with an unpriced leg")
        if not same[["entry_s", "entry", "side"]].equals(ref[["entry_s", "entry", "side"]]):
            raise ValueError("Changed original entry")
        accounts[name], fixed[name] = rows, same
        stats = free_stats(rows, dates) if unrestricted else risk.risk_stats(rows, dates, CAP)
        stats.update(detail(rows), **skips)
        stats["settlement_drawdown"] = realized_drawdown(risk.fills(rows))
        stats[field] = detail(same)
        stats["vs_runners"] = risk.paired(rows, accounts["runners"], a, dates)
        if name == "tighten":
            stats["vs_split"] = risk.paired(rows, accounts["split"], a, dates)
            stats[field]["vs_split"] = breakdown(fixed["split"].net, same.net)
        report[name] = stats
    return report


def study(folder, private, tape, unrestricted=False):
    text = PROTOCOL.read_text().partition("\n## Replay results")[0].rstrip()
    if not unrestricted:
        text = text.partition("\n## No frequency limits")[0].rstrip()
    offers, ledger, expected, digests = risk.sources(folder, current=True)
    pool = (free_signals if unrestricted else align)(offers, load_context(private))
    priced = price(pool, tape)
    result = dict(
        protocol_sha256=hashlib.sha256(text.encode()).hexdigest(),
        unrestricted=unrestricted,
        sources=digests,
        passing=len(pool),
        contracts=2,
        position_cap=CAP,
        session_limit=risk.SESSION / 100,
        periods={},
    )
    for stage, years in risk.STAGES.items():
        dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
        candidates = pool[pool.date.isin(dates)]
        result["periods"][stage] = {}
        for scenario, (_, fee) in risk.SCENARIOS.items():
            prior = ledger[
                ledger.date.isin(dates) & ledger.scenario.eq(scenario) & ledger.policy.eq(POLICY)
            ]
            result["periods"][stage][scenario] = compare(
                candidates,
                priced,
                scenario,
                fee,
                dates,
                prior,
                expected[stage][POLICY][scenario],
                unrestricted,
            )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model8", type=Path, default=Path("artifacts/model8"))
    cli.add_argument("--private", type=Path, default=Path("artifacts/m8_private"))
    cli.add_argument("--tape", type=Path, default=Path("data/m2"))
    cli.add_argument("--open", action="store_true", help="Remove participation restrictions")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    report = study(args.model8, args.private, args.tape, args.open)
    args.output = args.output or Path("artifacts/model9") / (
        "partial-open.json" if args.open else "partial.json"
    )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
