"""Reconcile a published Model 1 archive without market data or research dependencies."""

import argparse
import csv
import gzip
import hashlib
import json
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from math import fsum, isclose, isfinite
from pathlib import Path

POLICIES = {"Quick": 3, "Runner": 8, "Timed": 5}
FORECASTS = [f"{policy}_{side}" for policy in POLICIES for side in ("long", "short")]
CUTS = (-2, 0, 1, 5)
CORE = {
    "calendar.csv",
    "decisions.csv.gz",
    "policies.csv",
    "report.html",
    "results.json",
    "snapshots.csv",
    "trades.csv",
    "unresolved.csv",
}


def check(condition, label):
    if not condition:
        raise ValueError(f"Failed reconciliation of {label}")


def compare(record, label, **expected):
    for key, value in expected.items():
        actual = record[key]
        if isinstance(value, float) and actual is not None:
            if isfinite(value) and isclose(float(actual), value, rel_tol=0, abs_tol=1e-8):
                continue
        elif actual == value:
            continue
        raise ValueError(f"{label} {key}: expected {value}, found {actual}")


def money(x):
    return float(Decimal(str(round(x, 8))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def total(rows, key):
    return fsum(float(r[key]) for r in rows)


def clock(minute):
    hour, minute = divmod(570 + minute, 60)
    return f"{hour:02d}:{minute:02d}"


def manifest(out):
    hashes = json.loads((out / "sha256.json").read_text(encoding="utf-8"))
    for name, expected in hashes.items():
        path = Path(name)
        check(
            name
            and not path.anchor
            and ".." not in path.parts
            and path.as_posix() == name
            and "\\" not in name
            and (out / path).resolve().is_relative_to(out.resolve()),
            f"manifest path {name!r}",
        )
        with (out / path).open("rb") as stream:
            check(hashlib.file_digest(stream, "sha256").hexdigest() == expected, f"hash of {name}")
    check(CORE <= hashes.keys(), "manifest coverage")
    return hashes


def models(out, hashes, report, calendar):
    folds = report["folds"]
    check(
        [f["year"] for f in folds] == list(range(2017, int(report["end"][:4]) + 1)), "model years"
    )
    for fold in folds:
        year = fold["year"]
        name = f"models/{year}.json.gz"
        check(name in hashes, name)
        with gzip.open(out / name) as file:
            model = json.load(file)
        check(date.fromisoformat(fold["asof"]).year < year, f"{year} training cutoff")
        compare(
            model,
            name,
            year=year,
            asof=fold["asof"],
            schema=report["schema"],
            chart_slope=fold["chart_slope"],
            combined_slope=fold["combined_slope"],
        )
        if year >= 2020:
            sessions = [r for r in calendar if r["date"].startswith(str(year))]
            compare(
                fold,
                name,
                decisions=sum(int(r["decisions"]) for r in sessions),
                book_decisions=sum(int(r["decisions"]) for r in sessions if r["chain"]),
            )


def summary(stats, days, rows, label):
    daily = dict.fromkeys(days, 0.0)
    trades = [r for r in rows if r["reason"] != "missing"]
    for r in trades:
        daily[r["date"]] += float(r["net"])
    equity = peak = drawdown = 0
    for value in daily.values():
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    active = {r["date"] for r in trades}
    compare(
        stats,
        label,
        days=len(daily),
        trades=len(trades),
        unresolved=len(rows) - len(trades),
        net=total(trades, "net"),
        gross=total(trades, "gross"),
        drawdown=drawdown,
        worst_day=min(daily.values()),
        active_days=len(active),
        active_months=len({day[:7] for day in active}),
        with_options=sum(r["has_book"] == "True" for r in trades),
        ambiguous=sum(r["both"] == "True" for r in trades),
    )
    return daily


def check_trade(r, variant):
    t = int(r["minute"])
    side = int(r["side"])
    entry = t + (2 if variant == "One minute later" else 1)
    horizon = POLICIES[r["policy"]]
    label = f"{variant} {r['date']} {r['time']}"
    check(side in (-1, 1) and t in range(35, 376, 2), label)
    action = 2 * list(POLICIES).index(r["policy"]) + (side == -1)
    compare(r, label, time=clock(t), entry_at=str(entry), action=str(action), horizon=str(horizon))
    if variant != "30-minute diagnostic":
        check(float(r["expected"]) >= 1, f"{label} forecast hurdle")
    if r["reason"] == "missing":
        return
    exit_at = int(r["exit_at"])
    check(entry <= exit_at <= entry + horizon, f"{label} exit minute")
    check(r["reason"] in ("time", "stop", "target"), f"{label} exit")
    if r["reason"] == "time":
        check(exit_at == entry + horizon, f"{label} horizon")
    else:
        check(r["policy"] != "Timed", f"{label} bracket")
    impact = 4.0 if variant == "Double friction" else 2.0
    sale = float(r["exit"] if side == 1 else r["entry"])
    fees = money(2.0206 + 0.00206 * sale)
    gross = money(side * (float(r["exit"]) - float(r["entry"])) * 100 + impact)
    compare(
        r,
        label,
        entry_time=clock(entry),
        exit_time=clock(exit_at),
        gross=gross,
        impact=impact,
        fees=fees,
        net=gross - impact - fees,
    )


def ledger(rows, variant):
    # The publisher appends unresolved attempts at the end of each variant.
    state = {}
    for r in sorted(rows, key=lambda t: (t["date"], int(t["minute"]))):
        check_trade(r, variant)
        day = r["date"]
        attempts, free, pnl = state.get(day, (0, 0, 0))
        check(attempts < 8 and int(r["minute"]) >= free, f"{variant} spacing or cap {day}")
        # The optimistic revaluation holds the original schedule fixed.
        check(variant == "Target first" or pnl > -150, f"{variant} loss halt {day}")
        if r["reason"] == "missing":
            free = 390
        else:
            free = int(r["exit_at"]) + 2
            pnl = round(pnl + float(r["net"]), 2)
        state[day] = attempts + 1, free, pnl


def decisions(stream, calendar, rows, report):
    """Replay the primary eligibility rules over every clock, including non-trades."""
    by_clock = {(r["date"], r["time"]): r for r in rows}
    check(len(by_clock) == len(rows), "duplicate signals")
    counts, predicted, actual = Counter(), Counter(), Counter()
    opportunities = count = 0
    for session in calendar:
        day = session["date"]
        n = int(session["decisions"])
        minutes = int(session["minutes"])
        check(
            0 <= minutes <= 390
            and n == (0 if session.get("reason") else len(range(35, min(375, minutes) + 1, 2))),
            f"{day} clock count",
        )
        check(not session["chain"] or session["chain"] < day, f"{day} options cutoff")
        attempts = free = pnl = 0
        for t in range(35, 35 + n * 2, 2):
            time = clock(t)
            label = f"{day} {time}"
            r = next(stream, None)
            check(r is not None, f"missing decision {label}")
            count += 1
            values = [float(r[k]) for k in FORECASTS]
            risk = float(r["risk"])
            check(all(map(isfinite, values)) and isfinite(risk) and risk > 0, f"{label} forecast")
            best = max(values)
            action = str(values.index(best))
            compare(
                r, label, date=day, time=time, book=str(int(bool(session["chain"]))), action=action
            )
            gross = r["realized_gross"]
            if gross:
                check(isfinite(float(gross)), f"{label} outcome")
                band = bisect_right(CUTS, best)
                counts[band] += 1
                predicted[band] += best
                actual[band] += float(gross)
            opportunities += best >= 1
            status = "below" if best < 1 else "blocked"
            if best >= 1 and t >= free and attempts < 8 and pnl > -150:
                trade = by_clock.pop((day, time), None)
                check(trade is not None, f"{label} eligible trade")
                compare(
                    trade,
                    label,
                    action=action,
                    expected=best,
                    risk=risk,
                    has_book=str(bool(session["chain"])),
                )
                attempts += 1
                status = trade["reason"]
                if status == "missing":
                    check(not gross, f"{label} unresolved")
                    free = 390
                else:
                    check(bool(gross), f"{label} missing outcome")
                    compare(trade, label, gross=money(float(gross)))
                    free = int(trade["exit_at"]) + 2
                    pnl = round(pnl + float(trade["net"]), 2)
            compare(r, label, status=status)
    check(next(stream, None) is None and not by_clock, "unmatched decisions or trades")
    compare(
        report["stats"],
        "decisions",
        opportunities=opportunities,
        decisions=count,
        coverage=count / (171 * len(calendar)),
    )
    bounds = (None, *CUTS, None)
    for band, i in zip(report["bands"], sorted(counts), strict=True):
        n = counts[i]
        compare(
            band,
            "forecast band",
            lower=bounds[i],
            upper=bounds[i + 1],
            count=n,
            mean_predicted_net=predicted[i] / n,
            mean_realized_gross=actual[i] / n,
        )
    return count


def exits(report, rows):
    for name, stat, matched in zip(POLICIES, report["exits"], report["matched_exits"], strict=True):
        group = [r for r in rows if r["policy"] == name]
        counts = Counter(r["reason"] for r in group)
        complete = [r for r in group if r["reason"] != "missing"]
        compare(
            stat,
            name,
            name=name,
            trades=len(complete),
            stops=counts["stop"],
            targets=counts["target"],
            timed=counts["time"],
            unresolved=counts["missing"],
            gross=total(complete, "gross"),
            net=total(complete, "net"),
            both=sum(r["both"] == "True" for r in complete),
        )
        # Alternative paths are only published in aggregate.
        compare(
            matched,
            f"matched {name}",
            name=name,
            trades=matched["stops"] + matched["targets"] + matched["timed"],
        )
        check(
            matched["trades"] + matched["unresolved"]
            == sum(r.get("missing") != "entry" for r in rows),
            f"matched {name} coverage",
        )


def snapshot_summary(stats, rows):
    matched = [r for r in rows if r["status"] == "matched"]
    other = [r for r in rows if r["status"] != "matched"]
    window = sum(r["status"] != "outside_window" for r in rows)
    compare(
        stats,
        "snapshots",
        scheduled=len(rows),
        in_window=window,
        matched=len(matched),
        unmatched=len(other),
        coverage=len(matched) / len(rows) if rows else None,
        window_coverage=len(matched) / window if window else None,
        statuses=dict(Counter(r["status"] for r in rows)),
        exits=dict(Counter(r["reason"] for r in matched)),
        unmatched_minute_net=total(other, "minute_net") if other else None,
        **{
            k: total(matched, k) if matched else None
            for k in ("minute_net", "snapshot_net", "difference")
        },
    )


def snapshots(stats, rows, trades):
    keys = ("date", "policy", "side", "entry_at", "horizon", "stop_cents", "target_cents")
    for r, t in zip(rows, trades, strict=True):
        compare(
            r,
            "snapshot trade",
            **{k: t[k] for k in keys},
            minute_net=float(t["net"]),
            matched=str(r["status"] == "matched"),
        )
        if r["status"] == "matched":
            net = float(r["snapshot_gross"]) - float(r["impact"]) - float(r["fees"])
            compare(r, "snapshot cash", snapshot_net=net, difference=net - float(t["net"]))
    check({r["date"][:4] for r in rows} <= stats["years"].keys(), "snapshot years")
    snapshot_summary(stats, rows)
    for year, group in stats["years"].items():
        snapshot_summary(group, [r for r in rows if r["date"].startswith(year)])


def validate(out):
    def read(name):
        with (out / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream, strict=True))

    hashes = manifest(out)
    report = json.loads((out / "results.json").read_text(encoding="utf-8"))
    calendar = read("calendar.csv")
    days = [r["date"] for r in calendar]
    check(days == sorted(set(days)) == sorted(report["daily"]), "calendar")
    compare(report, "calendar", start=days[0], end=days[-1])
    models(out, hashes, report, calendar)
    trades, gaps = read("trades.csv"), read("unresolved.csv")
    rows = trades + gaps
    check(
        all(r["reason"] != "missing" for r in trades)
        and all(r["reason"] == "missing" for r in gaps),
        "unresolved ledger",
    )
    stats = report["stats"]
    daily = summary(stats, days, rows, "total")
    compare(
        stats,
        "main ledger",
        expected_selected=money(total(trades, "expected")),
        net_with_book=total([r for r in trades if r["has_book"] == "True"], "net"),
        net_without_book=total([r for r in trades if r["has_book"] == "False"], "net"),
    )
    for r in calendar:
        day = r["date"]
        compare(r, day, net=daily[day])
        compare(report["daily"], "daily", **{day: daily[day]})
    for year, stat in zip(sorted({d[:4] for d in days}), report["years"], strict=True):
        sessions = [r for r in calendar if r["date"].startswith(year)]
        compare(
            stat,
            year,
            year=year,
            observed_days=sum(int(r["decisions"]) > 0 for r in sessions),
            gamma_days=sum(bool(r["chain"]) for r in sessions),
            decisions=sum(int(r["decisions"]) for r in sessions),
        )
        summary(
            stat,
            [r["date"] for r in sessions],
            [r for r in rows if r["date"].startswith(year)],
            year,
        )
    variants = defaultdict(list)
    for row in read("policies.csv"):
        variants[row.pop("variant")].append(row)
    for r, t in zip(variants["Integrated"], rows, strict=True):
        check(t.items() <= r.items(), "primary ledger")
    for stat in report["variants"]:
        name = stat["name"]
        group = variants.pop(name, [])
        ledger(group, name)
        summary(stat, days, group, name)
    check(not variants, "unreported variants")
    exits(report, rows)
    snapshots(report["snapshot"], read("snapshots.csv"), trades)
    with gzip.open(out / "decisions.csv.gz", "rt", encoding="utf-8", newline="") as stream:
        return decisions(csv.DictReader(stream, strict=True), calendar, rows, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        count = validate(args.path)
    except (OSError, EOFError, csv.Error, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc))
    print(f"Verified hashes, annual models, ledgers, snapshots and {count:,} decision times.")


if __name__ == "__main__":
    main()
