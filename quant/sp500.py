"""Reproduce the frozen SPY price-action and options studies. No brokerage access."""

import argparse
import csv
import gzip
import io
import json
from math import fsum
from pathlib import Path

import numpy as np

from . import sp_fast, sp_intraday
from .output import digest, dump, save
from .sp_attribution import analyze
from .sp_evaluate import NAMES, evaluation
from .sp_panel import build
from .sp_proxy import compare
from .sp_setup import clock, full_sessions, read_bars
from .sp_stats import describe
from .sp_study import LABELS, comparisons, drift_adjusted, evaluate_period, examples, money

TEST = full_sessions("2023-01-01", "2025-12-31")
INPUTS = ("spy.csv.gz", "spy-options.csv.gz", "spy-seconds.csv", "es.csv", "nq.csv")


def csv_text(rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fields)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def render(payload):
    template = Path(__file__).with_name("sp_report.html").read_text(encoding="utf-8")
    if template.count("__PAYLOAD__") != 1:
        raise ValueError("Invalid SPY report template")
    data = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("__PAYLOAD__", data)


def price_study(days):
    periods = [
        evaluate_period(days, start, end)
        for start, end in (
            ("2010-01-01", "2019-12-31"),
            ("2020-01-01", "2022-12-31"),
            (TEST[0], TEST[-1]),
        )
    ]
    train, validation, test = periods
    ledger = test["ledgers"]
    daily = test["daily"]
    if list(daily) != TEST or len(TEST) != 744:
        raise ValueError("Missing scheduled 2023–25 sessions")
    paired, miss = drift_adjusted(days, daily, ledger["prior"])
    stats = describe(
        daily,
        ledger["prior"],
        paired,
        fsum(t["net"] for t in ledger["stress"]),
        miss + sum(test["missing"].get(k, 0) for k in ("prior", "stress")),
        validation["daily"],
    )
    stats["checks"] = {LABELS[k]: v for k, v in stats["checks"].items()}
    stages = analyze(train["rows"] + validation["rows"] + test["rows"])
    overview = {
        label: dict(
            scheduled=len(p["daily"]),
            trades=len(p["ledgers"]["prior"]),
            net=money(fsum(p["daily"].values())),
            no_history=p["no_history"],
            missing=p["missing"],
        )
        for label, p in zip(("train", "validation", "test"), periods)
    }
    funnel = {
        label: test["counts"].get(key, 0)
        for key, label in zip(
            ("breach", "reclaim", "push", "volume", "retest"),
            ("First breach", "Reclaimed", "Push", "High volume", "Retest"),
        )
    }
    charts = examples(ledger["prior"], days) + examples(ledger["opening"], days)
    payload = dict(
        title="Sweep and retest",
        status=stats["status"],
        start=TEST[0],
        end=TEST[-1],
        days=len(TEST),
        daily=daily,
        stats=stats,
        funnel=funnel,
        comparisons=comparisons(test),
        models=stages["models"],
        trades=charts,
        periods=overview,
        attribution={k: v for k, v in stages.items() if k != "models"},
    )
    return payload, test


def decision_file(panel, predictions):
    dates, mat = panel[:2]
    period = dates >= "2023"
    subset = mat[period, :4]
    header = "date,time_et,realized_bp,price_bp,oi_bp,gamma_bp,scenario_bp\n"
    rows = (
        f"{d},{clock(int(t))},{10000 * (end / start - 1):.10f},"
        + ",".join(f"{q:.10f}" for q in forecasts)
        + "\n"
        for d, (t, _, start, end), forecasts in zip(dates[period], subset, predictions, strict=True)
    )
    return gzip.compress((header + "".join(rows)).encode(), mtime=0)


def seconds_file(panel, predictions):
    dates, mat = panel[:2]
    period = dates >= "2023"
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "date",
            "time_et",
            "sigma_bp",
            "realized_bp",
            "levels_bp",
            "futures_bp",
            "oi_bp",
            "gamma_bp",
        ]
    )
    for day, (t, _, sigma, a, b), values in zip(
        dates[period], mat[period, :5], predictions, strict=True
    ):
        stamp = f"{clock(int(t) // 60)}:{int(t) % 60:02d}"
        ret = f"{10000 * np.log(b / a):.10f}" if np.isfinite(a + b) else ""
        writer.writerow([day, stamp, f"{sigma:.10f}", ret, *(f"{v:.10f}" for v in values)])
    return gzip.compress(buf.getvalue().encode(), mtime=0)


def publish(
    out, source, qa, price, test, gamma, ledger, fitted, predictions, panel, fast_panel, seconds
):
    fast, fast_ledger, models, fast_predictions = seconds
    price["seconds"] = fast
    contributions = sp_fast.explain(fast_panel, models, fast_ledger)
    best = max(fast["daily"], key=fast["daily"].get)
    fast["concentration"] = dict(
        date=best,
        net=fast["daily"][best],
        without=money(fast["models"][-1]["net"] - fast["daily"][best]),
        active_days=len({t["date"] for t in contributions}),
    )
    paths = {k: digest(source / k) for k in INPUTS}
    primary = test["ledgers"]["prior"]
    gamma_trades = [t for t in ledger if t["model"] == NAMES[2]]
    proxy = compare(primary, source / INPUTS[2], source / INPUTS[3])
    gx = compare(gamma_trades, source / INPUTS[2], source / INPUTS[3])
    price["comparisons"].extend(proxy["rows"])
    price["snapshot_coverage"] = proxy["coverage"]
    price["price_quality"] = qa
    price["inputs_sha256"] = paths
    price["notes"] = [
        "SPY shares during full US sessions. The primary rule tests yesterday’s high and low. Opening and half-hour ranges are separate comparisons.",
        "After confirmation, wait one full minute, enter at the next open and hold for three minutes. Simulations charge one adverse cent per share on each fill, commissions and estimated regulatory fees.",
        f"{proxy['coverage']['spy_matched']} of {len(primary)} primary trades have SPY snapshot pairs. The first available observation within six seconds is a last price. It cannot establish executable fills. MES uses ES prices.",
        f"The forecast comparison uses {price['attribution']['event_counts']['test']:,} identical test events. Price and volume cannot establish whose orders traded. A spike or data error can create a false breach.",
        "The test covers 2023–25. Earlier Nasdaq experiments also cover these years. The data do not provide an independent forward trial.",
    ]
    gamma["snapshots"] = {"coverage": gx["coverage"], "rows": gx["rows"][:3]}
    matched, observed = gx["rows"][:2]
    gamma["notes"].append(
        f"A secondary timing check matched {matched['n']} of {len(gamma_trades)} trades. Matched SPY minute opens yielded USD {matched['net']:+,.2f} and near-three-second snapshots yielded USD {observed['net']:+,.2f}. Neither measures actual bid and ask fills."
    )

    def by_trade(name):
        return {(t["date"], t["time"], t["side"]): t["net"] for t in ledger if t["model"] == name}

    base, combined = by_trade(NAMES[0]), by_trade(NAMES[2])
    shared = base.keys() & combined.keys()
    added = combined.keys() - shared
    lost = base.keys() - shared
    overlap = dict(
        shared=len(shared),
        shared_net=money(fsum(base[k] for k in shared)),
        gamma_only=len(added),
        gamma_only_net=money(fsum(combined[k] for k in added)),
        price_only=len(lost),
        price_only_net=money(fsum(base[k] for k in lost)),
    )
    gamma["trade_overlap"] = overlap
    gamma["notes"].append(
        f"The price and gamma models shared {len(shared)} exact trades. "
        f"The {len(added)} trades unique to gamma returned USD {overlap['gamma_only_net']:+,.2f}. "
        "This post-hoc comparison includes the effects of daily limits."
    )
    gamma["notes"].append(
        f"A forecast of no price change had a test error of {gamma['no_change_rmse']:.5f} bp. Smaller errors are better."
    )
    price["gamma"] = gamma
    fast["explanations"] = contributions
    summary = {k: v for k, v in price.items() if k != "trades"}
    summary["gamma"] = {k: v for k, v in gamma.items() if k != "dates"}
    html = render(price)
    out.mkdir(parents=True, exist_ok=False)
    save(out / "results.json", dump(summary))
    save(out / "report.html", html)
    save(out / "trades.csv", csv_text(primary))
    save(out / "seconds-trades.csv", csv_text(fast_ledger))
    save(out / "seconds-models.json", dump(models))
    save(out / "seconds-explanations.csv", csv_text(contributions))
    (out / "seconds-predictions.csv.gz").write_bytes(seconds_file(fast_panel, fast_predictions))
    save(out / "setup-events.csv", csv_text(test["events"]))
    save(
        out / "setup-comparisons.csv",
        csv_text([{"rule": k, **t} for k, v in test["ledgers"].items() for t in v]),
    )
    save(out / "snapshots.csv", csv_text(proxy["ledger"]))
    save(out / "gamma-snapshots.csv", csv_text(gx["ledger"]))
    save(out / "gamma-trades.csv", csv_text(ledger))
    save(out / "models.json", dump(dict(zip(NAMES, fitted, strict=True))))
    (out / "predictions.csv.gz").write_bytes(decision_file(panel, predictions))
    save(
        out / "sha256.json", dump({f.name: digest(f) for f in sorted(out.iterdir()) if f.is_file()})
    )
    for label, m in (
        ("Sweep", price["stats"]),
        ("Gamma", gamma["models"][2]),
        ("Seconds", fast["models"][-1]),
    ):
        print(f"{label} | {m.get('n_trades', m.get('trades'))} trades | USD {m['net']:+,.2f} net")
    print(out / "report.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new directory for results")
    for path in INPUTS:
        if not (args.data / path).is_file():
            parser.error(f"Missing {path}. See docs/sp-results.md")
    days, qa = read_bars(args.data / INPUTS[0])
    price, test = price_study(days)
    panel = build(days, args.data / INPUTS[1])
    gamma, ledger, fitted, predictions = evaluation(panel, TEST)
    fast_panel = sp_intraday.build(days, args.data)
    seconds = sp_fast.evaluate(fast_panel, TEST)
    publish(
        args.out,
        args.data,
        qa,
        price,
        test,
        gamma,
        ledger,
        fitted,
        predictions,
        panel,
        fast_panel,
        seconds,
    )


if __name__ == "__main__":
    main()
