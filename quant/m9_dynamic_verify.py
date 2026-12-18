"""Audit Model 9's unrestricted two-MES study with the standard library.

Replays eligible orders and settlements from exported alternatives. Cannot
reconstruct the private observations or refit the intervention models.
"""

import argparse
import csv
import gzip
from collections import Counter
from itertools import accumulate, groupby
from math import isfinite
from pathlib import Path
from statistics import median

from .m6_verify import PERIODS, START, check, compare, file_hash, interval, read, same, session
from .m6c_verify import CALENDAR
from .m7_verify import SIGNAL, rows, signal

POLICIES = ("runners", "targets", "split", "tighten", "adaptive", "dynamic")
SCENARIOS = {"normal": (6, 372), "both": (12, 622)}
TOUCH = dict(hold="runners", lock="split", close="targets", trail="adaptive")
ID = (*SIGNAL, "score", "side")
RISK = ("pts", "risk", "entry_s", "entry", "touch_s", "runner_barrier_s")
FIRST = ("first_s", "first_reason", "first_net")
LAST = ("exit_s", "last_reason", "last_net")
MARKS = ("low", "high", "intra_drawdown")
PATH = (*FIRST, *LAST, *MARKS)
FIELDS = {
    *ID,
    *RISK,
    *PATH,
    *"stage scenario policy idx reason cost gross net selected touch_choice fill_choice".split(),
}
TEXT = set(
    "stage scenario policy plan date reason first_reason last_reason touch_choice fill_choice".split()
)
OPTIONAL = {
    *MARKS,
    "entry_s",
    "entry",
    "touch_s",
    "runner_barrier_s",
    "gross",
    "net",
    "first_net",
    "last_net",
}


def ledger(root):
    with gzip.open(root / "dynamic.csv.gz", "rt", newline="") as stream:
        data = csv.DictReader(stream)
        columns = data.fieldnames or []
        check(len(set(columns)) == len(columns) and FIELDS <= set(columns), "dynamic columns")
        for r in data:
            check(None not in r and None not in r.values(), "ragged row")
            for k in FIELDS - TEXT:
                if not r[k] and k in OPTIONAL:
                    r[k] = None
                else:
                    r[k] = float(r[k])
                    check(isfinite(r[k]), f"invalid {k}")
            yield r


def cents(amount):
    value = round(amount * 100)
    check(amount == value / 100, "fractional cent")
    return value


def values(row, keys):
    return tuple(row[k] for k in keys)


def settlement(r, delay, fee, marks):
    """Check each hypothetical pair, including those the account could not afford."""
    day, reason = r["date"], r["reason"]
    width, risk, at, entry, touch, stop = values(r, RISK)
    a, first, left = values(r, FIRST)
    b, last, right = values(r, LAST)
    check(4 <= width <= 20 and width % 0.25 == 0 and cents(risk) == 2 * (500 * width + fee), "risk")
    check(reason == ("stop" if last == "lock" else last), "order reason")
    limit = session(day)
    check(
        r["trigger"] < a <= b <= limit
        and all(t is None or t % 1 == 0 for t in (at, a, b, touch, stop)),
        "settlement clock",
    )
    if reason == "cancel":
        check(
            first == last
            and a == b
            and at is entry is stop is touch is None
            and r["cost"] == r["gross"] == r["net"] == 0
            and left is right is None,
            "cancel",
        )
        return
    check(
        at is not None
        and r["trigger"] + delay <= at < r["trigger"] + delay + 10
        and at < a
        and entry is not None
        and entry > 0
        and entry % 0.25 == 0,
        "entry clock or tick",
    )
    due = min(at + 5400, limit - 30)
    if touch is not None:
        check(at < touch < min(a, due) and (stop is None or touch < stop), "target touch")
    if r["policy"] == "targets" and touch is not None and first not in ("gap", "unresolved"):
        check(first == ("target" if touch + delay // 2 <= due else "time"), "target priority")
    if first == "target":
        check(
            touch is not None
            and touch + delay // 2 <= a < touch + delay // 2 + 10
            and touch + delay // 2 <= due,
            "target fill",
        )
    if r["policy"] == "runners":
        check(stop is None or at < stop < min(b, due), "runner stop clock")
        if last not in ("gap", "unresolved"):
            stopped = stop is not None and stop + delay // 2 <= due
            when = stop + delay // 2 if stopped else due
            check(last == ("stop" if stopped else "time") and when <= b < when + 10, "runner exit")
    if reason == "unresolved":
        check(
            b == limit
            and r["gross"] is r["net"] is left is right is None
            and r["cost"] == 0
            and r["selected"] == 0,
            "unresolved",
        )
        return
    check(
        b < limit
        and first in ("stop", "target", "gap", "time")
        and last in ("stop", "target", "gap", "time", "lock", "close", "trail")
        and (a < b or left == right),
        "leg exits",
    )
    first_gross, last_gross = cents(left) + fee, cents(right) + fee
    gross = first_gross + last_gross
    check(
        first_gross % 125 == last_gross % 125 == 0
        and cents(r["gross"]) == gross
        and cents(r["cost"]) == 2 * fee
        and cents(r["net"]) == gross - 2 * fee,
        "two-leg cash",
    )
    for t, delta in ((at, 0), (a, first_gross), (b, last_gross)):
        price = entry + r["side"] * delta / 500
        check(price > 0 and marks.setdefault((day, t), price) == price, "conflicting price")
    low, high, draw = (cents(x) for x in values(r, MARKS))
    check(
        low % 125 == high % 125 == draw % 125 == 0
        and low <= min(0, 2 * first_gross, gross) <= max(0, 2 * first_gross, gross) <= high
        and max(-low, 2 * first_gross - gross, high - gross) <= draw <= high - low,
        "marked path",
    )


def choices(group):
    """A target touch, its later fill and a free second leg are distinct decisions."""
    runners, targets, split, tighten, adaptive, dynamic = (group[p] for p in POLICIES)
    for p, r in group.items():
        check(values(r, (*ID, *RISK)) == values(runners, (*ID, *RISK)), "shared entry")
        check(not r["touch_choice"] or p == "dynamic", "unexpected touch choice")
        check(not r["fill_choice"] or p in ("adaptive", "dynamic"), "unexpected fill choice")
    for r in (runners, targets):
        check(values(r, FIRST) == values(r, LAST), "single exit")

    def same_first(r):
        # An unresolved second leg withholds the entire position's cash.
        keys = FIRST[:2] if r["reason"] == "unresolved" else FIRST
        return values(r, keys) == values(targets, keys)

    check(
        same_first(split) and values(split, LAST) == values(runners, LAST),
        "split identity",
    )
    touch = dynamic["touch_choice"]
    if dynamic["touch_s"] is None:
        check(not touch and values(runners, PATH) == values(targets, PATH), "no target touch")
    else:
        check(touch in TOUCH, "touch choice")
    at, barrier = split["first_s"], split["runner_barrier_s"]
    eligible = (
        split["first_reason"] == "target"
        and at < split["exit_s"]
        and (barrier is None or barrier > at)
    )
    choice = adaptive["fill_choice"]
    check(choice in TOUCH if eligible else not choice, "fill eligibility")
    if split["date"] < "2022":
        check(touch in ("", "hold") and choice in ("", "hold"), "first year prior")
    delay = SCENARIOS[split["scenario"]][0] // 2
    for r, action in ((tighten, "lock"), (adaptive, choice)):
        check(same_first(r), "first leg changed")
        if not eligible or action == "hold":
            check(values(r, PATH) == values(split, PATH), "pending order or hold")
        elif r["last_reason"] == action:
            t = r["exit_s"]
            check(
                at + delay <= t <= split["exit_s"] and (action != "close" or t < at + delay + 10),
                "intervention time",
            )
        else:
            if action == "close" and split["last_reason"] not in ("gap", "unresolved"):
                due = min(split["entry_s"] + 5400, session(split["date"]) - 30)
                check(at + delay > due, "missing close")
            check(values(r, PATH) == values(split, PATH), "unexplained intervention")
    if choice == "lock":
        check(values(tighten, PATH) == values(adaptive, PATH), "tighten choice")
    reference = group[TOUCH.get(touch, "runners")]
    check(
        values(dynamic, PATH) == values(reference, PATH)
        and dynamic["fill_choice"] == reference["fill_choice"],
        "dynamic choice",
    )


def replay(records):
    """Release on the final fill itself, allowing the same contact to trade again."""
    cash = START
    day, blocked, skips, suspended = None, set(), 0, 0
    done = {}
    for r in records:
        if day != r["date"]:
            day, ready, daily = r["date"], 0, 0
        eligible = False
        if r["trigger"] >= ready:
            if cash < 2_000_000:
                suspended += 1
            elif cents(r["risk"]) > min(24_000, 30_000 + daily):
                blocked.add(day)
                skips += 1
            else:
                eligible = True
        check(r["selected"] == eligible, f"selection {r['policy']} {day} {r['idx']}")
        if not eligible:
            continue
        if r["reason"] in ("cancel", "unresolved"):
            ready = 82800
            continue
        done[r["idx"]] = r
        cash += cents(r["net"])
        daily += cents(r["net"])
        ready = 82800 if r["reason"] == "gap" else r["exit_s"]
    return done, dict(
        risk_skips=skips,
        risk_skip_days=len(blocked),
        suspended=cash < 2_000_000,
        suspended_skips=suspended,
    )


def account(days, records, stats, label):
    selected, skips = replay(records)
    done = list(selected.values())
    cash = high = settled = settled_high = marked_high = START
    draw = marked_draw = settlement_draw = 0
    pnl, counts, breached = Counter(), Counter(), set()
    for r in done:
        day, net, fee = r["date"], cents(r["net"]), cents(r["cost"])
        low, top, intra = (cents(x) for x in values(r, MARKS))
        marked_draw = max(marked_draw, marked_high - cash + fee - low, intra)
        marked_high = max(marked_high, cash - fee + top)
        if pnl[day] + low - fee < -30_000:
            breached.add(day)
        changes = (
            [net] if r["first_s"] == r["exit_s"] else [cents(r["first_net"]), cents(r["last_net"])]
        )
        for amount in changes:
            settled += amount
            settled_high = max(settled_high, settled)
            settlement_draw = max(settlement_draw, settled_high - settled)
        cash += net
        high = max(high, cash)
        draw = max(draw, high - cash)
        pnl[day] += net
        counts[day] += 1
    n, total = len(done), cash - START
    check(settled == cash and stats["suspended"] is skips.pop("suspended"), f"suspension {label}")
    best = sorted((pnl[d] for d in days), reverse=True)
    worst = min(done, key=lambda r: r["net"], default=None)
    if worst:
        fields = "date s trigger plan side entry_s entry first_s first_reason exit_s last_reason risk net".split()
        check(stats["worst_position"] == {k: worst[k] for k in fields}, f"worst position {label}")
    gaps = sum(cents(r["net"]) for r in done if r["reason"] == "gap")
    maximum = max(counts.values(), default=0)
    compare(
        stats,
        days,
        pnl,
        label,
        **skips,
        attempts=sum(r["selected"] for r in records),
        n=n,
        sessions=len(days),
        active=len(counts),
        frequency=n / len(days),
        coverage=len(counts) / len(days),
        max_per_day=maximum,
        unresolved=0,
        gaps=sum(r["reason"] == "gap" for r in done),
        gap_net=gaps / 100,
        active_net_ex_gaps=(total - gaps) / 100,
        gross=sum(cents(r["gross"]) for r in done) / 100,
        cost=sum(cents(r["cost"]) for r in done) / 100,
        ending=cash / 100,
        hit=sum(r["net"] > 0 for r in done) / n if n else None,
        per_fill=total / (100 * n) if n else None,
        hold=median(r["exit_s"] - r["entry_s"] for r in done) if n else None,
        worst_day=best[-1] / 100,
        worst_trade=worst and worst["net"],
        drawdown=draw / 100,
        settlement_drawdown=settlement_draw / 100,
        marked_drawdown=marked_draw / 100,
        marked_session_breaches=len(breached),
        session_breaches=sum(v < -30_000 for v in pnl.values()),
        cap_breaches=sum(r["net"] < -240 for r in done),
        net_without_best_day=(total - best[0]) / 100,
        net_without_best_two=(total - sum(best[:2])) / 100,
        partial=sum(r["first_s"] < r["exit_s"] for r in done),
        lock_losses=sum(r["last_reason"] == "lock" and r["last_net"] < 0 for r in done),
        risk_overruns=sum(r["net"] < -r["risk"] for r in done),
        overrun_usd=sum(max(0, -cents(r["net"]) - cents(r["risk"])) for r in done) / 100,
        loss_total=sum(min(0, cents(r["net"])) for r in done) / 100,
        gross_losers=sum(r["gross"] < 0 for r in done),
        cost_flips=sum(r["gross"] >= 0 > r["net"] for r in done),
    )
    histogram = Counter(counts[d] for d in days)
    check(stats["counts"] == [histogram[i] for i in range(maximum + 1)], f"counts {label}")
    check(stats["curve"] == list(accumulate(pnl[d] for d in days)), f"daily curve {label}")
    annual = {}
    for year in {d[:4] for d in days}:
        dates = [d for d in days if d.startswith(year)]
        n = sum(counts[d] for d in dates)
        annual[year] = dict(
            trades=n,
            frequency=n / len(dates),
            coverage=sum(counts[d] > 0 for d in dates) / len(dates),
            net=sum(pnl[d] for d in dates) / 100,
        )
    check(stats["annual"] == annual, f"annual {label}")
    for key, field in (
        ("first", "first_reason"),
        ("last", "last_reason"),
        ("touch_actions", "touch_choice"),
        ("fill_actions", "fill_choice"),
    ):
        check(stats[key] == Counter(r[field] for r in done if r[field]), f"{label} {key}")
    return selected, pnl


def paired(days, all_rows, result, reference, report):
    current, pnl = result
    base, prior = reference
    lost, new = base.keys() - current.keys(), current.keys() - base.keys()
    fixed = {k: all_rows[k] for k in base}
    delta = {d: pnl[d] - prior[d] for d in days}
    missing = sum(r["net"] is None for r in fixed.values())
    check(
        report["lost_entries"] == len(lost)
        and report["new_entries"] == len(new)
        and report["fixed_unresolved"] == missing
        and report["change"] == sum(delta.values()) / 100,
        "paired account changes",
    )

    def bounds(key, daily):
        expected = interval(days, daily)
        check(len(report[key]) == 2 and all(same(a, b) for a, b in zip(report[key], expected)), key)

    bounds("paired_ci", delta)
    if missing:
        check(
            all(
                report[k] is None
                for k in ("fixed_ci", "fixed_net", "fixed_change", "availability_change")
            ),
            "unresolved comparison",
        )
        return
    change = {k: cents(r["net"]) - cents(base[k]["net"]) for k, r in fixed.items()}
    effect = Counter()
    for k, amount in change.items():
        effect[base[k]["date"]] += amount
    bounds("fixed_ci", effect)
    gone = sum(cents(fixed[k]["net"]) for k in lost)
    added = sum(cents(current[k]["net"]) for k in new)
    expected = dict(
        fixed_net=sum(cents(r["net"]) for r in fixed.values()) / 100,
        fixed_change=sum(change.values()) / 100,
        fixed_improved=sum(v > 0 for v in change.values()),
        fixed_worse=sum(v < 0 for v in change.values()),
        lost_entries_net=gone / 100,
        new_entries_net=added / 100,
        availability_change=(added - gone) / 100,
    )
    check(all(report[k] == v for k, v in expected.items()), "paired fixed entries")


def actions(root, expected):
    """Count ordinary, complete decisions from strictly earlier calendar years."""
    history = Counter(
        (node, date[:4])
        for (node, s, _), (date, _, resolved) in expected.items()
        if s == "normal" and resolved
    )
    with gzip.open(root / "actions.csv.gz", "rt", newline="") as stream:
        for r in csv.DictReader(stream):
            node, date, choice = r["node"], r["date"], r["choice"]
            match = expected.pop((node, r["scenario"], float(r["idx"])), None)
            check(match and match[:2] == (date, choice), "decision linkage")
            n = sum(v for (k, year), v in history.items() if k == node and year < date[:4])
            score = {k: float(r["score_" + k]) for k in TOUCH}
            check(
                int(r["train_n"]) == n
                and all(map(isfinite, score.values()))
                and score["hold"] == 0
                and (choice == "hold" or score[choice] > 1.25)
                and (n > 0 or not any(score.values())),
                "prior training or intervention score",
            )
    check(not expected, "missing intervention")


def signals_by_id(folder, report):
    """Use the Model 8 export when installed beside the standalone Model 9 release."""
    path = folder.parent / "model8" / "offers.csv.gz"
    if not path.exists():
        return None
    check(file_hash(path.parent, path.name) == report["sources"][path.name], "Model 8 signals")
    passing = []
    for r in rows(path, [*SIGNAL, "reaction"]):
        score = abs(r["reaction"]) - 3.72
        if score > 0:
            passing.append(dict(r, score=score, side=1 if r["reaction"] > 0 else -1))
    return [values(r, ID) for r in sorted(passing, key=rank)]


def rank(r):
    return r["date"], r["trigger"], -r["score"], r["s"], r["plan"]


def verify(folder):
    root = Path(folder)
    check(not (root / "sha256.json").is_symlink(), "manifest path")
    hashes = read(root / "sha256.json")
    for name in ("dynamic.csv.gz", "dynamic.json", "actions.csv.gz", "partial-open.json"):
        check(file_hash(root, name) == hashes[name], name)
    report = read(root / "dynamic.json")
    partial = read(root / "partial-open.json")
    check(
        report["protocol_sha256"]
        == file_hash(Path(__file__).resolve().parents[1], "docs/m9-dynamic.md"),
        "protocol",
    )
    check(
        report["sources"] == partial["sources"]
        and report["passing"] == partial["passing"]
        and report["contracts"] == 2
        and report["periods"].keys() == PERIODS.keys()
        and all(t.keys() == SCENARIOS.keys() for t in report["periods"].values()),
        "study scope",
    )
    source = signals_by_id(root, report)
    schedule = iter((s, p) for s in SCENARIOS for p in PERIODS)
    index, marks, decisions = {}, {}, {}
    for (scenario, stage), block in groupby(ledger(root), lambda r: (r["scenario"], r["stage"])):
        check(next(schedule, None) == (scenario, stage), "scenario order")
        delay, fee = SCENARIOS[scenario]
        first, last = PERIODS[stage]
        days = [d for d in CALENDAR if first <= d[:4] <= last]
        tables = report["periods"][stage][scenario]
        groups = {}
        for policy, data in groupby(block, lambda r: r["policy"]):
            check(policy not in groups, "repeated policy")
            groups[policy] = list(data)
        check(groups.keys() == tables.keys() == set(POLICIES), "policy scope")
        previous, seen = (), set()
        for batch in zip(*(groups[name] for name in POLICIES), strict=True):
            r = batch[0]
            signal(r)
            check(
                first <= r["date"][:4] <= last
                and r["score"] > 0
                and r["side"] in (1, -1)
                and rank(r) > previous,
                "signal order",
            )
            previous = rank(r)
            key = r["date"], r["s"], r["plan"]
            check(key not in seen, "duplicate signal")
            seen.add(key)
            i = len(index) if scenario == "normal" else int(r["idx"])
            check(all(o["idx"] == i for o in batch), "signal index")
            identity = values(r, (*ID, "pts"))
            if scenario == "normal":
                index[i] = identity
            else:
                check(index.pop(i, None) == identity, "stress signal mismatch")
            for row in batch:
                settlement(row, delay, fee, marks)
            choices(dict(zip(POLICIES, batch)))
            for node, item in (("fill", batch[-2]), ("touch", batch[-1])):
                if action := item[node + "_choice"]:
                    decisions[node, scenario, i] = (r["date"], action, r["reason"] != "unresolved")
        results = {}
        for name, records in groups.items():
            stats = tables[name]
            results[name] = account(days, records, stats, f"{stage} {name} {scenario}")
            if name in POLICIES[:4]:
                old = partial["periods"][stage][scenario][name]
                check(
                    all(
                        stats[k] == old[k]
                        for k in (
                            "n",
                            "net",
                            "gross",
                            "cost",
                            "marked_drawdown",
                            "settlement_drawdown",
                            "counts",
                        )
                    ),
                    "fixed policy control",
                )
        for name, records in groups.items():
            keyed = {r["idx"]: r for r in records}
            for reference in ("runners", "split"):
                paired(
                    days,
                    keyed,
                    results[name],
                    results[reference],
                    tables[name]["vs_" + reference],
                )
        if scenario == "normal" and stage == "final":
            check(len(index) == report["passing"], "signal count")
            if source is not None:
                check([r[:-1] for r in index.values()] == source, "Model 8 forecast screen")
    check(next(schedule, None) is None and not index, "ledger coverage")
    actions(root, decisions)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model9"))
    try:
        result = verify(cli.parse_args().folder)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        EOFError,
        csv.Error,
        OverflowError,
    ) as exc:
        cli.error(str(exc))
    print(
        f"Verified {result['passing']:,} two-MES signals, both decision clocks and 36 historical accounts."
    )
    print("Private marks and fitted intervention models cannot be reconstructed.")
