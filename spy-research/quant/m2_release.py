"""Publish both frozen evaluation portfolios, comparators and actual sampled paths."""

from __future__ import annotations

import csv
import gzip
import json
from itertools import groupby
from pathlib import Path

from . import m2_pullback
from .m2_eval import NAMES, closed, compare, print_rows, summarize
from .m2_sim import SEGMENTS, read


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def export(path, items):
    keys = dict.fromkeys(k for t in items for k in t)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(items)


def histories(ledger, folder):
    out = []
    for day, group in groupby(closed(ledger), key=lambda x: x["date"]):
        a = read(folder / (day + ".npy"))
        for t in group:
            tape = a[
                a[:, 0].searchsorted(max(0, t["s"] - 600)) : a[:, 0].searchsorted(
                    t["exit_s"], side="right"
                ),
                :2,
            ]
            out.append(dict(t, tape=[[int(s), p] for s, p in tape.tolist()]))
    return out


def explain_trades(trades, rows, models):
    """Use the exact original decision vector and the raw directional ridge."""
    from .m2_twoside import _terms

    index = {(t["date"], t["s"]): t for t in trades}
    for row in rows:
        t = index.get((row["date"], row["s"]))
        if t is None:
            continue
        model = models["two-" + row["date"][:4]]
        terms, _, direction, group = _terms(model, row["features"], t["risk"])
        p = row["scores"]["two"]
        if direction != p["direction_r"] or t["fade"] != p["fade"] or not p["activity"]:
            raise ValueError("Signal rationale mismatch")
        contributions = sorted(
            zip(model["features"], terms, strict=True), key=lambda pair: -abs(pair[1])
        )
        t["why"] = dict(
            strength=p["activity_rank"],
            cutoff=p["activity_threshold"],
            group=group,
            contributors=contributions[:3],
            direction_r=direction,
            setup_side=row["side"],
            cash=bool(row["features"]["cash_hours"]),
        )
    if not all("why" in t for t in trades):
        raise ValueError("Missing signal rationale")


def dashboard(out, packet):
    template = Path(__file__).with_name("m2_report.html").read_text(encoding="utf-8")
    if template.count("__PAYLOAD__") != 1:
        raise ValueError("Dashboard template error")
    data = json.dumps(packet, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    (out / "report.html").write_text(template.replace("__PAYLOAD__", data), encoding="utf-8")


def release(out, days, rows, models, winner, dev, valid, base, tape, study, active, active_name):
    from .m2_study import diagnostics

    prices = Path(tape)
    v, mode = active[study]
    strict = (NAMES[winner], winner, {})
    busy = (active_name(study), v, mode)
    primary = compare(
        days,
        rows,
        2025,
        2026,
        "Evaluation",
        [strict, busy, base]
        + [(NAMES[k], k, {}) for k in ("linear", "blend", "two") if k != winner]
        + [(active_name(k), a, b) for k, (a, b) in active.items() if k != study],
    )
    print_rows(primary)
    annual = []
    for year in range(2020, 2027):
        annual.extend(
            compare(
                days, rows, year, year, "Annual", ([strict, busy] if year >= 2022 else []) + [base]
            )
        )
    baseline = compare(days, rows, 2020, 2026, "Baseline", [base])
    baseline += compare(
        days,
        rows,
        2022,
        2026,
        "Baseline",
        [(NAMES[k], k, {}) for k in ("linear", "blend", "two")]
        + [(active_name(k), a, b) for k, (a, b) in active.items()],
    )
    stress = compare(
        days,
        rows,
        2025,
        2026,
        "Stress",
        [
            (label + suffix, key, opts | extra)
            for label, key, opts in (strict, busy)
            for suffix, extra in [
                (" • extra tick", dict(extra=2.50)),
                (" • 12s delay", dict(delayed=True)),
            ]
        ],
    )

    def pullback(first, last, stage):
        dates = {d: m for d, m in days.items() if first <= int(d[:4]) <= last}
        acts = m2_pullback.simulate([r for r in rows if r["date"] in dates], prices)
        return (*summarize(dates, acts, stage, f"{first}–{last}", "Wait for pullback"), acts)

    stress.append(pullback(2025, 2026, "Stress"))
    dev.append(pullback(2022, 2023, "Development"))
    print_rows(stress + baseline)
    checks = dict(
        positive_years=all(
            r["net"] > 0
            for r, _, _ in annual
            if r["name"] == strict[0] and int(r["period"]) >= 2025
        ),
        positive_lower=primary[0][0]["low"] > 0,
        stressed=stress[0][0]["net"] > 0,
        delayed=stress[1][0]["net"] > 0,
        resolved=not primary[0][0]["unresolved"],
        sample=primary[0][0]["trades"] >= 100,
    )
    extra = dev + valid + annual + stress + baseline
    coverage = dict(
        start=min(d for d, m in days.items() if m["observed"]),
        end=max(days),
        seconds=sum(b - a for a, b in SEGMENTS) * len(days),
        samples=sum(m["samples"] for m in days.values()),
        vix_days=sum(m["vix"] for m in days.values()),
        missing=[d for d, m in days.items() if not m["observed"]],
    )
    decision = "Further quote study only" if all(checks.values()) else "Stay flat"

    def view(index):
        agg, daily, attempts = primary[index]
        return dict(
            selected=agg["name"],
            verdict="Research only" if index else decision,
            rows=[agg] + [r for r, _, _ in primary + extra if r is not agg],
            scope=(
                "Paired model • directional strength determines entry"
                if index
                else "Estimated net profit required"
                if agg["trades"]
                else "No trades passed the cost filter. Explore the separate research simulation."
            ),
            days=daily,
            trades=histories(attempts, prices),
        )

    modeldir = out / "models"
    modeldir.mkdir()
    for name, model in models.items():
        dump(modeldir / (name + ".json"), model)
    ledger = []
    for code, (_, daily, attempts) in zip(("selected", "ranked", "first"), primary):
        ledger.extend([dict(strategy=code, **t) for t in attempts])
        export(out / (code + "-days.csv"), daily)
    export(out / "ledger.csv", ledger)
    export(out / "calendar.csv", list(days.values()))
    export(
        out / "experiments.csv",
        [
            dict(experiment=i, stage=a["stage"], period=a["period"], strategy=a["name"], **t)
            for i, (a, _, actions) in enumerate(primary + extra)
            for t in actions
        ],
    )
    dump(
        out / "results.json",
        dict(
            coverage=coverage,
            checks=checks,
            decision=decision,
            portfolios=[{**r, "groups": diagnostics(t)} for r, _, t in primary + extra],
        ),
    )
    with gzip.open(out / "signals.jsonl.gz", "wt", compresslevel=5) as f:
        for row in rows:
            item = {
                k: row[k]
                for k in (
                    "date",
                    "s",
                    "kind",
                    "side",
                    "source",
                    "mark",
                    "level",
                    "risk",
                    "stop",
                    "target",
                    "horizon",
                    "features",
                )
            }
            item["scores"] = row.get("scores", {})
            for path in ("bracket", "follow", "fade"):
                r = row if path == "bracket" else row[path]
                item[path] = {
                    k: r.get(k)
                    for k in ("gross", "cost", "net", "reason", "risk", "entry_s", "exit_s")
                }
            f.write(json.dumps(item, allow_nan=False, separators=(",", ":")) + "\n")
    stages = [
        dict(
            name="2020–21 · Training",
            detail="Learn from level tests. Calibrate the scores using the next year’s outcomes.",
        ),
        dict(
            name="2022–23 · Development",
            detail="Early entries exhausted the trade budget overnight. The next model learned when to follow or fade a move.",
        ),
        dict(
            name="2024 · Selection",
            detail="All three cost filters stayed flat. The activity rule met the frequency goal and lost money.",
        ),
        dict(
            name="2025–26 · Evaluation",
            detail="The two rules were fixed before evaluation. Each year uses earlier sessions only. The research rule can take trades with negative forecasts.",
        ),
    ]
    packet = view(0) | dict(stages=stages, coverage=coverage, research=view(1))
    if study == "activity":
        explain_trades(packet["research"]["trades"], rows, models)
    dashboard(out, packet)
    print("Checks", checks, flush=True)
