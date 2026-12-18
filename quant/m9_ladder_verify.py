"""Verify Model 9's 162 three-MES accounts offline with the standard library.

Reconciles exported paths, selection, fees, marked bounds and account curves.
The private tape and trained forecasts cannot be reconstructed from a ledger.
"""

import argparse
import csv
import gzip
from collections import Counter
from itertools import accumulate, groupby
from math import isfinite
from pathlib import Path
from statistics import median

from . import m9_dynamic_verify as pair
from .m6_verify import PERIODS, START, check, compare, file_hash, read, session
from .m6c_verify import CALENDAR
from .m7_verify import signal
from .m9_dynamic_verify import FIRST, ID, LAST, MARKS, SCENARIOS, cents, rank, values

POLICIES = ("runners", "first", "second", "ladder", "step", "trail", "early", "managed", "dynamic")
SCREENS = {"all": 1, "prior": 2, "refit": 4}
SECOND = ("second_s", "second_reason", "second_net")
LEGS = FIRST, SECOND, LAST
PATH = (*FIRST, *SECOND, *LAST, *MARKS)
SHARED = (*ID, *pair.RISK, "early_s", "prior", "refit", "est_gross", "train_n")
FIELDS = pair.FIELDS | set(SHARED) | set(SECOND) | {"early_choice"}
NUMERIC = FIELDS - pair.TEXT - {"early_choice", "second_reason"}
OPTIONAL = pair.OPTIONAL | {"early_s", "second_net"}


def ledger(folder):
    with gzip.open(folder / "ladder.csv.gz", "rt", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        check(len(set(fields)) == len(fields) and FIELDS <= set(fields), "ladder columns")
        for r in reader:
            check(None not in r and None not in r.values(), "ragged record")
            for field in NUMERIC:
                if not r[field] and field in OPTIONAL:
                    r[field] = None
                else:
                    r[field] = float(r[field])
                    check(isfinite(r[field]), "invalid " + field)
            yield r


def settlement(r, delay, fee, marks):
    """Bound gross P&L at every known fill and reconcile each contract to cents."""
    day, reason = r["date"], r["reason"]
    width, risk, at, entry, touch, stop = values(r, pair.RISK)
    early = r["early_s"]
    legs = [values(r, fields) for fields in LEGS]
    (a, _, _), (b, _, _), (c, last, _) = legs
    limit = session(day)
    check(
        reason == last
        and 4 <= width <= 20
        and width % 0.25 == 0
        and cents(risk) == 3 * (500 * width + fee),
        "three-contract risk or last reason",
    )
    check(
        r["trigger"] < a <= b <= c <= limit
        and all(t is None or t % 1 == 0 for t in (a, b, c, at, touch, stop, early)),
        "settlement order",
    )
    check(r["selected"] in range(8), "screen bitmask")
    if reason == "cancel":
        check(
            a == c
            and all(k == reason for _, k, _ in legs)
            and at is entry is early is stop is touch is None
            and r["cost"] == r["net"] == r["gross"] == 0,
            "cancelled position",
        )
    else:
        check(
            at is not None
            and r["trigger"] + delay <= at < r["trigger"] + delay + 10
            and at < a
            and entry is not None
            and entry > 0
            and entry % 0.25 == 0,
            "entry clock or tick",
        )
        check(marks.setdefault((day, at), entry) == entry, "conflicting entry")
        due = min(at + 5400, limit - 30)
        observed = [t for t in (early, touch, stop) if t is not None]
        check(
            all(at < t < due for t in observed) and observed == sorted(set(observed)),
            "checkpoint order",
        )
        if r["policy"] == "runners" and reason not in ("gap", "unresolved"):
            triggered = stop is not None and stop + delay // 2 <= due
            ready = stop + delay // 2 if triggered else due
            check(
                reason == ("stop" if triggered else "time") and ready <= c < ready + 10,
                "runner clock",
            )
        if r["policy"] == "first" and touch is not None and reason not in ("gap", "unresolved"):
            check(reason == ("target" if touch + delay // 2 <= due else "time"), "first target")
        if reason == "unresolved":
            check(
                c == limit
                and r["selected"] == 0
                and r["net"] is r["gross"] is None
                and r["cost"] == 0,
                "unresolved exposure",
            )
    if reason in ("cancel", "unresolved"):
        check(
            all(net is None for _, _, net in legs) and all(r[k] is None for k in MARKS),
            "unpriced leg amounts",
        )
        return

    gains = []
    check(c < limit, "exit after close")
    for stamp, kind, net in legs:
        check(
            kind in ("stop", "target", "time", "gap", "lock", "close", "trail", "reduce"),
            "unknown leg reason",
        )
        if kind == "gap":
            check(stamp == c and reason == "gap", "gap priority")
        elif kind == "time":
            check(due <= stamp < due + 10, "deadline fill")
        else:
            check(at + delay // 2 < stamp < due + 10, "delayed barrier")
            if kind == "target":
                check(
                    touch is not None and touch + delay // 2 <= stamp and touch + delay // 2 <= due,
                    "target before touch",
                )
                if r["policy"] == "first":
                    check(stamp < touch + delay // 2 + 10, "target latency")
            if kind == "reduce":
                check(
                    early is not None
                    and early + delay // 2 <= due
                    and early + delay // 2 <= stamp < early + delay // 2 + 10,
                    "early reduction",
                )
        gain = cents(net) + fee
        price = entry + r["side"] * gain / 500
        check(
            gain % 125 == 0 and price > 0 and marks.setdefault((day, stamp), price) == price,
            "conflicting leg price or tick",
        )
        gains.append(gain)
    total = sum(gains)
    check(
        cents(r["gross"]) == total
        and cents(r["net"]) == total - 3 * fee
        and cents(r["cost"]) == 3 * fee,
        "three-leg cash",
    )
    low, high, draw = (cents(r[k]) for k in MARKS)
    known = [0, 3 * gains[0], gains[0] + 2 * gains[1], total]
    check(
        low % 125 == high % 125 == draw % 125 == 0
        and low <= min(known)
        and max(known) <= high
        and max(-low, high - total, *(x - y for x, y in zip(accumulate(known, max), known)))
        <= draw
        <= high - low,
        "marked bounds",
    )


def replay(records, screen):
    """Extract the selected bit after screening, then independently route orders."""
    bit = SCREENS[screen]
    eligible = []
    for r in records:
        selected = bool(int(r["selected"]) & bit)
        if screen != "all" and not r[screen]:
            check(not selected, "selection outside entry screen")
            continue
        eligible.append(dict(r, selected=selected))
    done, skips = pair.replay(eligible)
    return done, dict(skips, passing=len(eligible), attempts=sum(r["selected"] for r in eligible))


def account(days, records, screen, stats, label):
    selected, flags = replay(records, screen)
    check(flags.pop("suspended") is stats["suspended"], "suspension " + label)
    cash = peak = marked_peak = settled_peak = settled = START
    draw = marked = settlement_draw = 0
    pnl, counts, breached = Counter(), Counter(), set()
    done = list(selected.values())
    for r in done:
        day = r["date"]
        fee, net = cents(r["cost"]), cents(r["net"])
        low, top, intra = (cents(r[k]) for k in MARKS)
        marked = max(marked, marked_peak - cash + fee - low, intra)
        marked_peak = max(marked_peak, cash - fee + top)
        if pnl[day] + low - fee < -30_000:
            breached.add(day)
        # Aggregate all amounts at the same instant before updating the peak.
        for _, group in groupby((values(r, k) for k in LEGS), lambda leg: leg[0]):
            settled += sum(cents(net_leg) for _, _, net_leg in group)
            settled_peak = max(settled_peak, settled)
            settlement_draw = max(settlement_draw, settled_peak - settled)
        cash += net
        check(settled == cash, "leg reconciliation " + label)
        peak = max(peak, cash)
        draw = max(draw, peak - cash)
        pnl[day] += net
        counts[day] += 1

    n, total = len(done), cash - START
    best = sorted((pnl[d] for d in days), reverse=True)
    maximum = max(counts.values(), default=0)
    worst = min(done, key=lambda r: r["net"], default=None)
    if worst:
        fields = "date s trigger plan side entry_s entry first_s first_reason exit_s last_reason risk net".split()
        check(stats["worst_position"] == {k: worst[k] for k in fields}, "worst position " + label)
    gaps = [r for r in done if r["reason"] == "gap"]
    gap_net = sum(cents(r["net"]) for r in gaps)
    compare(
        stats,
        days,
        pnl,
        label,
        **flags,
        n=n,
        active=len(counts),
        sessions=len(days),
        coverage=len(counts) / len(days),
        frequency=n / len(days),
        max_per_day=maximum,
        unresolved=0,
        gaps=len(gaps),
        gap_net=gap_net / 100,
        active_net_ex_gaps=(total - gap_net) / 100,
        gross=sum(cents(r["gross"]) for r in done) / 100,
        cost=sum(cents(r["cost"]) for r in done) / 100,
        ending=cash / 100,
        drawdown=draw / 100,
        settlement_drawdown=settlement_draw / 100,
        marked_drawdown=marked / 100,
        hit=sum(r["net"] > 0 for r in done) / n if n else None,
        hold=median(r["exit_s"] - r["entry_s"] for r in done) if n else None,
        per_fill=total / (100 * n) if n else None,
        worst_day=best[-1] / 100,
        worst_trade=worst and worst["net"],
        marked_session_breaches=len(breached),
        session_breaches=sum(v < -30_000 for v in pnl.values()),
        cap_breaches=sum(r["net"] < -240 for r in done),
        net_without_best_day=(total - best[0]) / 100,
        net_without_best_two=(total - sum(best[:2])) / 100,
        partial=sum(r["first_s"] < r["exit_s"] for r in done),
        three_fills=sum(r["first_s"] < r["second_s"] < r["exit_s"] for r in done),
        lock_losses=sum(r["last_reason"] == "lock" and r["last_net"] < 0 for r in done),
        risk_overruns=sum(r["net"] < -r["risk"] for r in done),
        overrun_usd=sum(max(0, -cents(r["net"]) - cents(r["risk"])) for r in done) / 100,
        loss_total=sum(min(0, cents(r["net"])) for r in done) / 100,
        gross_losers=sum(r["gross"] < 0 for r in done),
        cost_flips=sum(r["gross"] >= 0 > r["net"] for r in done),
    )
    histogram = Counter(counts[d] for d in days)
    check(stats["counts"] == [histogram[i] for i in range(maximum + 1)], "daily counts " + label)
    check(stats["curve"] == list(accumulate(pnl[d] for d in days)), "daily curve " + label)
    annual = {}
    for year, block in groupby(days, lambda d: d[:4]):
        dates = list(block)
        size = sum(counts[d] for d in dates)
        annual[year] = dict(
            trades=size,
            frequency=size / len(dates),
            coverage=sum(counts[d] > 0 for d in dates) / len(dates),
            net=sum(pnl[d] for d in dates) / 100,
        )
    check(stats["annual"] == annual, "annual " + label)
    for key, field in (
        ("first", "first_reason"),
        ("last", "last_reason"),
        ("early_actions", "early_choice"),
        ("touch_actions", "touch_choice"),
        ("fill_actions", "fill_choice"),
    ):
        check(stats[key] == Counter(r[field] for r in done if r[field]), label + " " + key)
    return selected, pnl


def choices(group, decisions):
    """Use the single-exit alternatives to reconstruct the ladder and interventions."""
    runners, first, second, ladder, step, trail, early, managed, dynamic = (
        group[p] for p in POLICIES
    )
    for policy, r in group.items():
        check(values(r, SHARED) == values(runners, SHARED), "shared instructions")
        check(not r["fill_choice"] or policy in ("managed", "dynamic"), "unexpected fill action")
        check(
            not (r["early_choice"] or r["touch_choice"]) or policy == "dynamic",
            "unexpected checkpoint decision",
        )
    for path in (runners, first, second):
        check(values(path, FIRST) == values(path, SECOND) == values(path, LAST), "single exit")

    def matches(path, orig, count=3):
        for leg, source in zip(LEGS[:count], orig[:count], strict=True):
            a, b = values(path, leg), values(source, FIRST)
            check(
                a[:2] == b[:2] and (path["reason"] == "unresolved" or a[2] == b[2]),
                "changed contract exit",
            )

    original = (first, second, runners)
    matches(ladder, original)
    for raised in (step, trail, early):
        check(
            all(raised[k] <= ladder[k] for k in ("first_s", "second_s", "exit_s")),
            "tightening delayed an exit",
        )
    matches(step, original, 1)
    check(values(step, FIRST + SECOND) == values(trail, FIRST + SECOND), "changed pre-trail exit")
    if first["reason"] != "target":
        check(values(step, PATH) == values(ladder, PATH), "premature step")
    if step["second_reason"] != "target":
        check(values(trail, PATH) == values(step, PATH), "premature trailing")

    # A decision file also contains hypothetical checkpoints skipped by a
    # prior reduction. Only the decisions on the chosen path enter the ledger.
    def decision(node, available):
        if not available:
            return ""
        key = (node, runners["scenario"], runners["idx"])
        date, choice = decisions.pop(key)
        check(date == runners["date"], "decision date")
        return choice

    at, stop = second["exit_s"], runners["runner_barrier_s"]
    free = second["reason"] == "target" and at < runners["exit_s"] and (stop is None or at < stop)
    action = decision("fill", free)
    check(managed["fill_choice"] == action, "fill decision")
    if action in ("", "hold"):
        check(values(managed, PATH) == values(ladder, PATH), "unavailable runner intervention")
    else:
        matches(managed, original, 2)
        if managed["last_reason"] == action:
            lag = SCENARIOS[runners["scenario"]][0] // 2
            check(
                at + lag <= managed["exit_s"] <= runners["exit_s"]
                and (action != "close" or managed["exit_s"] < at + lag + 10),
                "intervention time",
            )
        else:
            check(values(managed, PATH) == values(ladder, PATH), "runner fallback")
            if action == "close" and runners["reason"] not in ("gap", "unresolved"):
                due = min(runners["entry_s"] + 5400, session(runners["date"]) - 30)
                check(at + SCENARIOS[runners["scenario"]][0] // 2 > due, "missing immediate order")

    reduce = decision("early", runners["early_s"] is not None)
    touch = decision("touch", runners["touch_s"] is not None)
    check(dynamic["early_choice"] == reduce, "early decision")
    if reduce not in ("", "hold"):
        check(
            not dynamic["touch_choice"] and not dynamic["fill_choice"], "decision after reduction"
        )
        n = {"lock": 1, "trail": 2, "close": 3}[reduce]
        legs = [values(dynamic, leg) for leg in LEGS]
        check(
            len(set(legs[:n])) == 1 and all(leg == values(runners, LAST) for leg in legs[n:]),
            "quantity reduced",
        )
        if legs[0][1] != "reduce":
            check(
                runners["reason"] in ("time", "gap", "unresolved")
                and values(dynamic, PATH) == values(runners, PATH),
                "missing reduction",
            )
        return
    check(
        dynamic["touch_choice"] == touch
        and dynamic["fill_choice"] == (action if touch == "trail" else ""),
        "touch choice",
    )
    if touch == "lock":
        matches(dynamic, (first, runners, runners))
    else:
        source = {"": runners, "hold": runners, "close": first, "trail": managed}[touch]
        check(values(dynamic, PATH) == values(source, PATH), "dynamic path")


def actions(folder):
    """Count only resolved ordinary paths from earlier calendar years."""
    choices = {}
    with gzip.open(folder / "ladder-actions.csv.gz", "rt", newline="") as stream:
        for r in csv.DictReader(stream):
            node, day, choice = r["node"], r["date"], r["choice"]
            key = node, r["scenario"], int(r["idx"])
            scores = {name: float(r["score_" + name]) for name in pair.TOUCH}
            check(
                key not in choices
                and node in ("early", "touch", "fill")
                and choice in scores
                and all(map(isfinite, scores.values()))
                and scores["hold"] == 0
                and (choice == "hold" or scores[choice] > 1.25)
                and (day >= "2022" or not any(scores.values())),
                "intervention scores",
            )
            choices[key] = (day, choice, int(r["train_n"]))
    return choices


def prior_screen(folder):
    selected = set()
    with gzip.open(folder / "integrated.csv.gz", "rt", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["scenario"] == "normal" and r["policy"] == "refit":
                i = int(r["idx"])
                check(i not in selected, "duplicate prior offer")
                selected.add(i)
    return selected


def compare_accounts(days, groups, tables, label):
    check(tables.keys() == SCREENS.keys(), "screen inventory")
    for screen, stats in tables.items():
        check(stats.keys() == set(POLICIES), "policy inventory")
        results = {
            key: account(days, records, screen, stats[key], f"{label} {screen} {key}")
            for key, records in groups.items()
        }
        for key, records in groups.items():
            by_id = {r["idx"]: r for r in records}
            for ref in ("runners", "ladder"):
                report = stats[key]["vs_" + ref]
                pair.paired(days, by_id, results[key], results[ref], {"fixed_ci": None, **report})


def verify(folder):
    folder = Path(folder)
    manifest = folder / "sha256.json"
    if manifest.exists():
        check(not manifest.is_symlink(), "manifest path")
        hashes = read(manifest)
        for name in ("ladder.csv.gz", "ladder-actions.csv.gz", "ladder.json", "integrated.csv.gz"):
            check(file_hash(folder, name) == hashes[name], name)
    report = read(folder / "ladder.json")
    check(
        report["protocol_sha256"]
        == file_hash(Path(__file__).resolve().parents[1], "docs/m9-ladder.md"),
        "protocol",
    )
    check(
        report["periods"].keys() == PERIODS.keys()
        and all(b.keys() == SCENARIOS.keys() for b in report["periods"].values()),
        "stage inventory",
    )
    source = pair.signals_by_id(folder, report)
    prior = prior_screen(folder)
    raw = actions(folder)
    decisions = {k: v[:2] for k, v in raw.items()}
    history = Counter()
    schedule = iter((s, p) for s in SCENARIOS for p in PERIODS)
    index, marks = {}, {}
    for (scenario, stage), block in groupby(ledger(folder), lambda r: (r["scenario"], r["stage"])):
        check(next(schedule, None) == (scenario, stage), "unexpected scenario order")
        first, last = PERIODS[stage]
        days = [d for d in CALENDAR if first <= d[:4] <= last]
        groups = {}
        for policy, records in groupby(block, lambda r: r["policy"]):
            check(policy not in groups, "duplicate policy")
            groups[policy] = list(records)
        check(groups.keys() == set(POLICIES), "incomplete alternatives")
        previous, seen = (), set()
        for batch in zip(*(groups[p] for p in POLICIES), strict=True):
            r = batch[0]
            i = r["idx"]
            day = r["date"]
            signal(r)
            uid = day, r["s"], r["plan"]
            check(
                first <= day[:4] <= last
                and rank(r) > previous
                and uid not in seen
                and r["score"] > 0
                and r["side"] in (-1, 1),
                "signal order",
            )
            previous = rank(r)
            seen.add(uid)
            check(i == int(i) and all(other["idx"] == i for other in batch), "signal alignment")
            check(
                r["prior"] == (i in prior) and r["refit"] == (r["est_gross"] > 11.16),
                "entry screen",
            )
            identity = values(r, (*ID, "pts", "prior", "refit", "est_gross", "train_n"))
            if scenario == "normal":
                check(i == len(index), "missing or repeated index")
                index[i] = identity
                if source is not None:
                    check(values(r, ID) == source[int(i)], "changed Model 8 signal")
                year = day[:4]
                check(
                    r["train_n"]
                    == sum(v for (node, y), v in history.items() if node == "entry" and y < year)
                    and (year > "2021" or r["est_gross"] == 0),
                    "entry training window",
                )
                history["entry", year] += batch[-1]["gross"] is not None
                for node in ("early", "touch", "fill"):
                    if (node, scenario, i) in raw:
                        history[node, year] += r["reason"] != "unresolved"
            else:
                check(index.pop(i, None) == identity, "stress identity")
            for item in batch:
                settlement(item, *SCENARIOS[scenario], marks)
            choices(dict(zip(POLICIES, batch, strict=True)), decisions)
        compare_accounts(days, groups, report["periods"][stage][scenario], stage + " " + scenario)
        if scenario == "normal" and stage == "final":
            check(
                len(index) == 14450
                and prior <= index.keys()
                and (source is None or len(index) == len(source)),
                "signal count",
            )
    check(
        next(schedule, None) is None and not index and not decisions, "missing signal or decision"
    )
    for (node, _, _), (date, _, size) in raw.items():
        n = sum(v for (k, year), v in history.items() if k == node and year < date[:4])
        check(size == n, "decision training window " + node)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=Path("artifacts/model9"))
    try:
        verify(cli.parse_args().folder)
    except (
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        OSError,
        EOFError,
        csv.Error,
        OverflowError,
    ) as e:
        cli.error(str(e))
    print("Verified 14,450 signals, 260,100 three-MES paths and 162 historical accounts.")
    print("Private marks and fitted models cannot be reconstructed from these files.")
