"""Offline inspection of actual funded V27 choices and earlier visible sweeps."""

import json
from pathlib import Path

from quant import m27_paths, m27_state
from tools.m17_report import manifest
from tools.m27_study import HOME, load, policies, read


def observations():
    events, paths = m27_paths.population()
    states = m27_state.pack(m27_state.requests(events, paths), read(HOME, "states"))
    context = {(r.date, r.s): r for r in events.itertuples()}
    actor = policies(load(HOME, "fits"))["joint"]
    selection = read(HOME, "ledger").query(
        "policy == 'joint' and funding == 'continuous' and delay == 6"
    )
    by_time = {(r.date, r.s): r for r in selection.itertuples()}
    sent = []

    def decision(r):
        e = context[r.date, r.s]
        x = states[r.date, r.s, 0, 0]
        scores = []
        if r.status in ("sent", "wait"):
            scores = actor[r.date[:4]].entry_scores(x, e.d, e.r, r.pnl_cents, int(r.limit))
            winner = max(
                (v for v in scores if min(v[2:]) > 0),
                key=lambda v: v[3],
                default=(0, 0, 0, 0),
            )
            if winner[:2] != (r.side, r.qty):
                raise ValueError("Display does not match chosen action")
        return dict(
            time=r.s,
            status=r.status,
            phase=r.phase,
            mark=e.mark / 4,
            level=e.level_tick / 4,
            kind=e.kind,
            d=e.d,
            band=e.band / 4,
            r=e.r / 4,
            actions=scores,
            x=dict(zip(m27_state.PREFIX, x, strict=True)),
        )

    for row in selection[selection.status.eq("sent")].itertuples():
        e = context[row.date, row.s]
        first = None
        if e.sweep_s != row.s:
            first = decision(by_time[row.date, e.sweep_s])
        review = None
        if row.review_s == row.review_s:
            x = states[row.date, row.s, 6, row.side]
            review = dict(
                time=int(row.review_s),
                scores=actor[row.date[:4]].review_scores(
                    x, row.d, row.side, row.qty, row.r, row.pnl_cents
                ),
                mode=row.mode,
            )
        sent.append(
            dict(
                day=row.date,
                entry=decision(row),
                first=first,
                review=review,
                qty=row.qty,
                side=row.side,
                gross=row.gross_cents / 100,
                cost=row.cost_cents / 100,
                net=row.net_cents / 100,
                release=int(row.release),
                direct=row.entry_direct,
            )
        )
    return sent


def render():
    trades = observations()
    stats = load(HOME, "stats")
    books = {k: v["continuous"] for k, v in stats["books"].items()}
    base = books["joint"]["6"]
    if len(trades) != base["n"] or round(sum(t["net"] for t in trades), 2) != base["net"]:
        raise ValueError("Published book and account do not agree")
    data = dict(trades=trades, books=books, dates=stats["dates"], gate=load(HOME, "gate")["joint"])
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    source = Path(__file__).resolve().parents[1] / "quant/m27_report.html"
    return source.read_text().replace("__REPORT_DATA__", encoded)


if __name__ == "__main__":
    (HOME / "report.html").write_text(render())
    manifest(HOME)
