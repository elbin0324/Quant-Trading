"""MNQ research CLI. There is deliberately no broker order command."""

import argparse
import json
import sys
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

from .bars import read_days
from .demo import synthetic
from .engine import Engine
from .forecast import Forecast
from .model import Settings
from .output import digest, dump, quote_report, save, write_run
from .quotes import HEADER, format_quote, read_quotes
from .research import bootstrap, evaluate, metrics
from .sessions import Sessions


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(required=True, dest="command")
    for name, description in [
        ("demo", "Artificial quote stream and simulated fills"),
        ("replay", "Simulate local orders on recorded MNQ bid/ask quotes"),
        ("paper", "Collect quotes from a local IBKR paper session and simulate locally"),
        ("pilot", "Single-contract minute study with a 21-session holdout"),
        ("participation", "Historical volume test on prior-day selected minute contracts"),
        ("seconds", "Fit on 2021–22 NQ snapshots and evaluate on 2023–25"),
    ]:
        p = commands.add_parser(name, help=description)
        p.add_argument("--out", required=True, type=Path, help="new run directory")
        if name not in {"paper", "demo"}:
            p.add_argument("source", type=Path, help="local CSV input")
        if name in {"replay", "paper"}:
            p.add_argument("--strategy", choices=["book", "reversal", "ridge"], default="book")
            p.add_argument("--forecast", type=Path, help="forecast.json from a prior pilot run")
            p.add_argument("--sessions", type=Path, required=name == "paper")
        if name == "paper":
            p.add_argument("--port", type=int, choices=[7497, 4002], default=7497)
            p.add_argument("--client-id", type=int, default=71)
            p.add_argument("--month", required=True, help="quarterly MNQ YYYYMM")
        if name == "pilot":
            p.add_argument("--start", type=date.fromisoformat, default=date(2026, 9, 14))
            p.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 11))
    return root


def study(a):
    settings = Settings()
    if a.command == "pilot":
        result, trades, model = evaluate(read_days(a.source, a.start, a.end), settings)
        save(a.out / "forecast.json", dump(model.to_dict()))
        v, audit = result["validation"], result["audit"]
        name = result["strategy"]
        notes = [
            f"{result['sessions']} full sessions. Final 21 shown. Prior validation produced "
            f"{v['reversal']['trades']} reversal and {v['ridge']['trades']} ridge trades.",
            f"The {name} rule was selected for measurement. Validation net "
            f"was USD {v[name]['net'] / 100:,.2f}.",
            f"{audit['ambiguous']} base trades touched both exits within one minute. "
            "The base case assumes the stop filled first. The target-first case is optimistic.",
            "Post-hoc check on the same entries with timed exits, including costs. Mean net "
            + ", ".join(
                f"at {k} min USD {v / 100:.2f}"
                for k, v in audit["mean_net_cents_at_open"].items()
                if v is not None
            )
            + ".",
        ]
        result.update(
            title="Minute " + name,
            instrument="MNQ",
            mode="Holdout study",
            total_sessions=result["sessions"],
            sessions=len(result["daily"]),
        )
    elif a.command == "participation":
        from .participation import study as run

        result, trades = run(a.source)
        result.update(title="Volume and continuation", instrument="MNQ", mode="Historical study")
        notes = [
            "Each day uses the contract with the highest volume in the preceding observed "
            "US regular session. The first 20 sessions establish normal volume by time of day.",
            "After a large directional move on high volume, enter one minute later. Exit "
            "after three minutes. No intrabar stop or target is assumed.",
            f"Active in {result['active_sessions']} sessions. Before all costs, the same "
            f"entries returned USD {result['reference_gross'] / 100:,.2f}.",
            f"Net fell below the USD 150 daily entry limit on "
            f"{sum(v < -15000 for v in result['daily'].values())} days. "
            f"Worst session USD {min(result['daily'].values()) / 100:,.2f}.",
            f"{result['audit']['missing_minutes']} missing regular minutes and "
            f"{result['audit']['delayed_exits']} delayed exits.",
        ]
    else:
        from .seconds import BASE
        from .seconds import study as run

        settings = BASE
        result, trades, active = run(a.source)
        result.update(
            title="Seconds forecast", instrument="NQ · MNQ proxy", mode="Historical study"
        )
        notes = [
            "Thinkorswim NQ prices sampled about every three seconds. Results assume "
            "MNQ contract economics. Actual MNQ bid/ask fills remain unknown.",
            f"Trained on {result['train_rows']:,} windows in 2021–22. Frozen for 2023–25. "
            f"{result['audit']['observations']:,} test observations. {len(result['missing'])} "
            "scheduled sessions without usable decisions are counted as zero.",
            "Buy or sell above an eight-tick forecast magnitude. The lower hurdle scenario "
            "uses two ticks to test the cost of more frequent signals.",
            "Wait at least three seconds to enter. Hold for about a minute unless the "
            "48-tick stop or a feed interruption triggers an earlier exit.",
        ]
    notes.append(
        "One micro contract. Each fill includes two ticks of friction and USD 0.61 "
        "in fees. Drawdown uses closed trades. All results are simulated."
    )
    args = asdict(settings)
    if a.command != "pilot":
        args.pop("target_ticks")
    if a.command == "participation":
        args["stop_ticks"] = "Entry reserve only"
    for key in ["latency_ms", "max_gap_ms", "max_spread_ticks", "slippage_ticks"]:
        args.pop(key)
    result.update(settings=args, notes=notes, source_sha256=digest(a.source))
    if a.command == "seconds":
        args["signal_threshold_ticks"] = 8
        args["minimum_entry_delay_seconds"] = 3
        result["interval"] = result["interval"] if trades else None
        calibration = result["calibration"]
        if calibration["observations"]:
            notes.insert(
                1,
                f"Peak forecast magnitude reached {calibration['max_absolute_ticks']:.2f} "
                "ticks. An inactive rule cannot establish profitability.",
            )
        runs = result["flat_runs_seconds"]
        notes.insert(
            2,
            f"At least 60 seconds of unchanged prices on "
            f"{sum(d >= '2023' for d in runs)} test dates may indicate a stale feed.",
        )
        clean = result["quality_sensitivity"]
        notes.insert(
            3,
            f"Excluding all sessions with those flat stretches and refitting left "
            f"{clean['base']['trades']} base trades. The two-tick diagnostic returned "
            f"USD {clean['lower_hurdle']['net'] / 100:,.2f}. This uses hindsight.",
        )
        # Preserve the registered primary. Give the lower-hurdle diagnostic its own ledger.
        sub = a.out / "activity"
        sub.mkdir()
        daily = dict.fromkeys(result["daily"], 0)
        for t in active:
            daily[str(t.exit_ts.date())] += t.net_cents
        c = result["diagnostic_costs"]
        cost_note = (
            f"Same trades before modeled costs USD {c['before_costs_cents'] / 100:,.2f}. "
            f"Fees USD {c['fees_cents'] / 100:,.2f}. Assumed spread and slippage "
            f"USD {c['price_friction_cents'] / 100:,.2f}."
        )
        activity = dict(
            title="More frequent entries",
            instrument=result["instrument"],
            mode="Sensitivity test",
            strategy="seconds",
            verdict="Diagnostic only",
            test=result["test"],
            sessions=len(daily),
            daily=daily,
            interval=bootstrap(list(daily.values())) if active else None,
            stress={
                name: result["stress"][name] for name in ["Lower hurdle", "Base case", "Stay flat"]
            },
            notes=[
                cost_note,
                notes[0],
                "Two-tick signal threshold, down from eight ticks. "
                "The same costs apply in both cases. This diagnostic cannot replace the primary test.",
                notes[-1],
            ],
            checks={},
            settings=args | {"signal_threshold_ticks": 2},
            diagnostic_costs=c,
            source_sha256=result["source_sha256"],
        )
        write_run(sub, activity, active)
    write_run(a.out, result, trades)


def quotes(a):
    demo = a.command == "demo"
    model = schedule = None
    strategy = "book" if demo else a.strategy
    if not demo:
        if (strategy == "ridge") != bool(a.forecast):
            raise ValueError("--forecast is required only for --strategy ridge")
        if a.forecast:
            model = Forecast.from_dict(json.loads(a.forecast.read_text(encoding="utf-8")))
        schedule = a.sessions
    mode = {"demo": "Synthetic demo", "replay": "Quote replay", "paper": "Paper simulation"}[
        a.command
    ]
    sessions = Sessions.from_csv(schedule) if schedule else Sessions()
    settings = Settings.fast() if strategy == "book" else Settings()
    engine = Engine(settings, sessions, strategy, model)
    shadows = {}
    if a.command != "paper":
        shadows = {
            "Base case": engine,
            "Extra tick": Engine(
                replace(settings, slippage_ticks=settings.slippage_ticks + 1),
                sessions,
                strategy,
                model,
            ),
            "1 second delay": Engine(replace(settings, latency_ms=1000), sessions, strategy, model),
        }
    schedule_hash = digest(schedule) if schedule else None

    source = None

    def snapshot(status):
        report = quote_report(engine, mode, status)
        if schedule:
            report["sessions_sha256"] = schedule_hash
        if a.command == "paper":
            report["contract_month"] = a.month
        else:
            report["source_sha256"] = digest(source)
            report["stress"] = {k: metrics(bot.trades) for k, bot in shadows.items()}
            report["stress"]["Stay flat"] = metrics([])
            incomplete = [
                k
                for k, bot in shadows.items()
                if bot.position or bot.pending or bot.counts["exposed_gaps"]
            ]
            if incomplete:
                report["notes"].append(
                    "Unresolved orders, positions or gaps affect " + ", ".join(incomplete) + "."
                )
                report["verdict"] = "Incomplete"
            if len(engine.daily) >= 5 and engine.trades:
                report["interval"] = bootstrap(list(engine.daily.values()))
            if model:
                report["forecast"] = model.to_dict()
        write_run(a.out, report, engine.trades)

    if a.command == "paper":
        from .paper import run_paper

        run_paper(engine, a.out, a.month, a.port, a.client_id, snapshot)
        return
    if demo:
        source = a.out / "quotes.csv"
        with source.open("x", encoding="utf-8", newline="") as stream:
            stream.write(HEADER + "\n")
            for q in synthetic():
                stream.write(format_quote(q) + "\n")
    else:
        source = a.source
    for q in read_quotes(source):
        for simulator in shadows.values():
            simulator.on_quote(q)
    snapshot("replay complete")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.out.mkdir(parents=True, exist_ok=False)
        if args.command in {"demo", "paper", "replay"}:
            quotes(args)
        else:
            study(args)
    except ImportError as exc:
        print(f"Missing dependency. Install the research extra. {exc}", file=sys.stderr)
        return 2
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Run stopped. {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
