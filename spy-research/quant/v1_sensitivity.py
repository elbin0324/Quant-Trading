"""Post-design diagnostics on fixed calls and risk units. Never fit a replacement model."""

import csv
import gzip
import json
from collections import defaultdict
from math import ceil, fsum
from pathlib import Path

import numpy as np

from .output import digest, dump, save
from .sp_study import money, spy_cash
from .v1 import render, write_csv
from .v1_eval import LABEL
from .v1_exits import REASONS, mark_exits
from .v1_fit import score
from .v1_panel import HORIZON, POLICIES, STOPS, TARGETS, build
from .v1_snapshot import _summary, replay


def compare_exits(groups, source):
    """Apply the same price-path test to all exit controls on one pass of the archive."""
    records = []
    tags = []
    for key, group in groups.items():
        records.extend(group)
        tags.extend([key] * len(group))
    _, rows = replay(records, source)
    summary = {}
    for key in groups:
        matched = [row for name, row in zip(tags, rows, strict=True) if name == key]
        summary[key] = _summary(matched)
    return summary, [dict(variant=k, **r) for k, r in zip(tags, rows, strict=True)]


def schedules(trades, variants):
    sets = {}
    for v in variants:
        if v["reason"] == "missing" or v["variant"] in ("Double friction", "Target first"):
            continue
        sets.setdefault(v["variant"], []).append(v)
    for j, policy in enumerate(POLICIES):
        q = []
        for tr in trades:
            r = float(tr["risk"]) * 100
            a = 2 * j
            q.append(
                tr
                | dict(
                    horizon=int(HORIZON[a]),
                    policy=policy,
                    stop_cents=ceil(STOPS[a] * r - 1e-9) if j < 2 else None,
                    target_cents=ceil(TARGETS[a] * r - 1e-9) if j < 2 else None,
                )
            )
        sets["Matched " + policy] = q
    return sets


def secondary(out, source):
    with (out / "trades.csv").open() as f:
        trades = list(csv.DictReader(f))
    with (out / "policies.csv").open() as f:
        variants = list(csv.DictReader(f))
    sets = schedules(trades, variants)
    summaries, rows = compare_exits(sets, source / "spy-seconds.csv")
    # Matched exit rows have primary minute net in their submitted schedule.
    # Report only their snapshot results, avoiding a misleading minute comparison.
    for k, s in summaries.items():
        if k.startswith("Matched "):
            for key in ("minute_net", "difference", "unmatched_minute_net"):
                s.pop(key)
    return summaries, rows


def fixed_trades(trades, days):
    """Freeze direction, entry time, distances and horizon. Replace all execution prices."""
    rows = []
    for r in trades:
        day = r["date"]
        if day not in days:
            continue
        side = int(r["side"])
        k = int(r["entry_at"]) - 1
        marks = mark_exits(
            days[day],
            [k],
            side,
            float(r["stop_cents"] or "inf"),
            float(r["target_cents"] or "inf"),
            int(r["horizon"]),
        )
        row = dict(
            date=day,
            time=r["time"],
            policy=r["policy"],
            side=side,
            original_reason=r["reason"],
            original_net=float(r["net"]),
            reason=REASONS[int(marks.reason[0])],
        )
        if marks.valid[0]:
            row.update(spy_cash(marks.entry_px[0], marks.exit_px[0], side))
            row["change"] = money(row["net"] - row["original_net"])
        rows.append(row)
    return rows


def alternate(out, source):
    """After observing a discrepancy, rerun the saved models with replacement inputs."""
    from dataclasses import fields

    from .v1_alternate import alternate_days
    from .v1_eval import evaluate
    from .v1_exits import ExitMarks
    from .v1_panel import load

    path = source / "spy-2026-sources" / "alpaca.parquet"
    alt = alternate_days(path)
    start, end = min(alt), max(alt)
    days, paths = load(source, end=end)
    dates = {d: v for d, v in days.items() if "2022-11" <= d < start}
    dates.update(alt)
    p = build(dates, paths)
    # History from late 2022 is warmup only. No original bars replace a missing alternative price.
    index = p.dates >= start
    for key in ("dates", "t", "spot", "risk", "chart", "gamma", "info"):
        setattr(p, key, getattr(p, key)[index])
    for source_marks in ("marks", "delayed"):
        m = getattr(p, source_marks)
        setattr(
            p, source_marks, ExitMarks(**{f.name: getattr(m, f.name)[index] for f in fields(m)})
        )
    p.audit = {k: v for k, v in p.audit.items() if k >= start}
    scores = np.full((len(p.dates), 4, 6), np.nan)
    for year in sorted({x[:4] for x in p.audit}):
        mask = np.char.startswith(p.dates, year)
        with gzip.open(out / "models" / f"{year}.json.gz", "rt") as f:
            model = json.load(f)
        if model["schema"] != p.schema or model["asof"] >= year or str(model["year"]) != year:
            raise ValueError("Incorrect year or schema for fixed-model sensitivity")
        scores[mask] = np.stack(score(model, p.chart[mask], p.gamma[mask]), axis=1)
    other, variants, _ = evaluate(p, scores)
    with (out / "trades.csv").open() as f:
        trades = list(csv.DictReader(f))
    rows = fixed_trades(trades, alt)
    valid = [r for r in rows if r["reason"] != "missing"]
    originals = {(r["date"], r["time"], r["side"], r["policy"]) for r in valid}
    compare_trades = variants[LABEL][1]
    same = sum((r["date"], r["time"], r["side"], r["policy"]) in originals for r in compare_trades)
    primary = {
        "scheduled": len(rows),
        "matched": len(valid),
        "original_net": money(fsum(r["original_net"] for r in valid)),
        "alternate_net": money(fsum(r["net"] for r in valid)),
        "changed_reason": sum(r["reason"] != r["original_reason"] for r in valid),
        "same_action_count": same,
    }
    net_original = defaultdict(float)
    with (out / "policies.csv").open() as f:
        for tr in csv.DictReader(f):
            if start <= tr["date"] <= end and tr["net"]:
                net_original[tr["variant"]] += float(tr["net"])
    compact = [
        dict(
            name=v["name"],
            trades=v["trades"],
            net=v["net"],
            original=money(net_original[v["name"]]),
            unresolved=v["unresolved"],
        )
        for v in other["variants"]
    ]
    report = dict(
        input_sha256=digest(path),
        start=start,
        end=end,
        fixed=primary,
        stats=other["stats"],
        years=other["years"],
        variants=compact,
    )
    return report, rows, compare_trades


def dashboard(run, out):
    """Annotate the baseline review with post-hoc data checks. Leave the primary run intact."""
    html = (run / "report.html").read_text(encoding="utf-8")
    marker = '<script type="application/json" id="payload">'
    d = json.JSONDecoder().raw_decode(html.split(marker, 1)[1])[0]
    d["feed"] = json.loads((out / "checks.json").read_text(encoding="utf-8"))
    with (out / "fixed-entries.csv").open(encoding="utf-8") as source:
        conflicts = {
            (r["date"], r["time"]): dict(net=float(r["net"]), reason=r["reason"])
            for r in csv.DictReader(source)
            if r["reason"] not in ("missing", r["original_reason"])
        }
    for trade in d["charts"]:
        key = (trade["date"], trade["time"])
        if key in conflicts and not d.get("chart_note"):
            trade["audit"] = conflicts[key]
    d["headline"] += f" A second SPY feed disagreed on {len(conflicts)} exits."
    save(out / "report.html", render(d))
    save(
        out / "sha256.json",
        dump({f.name: digest(f) for f in sorted(out.iterdir()) if f.name != "sha256.json"}),
    )


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a fresh output directory")
    summaries, snaps = secondary(args.run, args.data)
    report, rows, rerun = alternate(args.run, args.data)
    args.out.mkdir(parents=True, exist_ok=False)
    save(args.out / "checks.json", dump(dict(seconds=summaries, alternate=report)))
    write_csv(args.out / "fixed-entries.csv", rows)
    write_csv(args.out / "rescored.csv", rerun)
    for r in snaps:
        if r["variant"].startswith("Matched "):
            r["minute_net"] = r["difference"] = None
    write_csv(args.out / "all-snapshots.csv", snaps)
    dashboard(args.run, args.out)
    print(args.out / "report.html")


if __name__ == "__main__":
    main()
