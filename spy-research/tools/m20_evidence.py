"""Independent V15–18 audit. Run from the project root with Python 3.11+.

    python3 -m tools.m20_evidence --out /path/to/new-or-scratch-directory

No private tapes, project imports, forecasts, V19 signals or financial simulations.
Omit --out to print the derived tables as JSON. All *_usd amounts are dollars.
"""

import argparse
import csv
import gzip
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path("artifacts")


def directory(v):
    return ROOT / f"model{v}"


def rows(v, name):
    with gzip.open(directory(v) / f"{name}.csv.gz", "rt", newline="") as f:
        yield from csv.DictReader(f)


def cents(amount):
    x = Decimal(str(amount)) * 100
    assert int(x) == x
    return int(x)


def key(row):
    return row["date"], int(row["s"]), int(row.get("d", "0"))


def settled(order, timing, more):
    """Use the observed first crossing plus delay, with scheduled deadline priority on ties."""
    date, s, d = key(order)
    side = int(order["side"])
    path = order.get("path", "early" if d else "clock")
    delay, tag, fee = (6, "n", 372) if order["scenario"] == "normal" else (12, "z", 622)
    cutoff = s + {"early": 600, "wide": 1800, "bridge": 1800, "clock": 1790}[path]
    entry_s, exit_s = (int(float(order[k + "_s"])) for k in ("entry", "exit"))
    entry, exit_price = map(float, (order["entry"], order["exit"]))
    net = cents(order["net"])
    assert net == (exit_price - entry) * side * 500 - fee
    risk = cents(order["risk"])
    record = order["reason"]
    if d:
        level = float(timing["level"])
        b = (int(4 * float(timing["excursion"])) + 1) // 2 / 4
        assert risk == fee + 500 * (b + side * (float(timing["visit"]) - level))
        assert float(timing[tag + "_entry"]) == entry
        assert int(float(timing[tag + "_entry_s"])) == entry_s
        protection = level - side * b
        if path == "early":
            source, prefix, hit = timing, tag + "_split", ""
        else:
            hit = path + "_" + tag + ("_follow_" if side == d else "_fade_")
            source, prefix = more, hit + "exit"
    else:
        source = more
        hit = tag + ("_long_" if side == 1 else "_short_")
        prefix = hit + "exit"
        protection = entry - side * float(order["pts"])
        assert risk == fee + 500 * float(order["pts"])
    assert float(source[prefix]) == exit_price
    assert int(float(source[prefix + "_s"])) == exit_s
    # The published extrema span the delayed entry through settlement,
    # including adverse marks after the order to exit was committed.
    bounds = prefix + "_" if path == "early" else hit
    low, high = (float(source[bounds + x]) for x in ("low", "high"))
    assert 0 < low <= min(entry, exit_price) <= max(entry, exit_price) <= high
    assert all(v % 0.25 == 0 for v in (low, high, entry, exit_price))
    worst = low if side == 1 else high
    mae = int(side * (entry - worst) * 500) + fee
    assert mae >= max(fee, -net)
    trigger = source[hit + "trigger"]
    fired = int(float(trigger)) if trigger else None
    before_deadline = fired is not None and fired + delay < cutoff
    due = fired + delay if before_deadline else cutoff
    trigger_mark = None
    kind = "deadline"
    if before_deadline:
        trigger_mark = float(source[hit + "mark"])
        kind = "stop" if side * (trigger_mark - protection) <= 0 else "target"
        if kind == "target":
            assert d and side * (trigger_mark - level) >= (
                float(timing["excursion"]) if path == "wide" else b
            )
        if path == "early":
            assert (side == int(float(timing["rule"]))) == (kind == "target")
    if record == "gap":
        kind = "gap"
    else:
        assert exit_s >= due
        expected = "time" if path == "early" or kind == "deadline" else kind
        assert record == expected
    before = fired is not None and fired < entry_s
    same = fired == entry_s
    if d:
        assert (order["cross_in_transit"] == "True") == (before or same)
    return dict(
        date=date,
        contact_s=s,
        side=side,
        delay_s=delay,
        path=path,
        entry_s=entry_s,
        entry=entry,
        stop=protection,
        trigger_s=fired,
        trigger_mark=trigger_mark,
        due_s=due,
        exit_s=exit_s,
        exit=exit_price,
        stored=record,
        cause=kind,
        before_entry=before,
        at_entry=same,
        risk_usd=risk / 100,
        worst_mark=worst,
        mae_usd=mae / 100,
        net_usd=net / 100,
    )


def summarize(trades, days):
    count = Counter(x["cause"] for x in trades)
    daily = dict.fromkeys(days, 0)
    in_day = dict.fromkeys(days, 0)
    marked = dict.fromkeys(days, 0)
    free = dict.fromkeys(days, 0)
    for r in trades:
        day = r["date"]
        assert free[day] <= r["contact_s"] <= r["entry_s"] <= r["exit_s"]
        free[day] = r["exit_s"]
        # Use only realized cash from earlier trades on this session date.
        # Never sum excursions of positions held at different times.
        marked[day] = min(marked[day], daily[day] - cents(r["mae_usd"]))
        daily[day] += cents(r["net_usd"])
        in_day[day] = min(in_day[day], daily[day])
        assert marked[day] <= in_day[day]
    annual = Counter()
    for day, cash in daily.items():
        annual[day[:4]] += cash
    n_by_day = Counter(r["date"] for r in trades)
    return dict(
        n=len(trades),
        active=len(n_by_day),
        one_to_three=sum(x <= 3 for x in n_by_day.values()),
        stored_time=sum(x["stored"] == "time" for x in trades),
        boundaries_stored_as_time=sum(
            x["stored"] == "time" and x["cause"] in ("stop", "target") for x in trades
        ),
        **{k: count[k] for k in ("stop", "target", "deadline", "gap")},
        before_entry=sum(x["before_entry"] for x in trades),
        at_entry=sum(x["at_entry"] for x in trades),
        net_usd=sum(daily.values()) / 100,
        ex_best_two_dates_usd=sum(sorted(daily.values())[:-2]) / 100,
        ex_best_year_usd=(sum(daily.values()) - max(annual.values())) / 100,
        beyond_reserve=sum(x["net_usd"] < -x["risk_usd"] for x in trades),
        beyond_120=sum(x["net_usd"] < -120 for x in trades),
        worst_trade_usd=min((x["net_usd"] for x in trades), default=None),
        worst_day_usd=min(daily.values()) / 100,
        worst_settled_intraday_usd=min(in_day.values()) / 100,
        days_settled_beyond_300=sum(v < -30000 for v in in_day.values()),
        max_mae_usd=max((x["mae_usd"] for x in trades), default=None),
        interim_beyond_reserve=sum(x["mae_usd"] > x["risk_usd"] for x in trades),
        interim_beyond_120=sum(x["mae_usd"] > 120 for x in trades),
        worst_marked_intraday_usd=min(marked.values()) / 100,
        days_marked_beyond_300=sum(v < -30000 for v in marked.values()),
    )


def audit_accounts():
    db = None
    for version in (17, 18, 19):
        html = (directory(version) / "report.html").read_text()
        data = json.JSONDecoder().raw_decode(html.split("const db=", 1)[1])[0]
        assert db is None or data == db
        db = data
    orders = {v: [r for r in rows(v, "portfolio") if r["net"]] for v in (15, 16, 17)}
    wanted = {key(r) for ledger in orders.values() for r in ledger}
    timing = {key(r): r for r in rows(15, "timing") if r["stage"] == "1" and key(r) in wanted}
    more = {key(r): r for v in (16, 17) for r in rows(v, "paths") if key(r) in wanted}
    summaries, examples = [], []
    ledgers = defaultdict(list)
    for version, orders_v in orders.items():
        book = json.loads((directory(version) / "accounts.json").read_text())
        assert db["days"] == book["days"]
        for r in orders_v:
            t = settled(r, timing.get(key(r)), more.get(key(r)))
            ledgers[version, r["policy"], r["scenario"]].append(t)
        for policy, account in book["accounts"].items():
            for scenario, reference in account.items():
                identity = dict(model=version, policy=policy, scenario=scenario)
                trades = ledgers[version, policy, scenario]
                stats = summarize(trades, book["days"])
                assert not reference["unresolved"]
                assert reference["n"] == stats["n"] and reference["net"] == stats["net_usd"]
                assert reference["beyond_reserve"] == stats["beyond_reserve"]
                assert reference["activity"]["in_band"] == stats["one_to_three"]
                if version > 15:
                    report = db["policies"][policy][scenario]["trades"]
                    assert len(report) == len(trades)
                    for t, shown in zip(trades, report, strict=True):
                        assert db["days"][shown[0]] == t["date"] and shown[10] == t["contact_s"]
                        assert shown[1:3] == [cents(t["net_usd"]), t["side"]]
                        assert shown[4:9] == [
                            t["entry_s"],
                            t["exit_s"],
                            t["risk_usd"],
                            t["entry"],
                            t["exit"],
                        ]
                        assert shown[3] == t["cause"]
                        assert shown[12:] == [t["stored"], t["trigger_s"], t["due_s"]]
                    stats["embedded_time_on_boundaries"] = sum(
                        shown[3] == "time" and t["cause"] in ("stop", "target")
                        for t, shown in zip(trades, report, strict=True)
                    )
                else:
                    stats["embedded_time_on_boundaries"] = None
                if version == 16 and policy == "v15":
                    assert trades == ledgers[15, "hit", scenario]
                summaries.append({**identity, **stats})
                if version == 16:
                    for t in trades:
                        if (policy == "early_full" and t["date"] == "2025-04-07") or (
                            policy == "v15" and (t["before_entry"] or t["at_entry"])
                        ):
                            examples.append({**identity, **t})
                if version == 17 and policy == "breadth" and scenario == "stress":
                    for t in trades:
                        if t["date"] in ("2025-04-07", "2025-04-09"):
                            examples.append({**identity, **t})
    return summaries, examples


def audit_v18():
    """Same nonoverlapping contacts, same costs on both exits. No funded accounts."""
    windows = defaultdict(list)
    for name in ("hold", "repeat"):
        for row in rows(18, name):
            source = row.get("source", "pilot")
            windows[source, int(row["delay"])].append(row)
    comparisons = []
    for (source, delay), block in windows.items():
        free = defaultdict(int)
        selected = []
        fee = 372 if delay == 6 else 622
        for row in sorted(block, key=key):
            day, s, d = key(row)
            assert (row["selected"] == "1") == (s >= free[day])
            if s < free[day]:
                continue
            free[day] = s + 600
            for arm in ("early", "fixed"):
                gross = 125 * d * (int(row[arm + "_ticks"]) - int(row["entry_ticks"]))
                assert gross == cents(row[arm + "_gross"])
                assert row[arm + "_reason"] in ("time", "gap")
                row[arm] = gross - fee
            selected.append(row)
        for category in ("all", "stop", "target", "deadline"):
            sample = [r for r in selected if category == "all" or r["kind"] == category]
            delta = Counter()
            for r in sample:
                delta[r["date"]] += r["fixed"] - r["early"]
            comparisons.append(
                dict(
                    source=source,
                    delay_s=delay,
                    first=category,
                    n=len(sample),
                    early_net_usd=sum(r["early"] for r in sample) / 100,
                    hold_net_usd=sum(r["fixed"] for r in sample) / 100,
                    hold_win_count=sum(r["fixed"] > 0 for r in sample),
                    hold_minus_early_usd=sum(delta.values()) / 100,
                    positive_delta_two_largest_dates_usd=sum(
                        sorted([x for x in delta.values() if x > 0])[-2:]
                    )
                    / 100,
                )
            )
    return comparisons


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    out = parser.parse_args().out
    accounts, examples = audit_accounts()
    tables = dict(accounts=accounts, examples=examples, windows=audit_v18())
    if out is None:
        print(json.dumps(tables, indent=2))
        return
    out.mkdir(exist_ok=True, parents=True)
    for key_name, data in tables.items():
        path = out / f"evidence_{key_name}.csv"
        with path.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        print(path, len(data))


if __name__ == "__main__":
    main()
