"""Render historical evidence separately from all Model 5 decision making."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import m5_events, m5_exits, m5_train
from .m2_sim import sessions
from .m3_replay import tape
from .m4_account import fills
from .m4_freeze import digest
from .m4_replay import DATA, encode
from .m5_account import COST, NAMES, checks, decision, predictions, simulate
from .m5_panel import FILLED, OUT, STORE, SUFFIX, cleaned, dump, read_table

DETAIL = set(
    """atr strength votes room has_room hold_age failed_break sweep approach_age
touch_age dwell penetration retreat reaction_pace extension candle_range partial_range
body partial_body wick partial_wick close vol_known vol_relative vol_partial_known vol_pace
occupancy overlaps compression reaction_eff reaction_vol_known reaction_vol ctx_es_move_60
ctx_vol_known ctx_vol_pace_60 flow_known flow_net5 market_opening_seen market_opening_rel
market_prior_daily_available market_inside_value market_vix_prior ctx_opt_present
market_news_any market_news_age cash mem_count""".split()
)


def get(path):
    return json.loads(path.read_bytes())


def seconds():
    """Matched trade comparison only. Keep ES selection and clocks fixed."""
    frame = read_table("seconds", 2026)
    if not frame.date.between("2026-01-01", "2026-06-30").all():
        raise ValueError("Need another as-of model for new dates")
    x = m5_train.predictors(frame)
    for folder, prefix in [("fits", ""), ("revised", "rev_")]:
        model = get(OUT / folder / "2026-01-01.json")
        raw = m5_train.raw(model, x)
        frame = pd.concat([frame, m5_train.combine(model, raw).add_prefix(prefix)], axis=1)
    checks(frame)
    rows = {}
    tapes = {}
    paired = 0
    for day in m5_events.days_from(DATA, True):
        a, m = tape(DATA, day, True)
        ok = np.isfinite(m)
        paired += int(ok.sum())
        tapes[day] = a[ok, 0].astype(int), m[ok]
    for policy in NAMES:
        attempts = simulate(frame, decision(frame, policy))
        ledger = fills(attempts)
        matched = []
        for r in ledger.itertuples():
            t, p = tapes[r.date]
            idx = t.searchsorted(r.s)
            if idx >= len(t) or t[idx] != r.s or abs(p[idx] - r.mark) > 2:
                continue
            item = m5_exits.single(r.date, t, p, idx, int(r.minutes), r.pts, int(r.side))
            if item["reason"] in FILLED:
                matched.append((r.net, item["gross"] - COST))
        rows[policy] = dict(
            attempts=len(attempts),
            closed=len(ledger),
            matched=len(matched),
            es=round(sum(q[0] for q in matched), 2),
            mes=round(sum(q[1] for q in matched), 2),
        )
    return dict(coverage=get(STORE / "seconds.json"), paired=paired, policies=rows)


def trade_id(r):
    return f"{r['date']}/{int(r['s'])}/{int(r['minutes'])}/{int(r['side'])}"


def pack(final):
    traces = {"stack", "active", "uncalibrated", "revision", final["chosen"]}
    panels = predictions(2026)
    wanted = defaultdict(dict)
    ledger = defaultdict(list)
    policies = {k: [] for k in NAMES}
    for path in ("development.csv", "final.csv"):
        frame = pd.read_csv(OUT / path, float_precision="round_trip")
        for r in fills(frame).to_dict("records"):
            policy = r.pop("policy")
            r = {k: None if pd.isna(v) else v for k, v in r.items()}
            rid = trade_id(r)
            r["id"] = rid
            policies[policy].append(r)
            ledger[r["date"]].append(r)
            if policy in traces:
                wanted[r["date"]][rid] = r
    detail = {}
    for day, part in panels.groupby("date"):
        if day not in ledger:
            continue
        events = {e["s"]: e for e in m5_events.read_day(day)["events"]}
        alternatives = defaultdict(list)
        for v in part.to_dict("records"):
            for sign, key in SUFFIX.items():
                if v[key + "_reason"] in FILLED:
                    alternatives[v["s"]].append(
                        [int(v["minutes"]), sign, round(v[key + "_gross"] - COST, 2)]
                    )
        # Comparisons and visit filters must cover every trade, including policies
        # that do not have a chart. Only the large price traces are optional.
        for r in ledger.pop(day):
            alt = alternatives[r["s"]]
            if [r["minutes"], r["side"], r["net"]] not in alt:
                raise ValueError("Inconsistent paired alternative")
            r["alternatives"] = alt
            r["visits"] = len(events[r["s"]]["detail"]["recent"])
        if day not in wanted:
            continue
        a = np.load(DATA / "m2" / f"{day}.npy", allow_pickle=False)
        t, p = a[:, 0].astype(int), a[:, 1]
        for rid, r in wanted[day].items():
            e = events[r["s"]]
            d = e["detail"]
            start = min(e["s"] - 180, d["approach_s"] - 30)
            left, right = t.searchsorted([start, r["exit_s"] + 61])
            ix = np.arange(left, right)
            thinned = len(ix) > 480
            if thinned:
                ix = ix[(t[ix] <= e["s"] + 90) | (t[ix] >= r["exit_s"] - 60) | (ix % 5 == 0)]
            marks = {int(t[i]): float(p[i]) for i in ix}
            if any(
                marks[r[k]] != r[z]
                for k, z in [("s", "mark"), ("entry_s", "entry"), ("exit_s", "exit")]
            ):
                raise ValueError("Missing or incorrect execution mark")
            values = cleaned(e, t, p)
            info = {k: round(values["x_" + k], 6) for k in sorted(DETAIL)}
            detail[rid] = dict(**d, x=info, trace=list(marks.items()), thinned=thinned)
    if ledger:
        raise ValueError("Missing signal data for ledger dates")
    if sum(len(v) for v in wanted.values()) != len(detail):
        raise ValueError("Missing trade evidence")
    # Highest estimated gross for each day and family. A retrospective
    # display ranking only, never an input to the live decision.
    revised = panels.assign(gross=panels.rev_stack.abs() + panels.rev_common)
    skipped = revised.loc[revised.gross <= COST]
    best = skipped.loc[skipped.groupby(["date", "family"]).gross.idxmax()]
    high = best[["date", "s", "family", "level", "price", "mark", "minutes", "pts"]].copy()
    high["side"] = np.sign(best.rev_stack).astype(int)
    high["detector"] = best.side
    high["D"] = best.rev_stack
    high["C"] = best.rev_common
    for k in ("structure", "market", "trees"):
        high[k] = best["rev_" + k]
    return policies, detail, high.to_dict("records")


def render():
    final = get(OUT / "final.json")
    policies, detail, skipped = pack(final)
    coverage = Counter()
    for y in range(2020, 2027):
        coverage.update(get(STORE / f"{y}.json"))
    dump(
        OUT / "coverage.json",
        dict(total=coverage, years={y: get(STORE / f"{y}.json") for y in range(2020, 2027)}),
    )
    dump(OUT / "seconds.json", seconds())
    payload = {k: v for k, v in final.items() if k != "table"}
    payload.update(
        coverage=coverage,
        days=[d for d in sessions() if d >= "2021"],
        policies=policies,
        details=detail,
        skipped=skipped,
        stress=final["table"],
    )
    text = json.dumps(payload, default=encode, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )
    page = Path(__file__).with_name("m5_report.html").read_text()
    if page.count("__M5_JSON__") != 1:
        raise ValueError("Expected one dashboard data field")
    (OUT / "report.html").write_text(page.replace("__M5_JSON__", text))
    print("Detailed trade replays", len(detail))


def seal():
    entries = {
        p.relative_to(OUT).as_posix(): digest(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p.name != "sha256.json" and p.suffix in (".csv", ".json", ".html")
    }
    dump(OUT / "sha256.json", entries)


if __name__ == "__main__":
    render()
    seal()
