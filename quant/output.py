"""Offline, inspectable results. No accounts, external scripts or telemetry."""

import csv
import hashlib
import io
import json
from dataclasses import asdict
from pathlib import Path

from .research import metrics


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, text):
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def dump(value):
    return json.dumps(value, indent=2, allow_nan=False) + "\n"


def trade_row(t):
    return dict(
        signal_ts=t.signal_ts.isoformat(),
        entry_ts=t.entry_ts.isoformat(),
        exit_ts=t.exit_ts.isoformat(),
        side=t.side,
        entry=t.entry / 4,
        exit=t.exit / 4,
        reason=t.reason,
        fees_cents=t.fees_cents,
        net_cents=t.net_cents,
        seconds=t.seconds,
    )


def write_run(out, report, trades):
    summary = metrics(trades)
    if summary["net"] != sum(report["daily"].values()):
        raise ValueError("Daily results disagree with trade ledger")
    report = {**report, "summary": summary}
    rows = [trade_row(t) for t in trades]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream,
        fieldnames=[
            "signal_ts",
            "entry_ts",
            "exit_ts",
            "side",
            "entry",
            "exit",
            "reason",
            "fees_cents",
            "net_cents",
            "seconds",
        ],
    )
    writer.writeheader()
    writer.writerows(rows)
    save(out / "trades.csv", stream.getvalue())
    save(out / "results.json", dump(report))
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    if template.count("__PAYLOAD__") != 1:
        raise ValueError("Invalid report template")
    data = json.dumps(dict(**report, trades=rows), allow_nan=False).replace("<", r"\u003c")
    save(out / "report.html", template.replace("__PAYLOAD__", data))
    print(
        f"{report['title']}  |  {report['verdict']}  |  {len(trades)} closed  |  "
        f"USD {summary['net'] / 100:,.2f} net  |  {out / 'report.html'}",
        flush=True,
    )


def quote_report(engine, mode, status):
    e = engine
    days = {str(k): v for k, v in e.daily.items()}
    filled = len(days)
    open_state = e.position or e.pending
    names = {
        "book": "Order book breakout",
        "reversal": "Minute reversal",
        "ridge": "Ridge forecast",
    }
    notes = [
        "Synthetic prices and sizes. This demonstration has no value as evidence of profitability."
        if mode == "Synthetic demo"
        else "Local simulation only. A data connection cannot submit orders.",
        f"{e.counts['quotes']:,} quotes. {e.counts['data_gaps']:,} interruptions within allowed "
        f"hours. {e.counts['exposed_gaps']} gaps with an open position.",
        f"One contract. Cross the observed spread plus {e.s.slippage_ticks} tick(s) per side "
        f"after at least {e.s.latency_ms} ms. Fees of USD {e.s.fee_cents / 100:.2f} per side.",
        f"Peak-to-trough loss including open marks reached USD {e.drawdown / 100:,.2f}. "
        f"Run status is {status}.",
    ]
    if open_state:
        notes.insert(
            0,
            "The recording ended with a position or order outstanding. Totals include "
            f"closed trades only. Last marked open P&L was USD {e.unrealized / 100:.2f}.",
        )
    if not days:
        notes.insert(0, "No quotes fell in an allowed session.")
    incomplete = open_state or not days or e.counts["exposed_gaps"] or "error" in status
    limits = asdict(e.s)
    limits.pop("bar_cost_ticks")
    return dict(
        title=names[e.strategy],
        instrument="MNQ",
        mode=mode,
        strategy=e.strategy,
        verdict="Incomplete" if incomplete else "Simulation only",
        status=status,
        test=[min(days), max(days)] if days else [None, None],
        daily=days,
        sessions=filled,
        notes=notes,
        interval=None,
        stress={},
        checks={},
        counts=dict(e.counts),
        first=e.first.isoformat() if e.first else None,
        last=e.last.ts.isoformat() if e.last else None,
        pending=asdict(e.pending) | {"at": e.pending.at.isoformat()} if e.pending else None,
        position=dict(
            side=e.position.side, ticks=e.position.entry, entry_ts=e.position.entry_ts.isoformat()
        )
        if e.position
        else None,
        open_net_cents=e.unrealized,
        marked_drawdown_cents=e.drawdown,
        settings=limits,
    )
