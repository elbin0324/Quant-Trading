"""Reconcile the ledgers and render a portable quantitative review."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np

from .m3_analysis import exits
from .m3_evaluate import read_json

LABELS = {
    "full": "Positive forecast + rank",
    "activity": "Rank only",
    "no_memory": "No history",
    "count_only": "Test count only",
    "no_context": "No volume or options fields",
    "no_walls": "No options fields",
    "linear": "Linear alone",
    "extra": "Extra tick per fill",
    "delay": "Double delays",
}


def dollars(x):
    return f"{x:,.2f}".replace("-", "−")


def metrics(rows):
    net = sum(r["net"] for r in rows)
    gross = sum(r["gross"] for r in rows)
    path = np.cumsum([0.0] + [r["net"] for r in rows])
    return dict(
        n=len(rows),
        days=len({r["date"] for r in rows}),
        gross=gross,
        net=net,
        cost=gross - net,
        drawdown=max(np.maximum.accumulate(path) - path),
        mean=net / len(rows) if rows else 0,
    )


def interval(rows, days, other=()):
    values = Counter()
    for weight, table in ((1, rows), (-1, other)):
        for t in table:
            values[t["date"][:7]] += weight * t["net"]
    sizes = Counter(d[:7] for d in days)
    months = sorted(sizes)
    draw = np.random.default_rng(3107).integers(0, len(months), size=(5000, len(months)))
    sim = np.array([values[m] for m in months])[draw].sum(1) / np.array([sizes[m] for m in months])[
        draw
    ].sum(1)
    low, high = np.percentile(sim, [2.5, 97.5])
    return f"{dollars((sum(values.values()) / len(days)))} [{dollars(low)}, {dollars(high)}]"


def review(stats, ledgers, details, minute):
    t = stats["totals"]
    days = stats["days"]
    activity, primary = ledgers["activity"], ledgers["full"]
    a, f = metrics(activity), metrics(primary)
    obs = sum(x["days"] for y, x in stats["byyear"].items() if y > "2020")
    out = [
        "# Model 3 · ES signals with one simulated MES",
        "",
        f"**Research only.** From {days[0]} to {days[-1]}, the positive-forecast rule closed {f['n']:,} trades for {dollars(f['net'])} USD. Removing the positive-forecast requirement produced {a['n']:,} trades, or {a['n'] / len(days):.2f} per scheduled session. Gross P&L was {dollars(a['gross'])} USD, costs {dollars(a['cost'])} USD and net P&L {dollars(a['net'])} USD.",
        "",
        f"**Coverage.** {obs:,} of {len(days):,} scheduled evaluation sessions had observations. The other {len(days) - obs} count as idle. The study used 2020 for warm-up and initial calibration. Each quarter used only earlier outcomes. Earlier prototypes have already examined these years. No independent live validation.",
        "",
        "## Fixed policy comparisons",
        "",
        "All dollar figures use one MES contract. The first row requires positive expected profit. Every other row uses a historical rank cutoff alone. Drawdown runs from a prior closed-equity peak. Net per day includes idle sessions. Brackets show the middle 95% of 5,000 whole-month resamples with a fixed random seed and unchanged fitted forecasts.",
        "",
        "| Rule | Fills | Active days | Gross | Costs | Net | Drawdown | Net per day [95%] | Unresolved |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, rows in ledgers.items():
        m = metrics(rows)
        out.append(
            f"| {LABELS[name]} | {m['n']:,} | {m['days']:,} | {dollars(m['gross'])} | {dollars(m['cost'])} | {dollars(m['net'])} | {dollars(m['drawdown'])} | {interval(rows, days)} | {stats['unresolved'].get(name, 0)} |"
        )
    out += [
        "",
        "## What did the extra information buy?",
        "",
        "The [reaction study](m3-reaction.md) separately predicts the next eligible setup. The [execution diagnosis](m3-diagnosis.md) separates directional movement, exit prices and costs. The [two worked examples](m3-examples.md) show the exact prior visits and alternative exits.",
        "",
        "Each line compares the full rank-only policy with a refitted alternative on the same calendar. Positive values favor keeping the extra inputs. The candidate map is shared. For example, removing option predictors still allows an options wall to define a zone. These comparisons do not isolate the value of an entire data feed. Intervals ignore model search, training uncertainty and dependence across month boundaries.",
        "",
        "| Full rank-only minus alternative | USD per scheduled day [95%] |",
        "| --- | ---: |",
    ]
    for name in ("count_only", "no_memory", "no_walls", "no_context", "linear"):
        out.append(f"| {LABELS[name]} | {interval(activity, days, ledgers[name])} |")
    out += [
        "",
        "## Where did it trade?",
        "",
        "| Period | Sessions observed / scheduled | Positive fills | Positive net | Rank fills | Rank gross | Rank net | Median hold |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for year in sorted({d[:4] for d in days}):
        filt = [r for r in activity if r["date"].startswith(year)]
        annual = metrics(filt)
        gated = metrics([r for r in primary if r["date"].startswith(year)])
        hold = str(median(r["hold_s"] for r in filt)) + "s" if filt else "—"
        out.append(
            f"| {year} | {stats['byyear'][year]['days']} / {sum(d.startswith(year) for d in days)} | {gated['n']} | {dollars(gated['net'])} | {annual['n']} | {dollars(annual['gross'])} | {dollars(annual['net'])} | {hold} |"
        )
    counts = Counter(r["date"] for r in activity)
    out += [
        "",
        "In the rank-only simulation, "
        + ", ".join(
            f"{sum(counts[d] == n for d in days):,} days had {n} fill{'s' if n != 1 else ''}"
            for n in range(4)
        )
        + ".",
        "",
        "## Which entries looked promising?",
        "",
        "Take the preferred exit at each decision time before screening for profitability, other positions, daily limits or cooldowns. These are overlapping observations. The last two columns show the actual rank-only simulation after those constraints. Canceled and unresolved actions have no realized trade to include in these averages.",
        "",
        "| Condition | Observations | Mean forecast | Gross per fill | Net per fill | Rank fills | Rank net |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key in (
        "magnet",
        "anticipate",
        "reject",
        "break",
        "retest",
        "overall",
        "ranked",
        "below cutoff",
        "memory",
        "no memory",
        "repeated",
        "MA in zone",
        "wall in zone",
        "wall data",
        "no wall data",
        "cash",
        "outside cash",
    ):
        if key not in stats["study"]:
            continue
        obs = stats["study"][key]
        n = obs["count"]
        selected = []
        for r in activity:
            info = details[r["id"]]
            cash = 55800 <= r["s"] < 79200
            if key in (
                "overall",
                "ranked",
                r["family"],
                "cash" if cash else "outside cash",
                "memory" if info["recent"] else "no memory",
                "repeated" if len(info["recent"]) >= 2 else "",
                "wall data" if info["wall"] else "no wall data",
                "wall in zone" if any(k.endswith("wall") for k, _ in info["members"]) else "",
                "MA in zone"
                if any(k.startswith(("ema_", "sma_")) for k, _ in info["members"])
                else "",
            ):
                selected.append(r)
        out.append(
            f"| {key} | {n:,} | {dollars(obs['forecast'] / n)} | {dollars(obs['gross'] / n)} | {dollars(obs['net'] / n)} | {len(selected)} | {dollars(metrics(selected)['net'])} |"
        )
    slopes = [r["cal_slope"] for r in stats["forecasts"]]
    out += [
        "",
        f"Calibration gave the raw return forecast a zero slope in {slopes.count(0)} of {len(slopes)} quarters. The median slope was {median(slopes):.3f}. With zero slope the model can still rank a plan highly because fixed fees consume a smaller fraction of a wide stop. That alone says nothing about directional skill.",
        "",
        exits(activity),
        "",
        "## What changed on the other feeds?",
        "",
    ]
    s = stats["seconds"]
    h = stats["allseconds"]
    out += [
        f"Across {s['sessions']} full-calendar dates with partial one-second coverage, {s['paired']:,} of {s['samples']:,} observed ES seconds had a paired MES close. Of {s.get('activity', 0)} completed rank-only ES trades, {s['fills']} could be compared on both paths. Their ES net was {dollars(s['es_net'])} USD and their MES net was {dollars(s['mes_net'])} USD. At {h.get('fills', 0)} matched signals before filtering, ES net was {dollars(h.get('es_net', 0))} USD and MES net was {dollars(h.get('mes_net', 0))} USD. These latter actions overlap. Only timestamps with both prices are available for MES, and selection and cooldowns follow ES. No live spread, queue or signed order flow was observed.",
        "",
        f"The separate [minute study](m3-minute.md) runs from {minute['start']} to {minute['end']}. Its {minute['n']:,} simple five-minute holds averaged {dollars(minute['net'] / minute['n'])} USD after costs. This series cannot recover intraminute stop ordering.",
        "",
        "## Scope and limitations",
        "",
        f"Across training and evaluation, {t['samples']:,} observed snapshots on {t['days']:,} dates produced {t['opportunities']:,} decision times and {t['actions']:,} bracket alternatives. {t['memory_events']:,} decisions included an earlier visit to the area. {t['volume_events']:,} had a last-complete-minute volume comparison. The clock incorporated {t['bar']:,} matched archival minutes, {t['proxy']:,} sampled activity estimates and {t['missing']:,} minutes without usable volume.",
        "",
        f"Options maps existed on {t['wall_days']:,} dates and at {t['wall_events']:,} decision times. {t['wall_focus']:,} decisions used a frozen area containing a wall. A frozen area can outlast the current map. Prior-date SPY chains are repriced every five cash minutes. They reveal neither intraday position changes nor dealer exposure signs. In 2026 only 17 dates have maps and none overlap the one-second sample.",
        "",
        "Quotes typically arrive about every three seconds in the long replay. A rapid sweep, target or stop can pass between observations. Secondary bars, SPY option books and VIX readings can have publication delays or revisions. The independent minute archive ends in July 2026. Later sessions use sampled activity and lose daily references once stale. Contract identification, especially across rolls, is uncertain. These figures cannot establish tradability.",
        "",
        "[Frozen decisions](m3-protocol.md) · [Levels](m3-levels.md) · [Fit](m3-fit.md) · [Exits](m3-exits.md) · [Research](m3-research.md) · [Reproduce](m3-run.md)",
    ]
    return "\n".join(out) + "\n"


def render(dst=Path("artifacts/model3"), docs=Path("docs")):
    stats = read_json(dst / "stats.json")
    ledgers = read_json(dst / "ledgers.json.gz")
    details = read_json(dst / "detail.json.gz")
    raw = read_json(dst.parent / "m3minute.json")["m3bars"]
    minute = dict(
        start=raw["first"], end=raw["last"], n=raw["total"]["trades"], net=raw["total"]["net"]
    )
    t = stats["totals"]
    summary = review(stats, ledgers, details, minute)
    (docs / "m3-results.md").write_text(summary)
    compact = {
        name: [
            {
                k: v
                for k, v in r.items()
                if (name in ("full", "activity") or k in ("date", "gross", "cost", "net"))
                and k
                not in {
                    "alternate",
                    "post60_mfe_pts",
                    "post60_mae_pts",
                    "post300_mfe_pts",
                    "post300_mae_pts",
                }
            }
            for r in rows
        ]
        for name, rows in ledgers.items()
    }
    coverage = dict(
        scheduled=stats["scheduled"],
        observed=t["days"],
        samples=t["samples"],
        volume_pct=t["volume_events"] * 100 / t["opportunities"],
        wall_days=t["wall_days"],
        first=stats["first"],
        last=stats["last"],
        features=stats["features"],
        actions=t["actions"],
    )
    data = dict(
        policies=compact,
        days=stats["days"],
        unresolved=stats["unresolved"],
        coverage=coverage,
        details=details,
        seconds=stats["seconds"],
        minute=minute,
    )
    text = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    source = Path(__file__).with_name("m3_report.html").read_text()
    if source.count("__M3_JSON__") != 1:
        raise ValueError("Expect exactly one JSON placeholder")
    (dst / "report.html").write_text(source.replace("__M3_JSON__", text))
    files = {
        p.relative_to(dst).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(dst.rglob("*"))
        if p.is_file() and p.name != "sha256.json"
    }
    (dst / "sha256.json").write_text(json.dumps(files, indent=2) + "\n")


if __name__ == "__main__":
    render()
