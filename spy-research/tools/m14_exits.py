"""Compare exit rules, execution costs, and independently funded MES accounts."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m14_account as account
from quant import m14_execution as adaptive
from quant.m2_sim import USD
from quant.m4_account import daily_pnl, fills, interval
from quant.m5_exits import end
from quant.m5_panel import dump
from quant.m12_account import ID, SCENARIOS
from quant.m13_execution import HOLD
from tools.m13_exits import _comparison, _match, _net, _period

OUT = Path("artifacts/model14")
DATA = Path("data/m2")


def _risk(book):
    """Planned risk includes the same fee as realized net. Compare in cents."""
    a = fills(book).copy()
    loss = (-a.net - a.risk).round(2)
    delay = [
        int(r.exit_s - min(r.trigger + HOLD, end(r.date, r.trigger) - 30))
        for r in a.loc[a.reason.eq("gap")].itertuples()
    ]
    worst = None
    if loss.gt(0).any():
        order = a.loc[loss.idxmax()]
        worst = {
            "date": order.date,
            "trigger": int(order.trigger),
            "side": int(order.side),
            "entry": float(order.entry),
            "exit": float(order.exit),
            "reason": order.reason,
            "risk": float(order.risk),
            "net": float(order.net),
            "overrun": float(loss.max()),
        }
    return dict(
        overruns=int(loss.gt(0).sum()),
        excess_loss=_net(loss.clip(lower=0)),
        worst=worst,
        trades_below_minus_120=int((a.net < -120).sum()),
        days_below_minus_300=int((a.groupby("date").net.sum().round(2) < -300).sum()),
        late_gaps=sum(n > 0 for n in delay),
        latest_gap_seconds=max([0, *delay]),
    )


def _signals(offers, book):
    """Count all later approved forecasts inside the base position windows."""
    signals = account.ordered(offers.loc[offers.v14_side.ne(0)])
    open_orders = book.loc[book.entry_s.notna(), ["date", "trigger", "entry_s", "exit_s", "side"]]
    matches = open_orders.merge(
        signals[["date", "trigger", "v14_side"]], on="date", suffixes=("_base", "")
    )
    inside = matches.loc[(matches.trigger > matches.entry_s) & (matches.trigger < matches.exit_s)]
    first = inside.drop_duplicates(["date", "trigger"])
    return dict(
        long=int(signals.v14_side.eq(1).sum()),
        short=int(signals.v14_side.eq(-1).sum()),
        two_sided_dates=int(signals.groupby("date").v14_side.nunique().eq(2).sum()),
        positions_with_signal=len(inside.drop_duplicates(["date", "trigger_base"])),
        later_signals=len(inside),
        later_opposite=int(inside.v14_side.ne(inside.side).sum()),
        later_seconds=len(first),
        opposite_seconds=int(first.v14_side.ne(first.side).sum()),
    )


def _reroute(reference, candidate, days):
    """Account net change, reconciled to cash on common and displaced trades."""
    x, y = (fills(book).set_index(ID) for book in (reference, candidate))
    shared = x.index.intersection(y.index)
    dropped, added = x.index.difference(shared), y.index.difference(shared)
    shared_change = _net(y.loc[shared].net - x.loc[shared].net)
    omitted_change, added_change = -_net(x.loc[dropped].net), _net(y.loc[added].net)
    daily = daily_pnl(candidate, days) - daily_pnl(reference, days)
    if _net(daily) != round(shared_change + omitted_change + added_change, 2):
        raise ArithmeticError("Unreconciled account change")
    return dict(
        reference=len(x),
        candidate=len(y),
        reference_net=_net(x.net),
        candidate_net=_net(y.net),
        shared=len(shared),
        flipped=int((x.loc[shared].side != y.loc[shared].side).sum()),
        shared_change=shared_change,
        omitted=len(dropped),
        omitted_change=omitted_change,
        added=len(added),
        added_change=added_change,
        total_change=_net(daily),
        mean_daily_change=float(daily.mean()),
        ci_per_day=interval(daily, days),
    )


def _stress(offers, normal, stressed):
    """Bridge ordinary to stressed net via the original submitted orders."""
    a = normal.merge(offers, on=ID, how="left", suffixes=("", "_offer"), validate="1:1")
    prefix, cents = SCENARIOS["both"]

    def chosen(key):
        return np.where(a.side == 1, a[f"{prefix}_long_{key}"], a[f"{prefix}_short_{key}"])

    ordinary = ~a.reason.isin(["cancel", "unresolved"])
    slow = ~np.isin(chosen("reason"), ["cancel", "unresolved"])
    both = ordinary & slow
    charge = (SCENARIOS["normal"][1] - cents) / 100
    entry = _net((USD * a.side * (a.entry - a[prefix + "_entry"]))[both])
    exit_change = _net((USD * a.side * (chosen("exit") - a.exit))[both])
    fee = round(charge * int(both.sum()), 2)
    unpaired = round(_net(chosen("net")[slow & ~ordinary]) - _net(a.net[ordinary & ~slow]), 2)
    fixed = _net(chosen("net")[slow])
    base = _net(a.net[ordinary])
    if round(base + entry + exit_change + fee + unpaired, 2) != fixed:
        raise ArithmeticError("Unreconciled price or cost difference")
    return dict(
        paired=int(both.sum()),
        normal_only=int((ordinary & ~slow).sum()),
        slow_only=int((~ordinary & slow).sum()),
        unresolved_slow=int((chosen("reason") == "unresolved").sum()),
        entry_change=entry,
        exit_change=exit_change,
        fee_change=fee,
        unpaired_change=unpaired,
        normal_net=base,
        fixed_net=fixed,
        routing_change=round(_net(fills(stressed).net) - fixed, 2),
        stressed_net=_net(fills(stressed).net),
    )


def study(offers, ledger, old, changes, days):
    """Reproduce diagnostics and route the secondary model from public files."""
    days = list(days)
    if (
        not days
        or days != sorted(set(days))
        or any(not set(a.date).issubset(days) for a in (ledger, offers, old))
        or not old.policy.eq("model").all()
    ):
        raise ValueError("Invalid comparison calendar or V13 ledger")
    periods = {"all": days}
    recent = [d for d in days if d >= "2025"]
    if recent:
        periods["recent"] = recent
    shortened = adaptive.apply(offers, changes)
    primary = ledger.loc[ledger.policy.eq("model")]
    result, books, stats, log = {}, [], {}, {}
    for scenario, (prefix, cents) in SCENARIOS.items():
        model = primary.loc[primary.scenario.eq(scenario)]
        prior = old.loc[old.scenario.eq(scenario)]
        # Both studies use the same decision set, delays and base protection.
        _match(offers, prior, prefix, cents / 100)
        matched = _match(offers, model, prefix, cents / 100)
        rows = shortened.set_index(ID).loc[pd.MultiIndex.from_frame(matched[ID])]
        for name in ("exit_s", "reason", "net"):
            matched["adaptive_" + name] = np.where(
                matched.side == 1, rows[f"{prefix}_long_{name}"], rows[f"{prefix}_short_{name}"]
            )

        trace = []
        book = account.route(shortened, "model", scenario, log=trace).assign(policy="adaptive")
        books.append(book)
        stats[scenario] = account.summarize(book, days)
        stats[scenario]["settled_prefix"] = account.settled_prefix(book)
        log[scenario] = dict(Counter(i["status"] for i in trace))
        result[scenario] = {}
        for name, calendar in periods.items():
            base = matched.loc[matched.date.isin(calendar)]
            alternative = book.loc[book.date.isin(calendar)]
            earlier = prior.loc[prior.date.isin(calendar)]
            record = _period(base, calendar)
            record["risk"] = _risk(base)
            record["signals"] = _signals(offers.loc[offers.date.isin(calendar)], base)
            record["adaptive_risk"] = _risk(alternative)
            record["adaptive_matched"] = _comparison(base, "adaptive", calendar)
            record["vs_v13"] = _reroute(earlier, base, calendar)
            record["adaptive_vs_model"] = _reroute(base, alternative, calendar)
            record["opposite_exits"] = int(alternative.reason.eq("opposite").sum())
            result[scenario][name] = record

    result["adaptive"] = dict(
        accounts=stats, routing=log, verdict=account.verdict(stats) if recent else None
    )
    result["stress"] = {}
    for name, calendar in periods.items():
        q = primary.loc[primary.date.isin(calendar)]
        result["stress"][name] = _stress(
            offers, q.loc[q.scenario.eq("normal")], q.loc[q.scenario.eq("both")]
        )
    return result, pd.concat(books, ignore_index=True)


def _csv(name, frame):
    frame.to_csv(name, index=False, compression={"method": "gzip", "compresslevel": 4, "mtime": 0})


def write(root=OUT, *, rebuild=False, data=DATA):
    """Only --rebuild requires sampled ES marks. Default to offline reproduction."""

    def read(name):
        return pd.read_csv(root / (name + ".csv.gz"), float_precision="round_trip")

    summary = json.loads((root / "summary.json").read_text())
    offers, ledger, old = read("offers"), read("ledger"), read("v13-ledger")
    if rebuild:
        changes = adaptive.alternatives(
            offers, lambda day: np.load(data / (day + ".npy"), allow_pickle=False)
        )
    else:
        changes = read("adaptive")
    result, rows = study(offers, ledger, old, changes, summary["days"])
    for key in SCENARIOS:
        check = result[key]["all"]["vs_v13"]
        if check["reference_net"] != summary["v13"][key]["net"]:
            raise ValueError("V13 ledger disagrees with comparison account")
    if rebuild:
        _csv(root / "adaptive.csv.gz", changes)
    _csv(root / "adaptive-ledger.csv.gz", rows)
    dump(root / "exits.json", result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=OUT)
    cli.add_argument("--rebuild", action="store_true")
    cli.add_argument("--data", type=Path, default=DATA)
    args = cli.parse_args()
    results = write(args.root, rebuild=args.rebuild, data=args.data)
    print(json.dumps(results["adaptive"]["verdict"]))
