"""Build a local SPY research report. No broker, API keys, or trading permissions."""

import argparse
import csv
import gzip
import io
import json
from collections import defaultdict
from math import fsum
from pathlib import Path

import numpy as np

from .output import digest, dump, save
from .sp_setup import clock
from .sp_study import money
from .v1_eval import LABEL, evaluate
from .v1_fit import walk
from .v1_panel import INPUTS, POLICIES, SIDES, build, load
from .v1_snapshot import replay

SOURCES = (*INPUTS, "spy-seconds.csv")


def write_csv(path, rows, empty=("date", "time", "side", "policy", "net")):
    fields = list(dict.fromkeys(k for r in rows for k in r)) or list(empty)
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fields)
    writer.writeheader()
    writer.writerows(rows)
    save(path, buf.getvalue())


def compressed(path, obj):
    body = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()
    path.write_bytes(gzip.compress(body, compresslevel=5, mtime=0))


def charts(panel, days, trades, net):
    """Show all trades in typical runs. Cap diagnostic replays without P&L selection."""
    years = defaultdict(list)
    for r in trades:
        years[r["date"][:4]].append(r)
    examples = []
    for year, items in years.items():
        for index in np.linspace(0, len(items) - 1, min(len(items), 200), dtype=int):
            trade = items[index]
            i = trade["signal_row"]
            a = max(trade["minute"] - 26, 0)
            b = min(len(days[trade["date"]]), trade["exit_at"] + 6)
            bars = days[trade["date"]]
            candles = [[clock(j), *bars[j, :4].tolist(), int(bars[j, 4])] for j in range(a, b)]
            chart = dict(zip(panel.schema[0], panel.chart[i], strict=True))
            opt = {
                k: (float(v) if np.isfinite(v) else None)
                for k, v in zip(panel.schema[2], panel.info[i], strict=True)
            }

            def level(k):
                return trade["spot"] / (1 + chart[k] / 10000)

            features = {
                label: float(chart[k])
                for k, label in (
                    ("reclaim", "Reclaim"),
                    ("sweep", "Sweep"),
                    ("retest", "Retest"),
                    ("breakout", "Breakout"),
                    ("pressure", "Close pressure"),
                    ("volume_rank", "Volume rank"),
                    ("move3", "3 min move, bp"),
                )
            }
            actions = [
                dict(name=POLICIES[k // 2], side=int(s), expected=float(net[i, k]))
                for k, s in enumerate(SIDES)
            ]
            examples.append(
                dict(
                    **trade,
                    **opt,
                    signal_i=trade["minute"] - 1 - a,
                    entry_i=trade["entry_at"] - a,
                    exit_i=trade["exit_at"] - a,
                    candles=candles,
                    vwap=level("vwap"),
                    level_high=level("or_high"),
                    level_low=level("or_low"),
                    actions=actions,
                    features=features,
                )
            )
    return examples


def decisions(path, panel, net, ledger, unresolved):
    """Emit all clocks, including rejected opportunities. Gross realized values are ex post."""
    chosen = {r["signal_row"]: r["reason"] for r in ledger + unresolved}
    header = ["date", "time", "book", "risk", "action", "status", "realized_gross"]
    header += [name + "_" + side for name in POLICIES for side in ("long", "short")]
    best = net.argmax(axis=1)
    y = panel.outcomes
    with (
        path.open("wb") as target,
        gzip.GzipFile(fileobj=target, mode="wb", mtime=0, compresslevel=3) as stream,
    ):
        stream.write((",".join(header) + "\n").encode())
        for i in np.flatnonzero(panel.dates >= "2020"):
            k = best[i]
            val = y[i, k] * 100 * panel.risk[i]
            field = f"{val:.8f}" if np.isfinite(val) else ""
            status = chosen.get(i, "below" if net[i, k] < 1 else "blocked")
            base = f"{panel.dates[i]},{clock(int(panel.t[i]))},{int(np.isfinite(panel.gamma[i, 0]))},{panel.risk[i]:.10f},{k},{status},{field},"
            stream.write((base + ",".join(f"{n:.9f}" for n in net[i]) + "\n").encode())


def diagnostics(panel, data, results, net, snap):
    trades = results[LABEL][1]
    s = data["stats"]
    daily = data["daily"]
    suspect = {d: v for d, v in daily.items() if d >= "2026-12-14"}
    s["excluding_flagged_volume"] = money(s["net"] - fsum(suspect.values()))
    valid = panel.dates >= "2020"
    actual = panel.outcomes * panel.risk[:, None] * 100
    k = net.argmax(axis=1)
    rows = np.arange(len(k))
    best = net[rows, k]
    gross = actual[rows, k]
    data["bands"] = []
    for low, high in ((-np.inf, -2), (-2, 0), (0, 1), (1, 5), (5, np.inf)):
        mask = valid & (best >= low) & (best < high) & np.isfinite(gross)
        if mask.any():
            data["bands"].append(
                dict(
                    lower=low if np.isfinite(low) else None,
                    upper=high if np.isfinite(high) else None,
                    count=int(mask.sum()),
                    mean_predicted_net=float(best[mask].mean()),
                    mean_realized_gross=float(gross[mask].mean()),
                )
            )
    s["expected_selected"] = money(fsum(t["expected"] for t in trades))
    data["snapshot"] = snap
    total = sum(y["gamma_days"] for y in data["years"])
    obs = sum(y["observed_days"] for y in data["years"])
    y = data["years"][-1]
    data["headline"] = (
        f"{sum(data['checks'].values())} of {len(data['checks'])} checks passed. "
        + (
            "Review on new paper data only."
            if all(data["checks"].values())
            else "No deployment recommended."
        )
        + (
            f" Options data qualified on {total:,} of {obs:,} observed sessions, including {y['gamma_days']} in 2026."
        )
    )
    data["notes"] = [
        "This exploratory simulation reuses calendar periods from previous research. Each annual model trains on earlier years only. All price data are SPY minute bars. The 2026 period ends on December 16.",
        f"{s['decisions']:,} decision times. The best estimated action met the USD 1 net hurdle {s['opportunities']:,} times before daily and overlap limits. Realized losses of USD 150 halt new entries. Losses can exceed that amount.",
        "For each direction, compare a 3-minute quick bracket, an 8-minute runner and a 5-minute time exit. Enter one minute after the signal. An ambiguous bar hits the stop first. A gap can be worse than the planned stop.",
        "The scale uses recent true range and 20 earlier same-clock sessions. Each annual forecast blends ridge regression and randomized trees. The winning forecast is scaled using earlier years’ prediction errors.",
        "Gamma uses prior full-session open interest and implied volatility, with spot and time updated intraday. Call and put weights do not identify dealer positions. Absent books use only the chart model.",
        f"{s['with_options']} trades used options context. Chart fallback accounted for {s['trades'] - s['with_options']}. Source changes and suspect December 14–16 volume require caution. Net without those dates was USD {s['excluding_flagged_volume']:+,.2f}.",
        f"Net without the best month was USD {s['without_month']:+,.2f}. The 95% block interval for the daily difference from the chart model was USD {s['paired_interval'][0]:+.2f} to {s['paired_interval'][1]:+.2f}.",
        "Trade replays include up to 200 evenly spaced trades per year. A signal time is the end of its completed bar. Entry and exit timestamps identify the minute containing the simulated fill.",
        "The matched exit table holds entries and sides fixed. Replaying longer holds can create overlapping positions. Those totals compare exit rules in isolation.",
    ]
    if snap["matched"]:
        data["notes"].append(
            f"A second execution check matched {snap['matched']} of {snap['scheduled']} trades on the 2021–25 three-second archive. Minute bars yielded USD {snap['minute_net']:+,.2f} on those trades and sampled last prices yielded USD {snap['snapshot_net']:+,.2f}. Neither establishes executable fills."
        )
    return data


def render(payload):
    text = Path(__file__).with_name("v1_report.html").read_text(encoding="utf-8")
    if text.count("__PAYLOAD__") != 1:
        raise ValueError("Expected a single payload")
    return text.replace(
        "__PAYLOAD__",
        json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c"),
    )


def publish(out, source, days, panel, scores, folds, models, replayed=None):
    data, results, estimates = evaluate(panel, scores)
    _, trades, missing, _ = results[LABEL]
    snap, matched = replayed if replayed is not None else replay(trades, source / "spy-seconds.csv")
    diagnostics(panel, data, results, estimates[3], snap)
    data["input_sha256"] = {name: digest(source / name) for name in SOURCES}
    data["folds"] = folds
    data["schema"] = panel.schema
    examples = trades
    if len(trades) < 12:
        examples = results["30-minute diagnostic"][1]
        data["chart_note"] = (
            "Hypothetical 30-minute entries below the normal trading hurdle are included for inspection. They do not count toward the main model’s results."
        )
    html = render(data | dict(charts=charts(panel, days, examples, estimates[3])))
    out.mkdir(parents=True, exist_ok=False)
    (out / "models").mkdir()
    for year, model in models.items():
        compressed(out / "models" / f"{year}.json.gz", model)
    save(out / "results.json", dump(data))
    save(out / "report.html", html)
    write_csv(out / "trades.csv", trades)
    write_csv(out / "unresolved.csv", missing)
    write_csv(
        out / "calendar.csv",
        [dict(date=k, net=data["daily"][k], **v) for k, v in panel.audit.items()],
    )
    write_csv(
        out / "policies.csv",
        [dict(variant=k, **r) for k, res in results.items() for r in res[1] + res[2]],
    )
    write_csv(out / "snapshots.csv", matched)
    decisions(out / "decisions.csv.gz", panel, estimates[3], trades, missing)
    save(
        out / "sha256.json",
        dump({str(f.relative_to(out)): digest(f) for f in sorted(out.rglob("*")) if f.is_file()}),
    )
    print(
        f"Model 1 | {len(trades)} trades | USD {data['stats']['net']:+,.2f} | {data['status']} | {out / 'report.html'}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output directory")
    for name in SOURCES:
        if not (args.data / name).is_file():
            parser.error(f"Missing {name}. See docs/v1-results.md")
    days, paths = load(args.data)
    print("Building causal charts, option surfaces and six independent exits", flush=True)
    panel = build(days, paths)
    models = {}

    def keep(model):
        print(f"Locked {model['year']} with training through {model['asof']}", flush=True)
        models[model["year"]] = model

    scores, folds = walk(panel, keep)
    publish(args.out, args.data, days, panel, scores, folds, models)


if __name__ == "__main__":
    main()
