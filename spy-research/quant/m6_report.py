"""Render a self-contained account review from frozen ledgers. No model fitting."""

import base64
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from .m4_freeze import digest
from .m4_replay import DATA, encode
from .m5_panel import dump
from .m6_account import BOOKS, EV, STAGES, frames
from .m6_panel import OUT
from .m6_study import check, get
from .m6_train import NONFILLS


def trace(row, t, p):
    """Downsample for display only, always preserving triggers and actual fills."""
    markers = [
        row[k]
        for k in ("s", "trigger_s", "entry_s", "stop_trigger_s", "target_trigger_s", "exit_s")
        if row[k] is not None
    ]
    loc = t.searchsorted(markers)
    if not np.array_equal(t[loc], markers):
        raise ValueError("Unobserved marker")
    for tk, pk in (("s", "mark"), ("entry_s", "entry"), ("exit_s", "exit")):
        if p[t.searchsorted(row[tk])] != row[pk]:
            raise ValueError("Wrong execution mark")
    left, right = t.searchsorted([row["s"] - 90, row["exit_s"] + 25])
    # Use extrema per short bin and preserve the neighborhoods of each event.
    count = right - left
    if count <= 110:
        ix = np.arange(left, right)
    else:
        width = (count + 39) // 40
        bins = p[left : left + count // width * width].reshape(-1, width)
        starts = left + np.arange(len(bins)) * width
        ix = np.unique(
            np.r_[
                left,
                starts + bins.argmin(1),
                starts + bins.argmax(1),
                right - 1,
                (loc[:, None] + np.arange(-2, 3)).ravel(),
            ]
        )
        ix = ix[(ix >= left) & (ix < right)]
    z = np.column_stack([t[ix] - row["s"], 4 * (p[ix] - row["mark"])])
    if not np.array_equal(z, z.astype("<i2")):
        raise ValueError("Trace precision")
    return base64.b64encode(z.astype("<i2").tobytes()).decode("ascii")


def normal(period):
    chunks = []
    for c in pd.read_csv(OUT / f"{period}.csv.gz", float_precision="round_trip", chunksize=25000):
        r = c[(c.scenario == "normal") & ~c.reason.isin(NONFILLS)]
        if len(r):
            chunks.append(r.drop(columns=["scenario", *EV]))
    return pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()


def pack(period):
    a, b = frames(STAGES[period])
    stage = get(OUT / f"{period}.json")
    stage["sessionCheck"] = get(OUT / "sessions.json")[period]
    joint = get(OUT / "joint.json")[period]
    joint["sensitivity"] = get(OUT / "joint-sensitivity.json")[period]
    ledger = pd.read_csv(OUT / f"unshrunk-{period}.csv.gz")
    columns = "date plan s trigger_s side entry_s entry exit_s exit reason net balance".split()
    ordinary = ledger.loc[ledger.scenario == "normal", columns]
    summary = joint["sensitivity"]["scenarios"]["normal"]
    if len(ordinary) != summary["n"] or round(ordinary.net.sum(), 2) != summary["net"]:
        raise ValueError("Combined comparison totals disagree")
    joint["diagnostic"] = ordinary.to_dict("records")
    stage["jointCheck"] = joint
    info = (
        a[
            [
                "date",
                "s",
                "x_strength",
                "x_approach_speed",
                "x_mem_count",
                "x_vol_partial_known",
                "x_vol_pace",
                *EV,
            ]
        ]
        .set_index(["date", "s"])
        .to_dict("index")
    )
    fixed = (
        b[["date", "s", "book", "gamma_ok", "growth_ok", "gamma", "growth"]]
        .set_index(["date", "s", "book"])
        .to_dict("index")
    )
    del a, b
    trades = []
    targets = defaultdict(dict)
    ledger = normal(period)
    for row in ledger.to_dict("records"):
        row = {k: None if pd.isna(v) else v for k, v in row.items()}
        for k in (
            "trigger_s",
            "entry_s",
            "stop_trigger_s",
            "target_trigger_s",
            "exit_s",
            "side",
            "d",
        ):
            if row[k] is not None:
                row[k] = int(row[k])
        day, s, name, plan = row["date"], row["s"], row["policy"], row["plan"]
        book = name if name in BOOKS else "main"
        code = f"{book}/{day}/{s}/{plan}"
        row.update(
            id=code,
            scores=None,
            mem=None,
            strength=None,
            speed=None,
            volume=None,
            wall=None,
            growth=None,
        )
        if book == "main":
            e = info[day, s]
            row.update(
                scores=[round(e[k], 7) for k in EV],
                mem=int(e["x_mem_count"]),
                strength=e["x_strength"],
                speed=round(e["x_approach_speed"], 4),
                volume=round(e["x_vol_pace"], 4) if e["x_vol_partial_known"] else None,
            )
        else:
            z = fixed[day, s, name]
            if z["gamma_ok"]:
                row["wall"] = z["gamma"]
            if z["growth_ok"]:
                row["growth"] = z["growth"]
        if row["score"] is not None:
            row["score"] = round(row["score"], 7)
        row["atr"] = round(row["atr"], 6)
        trades.append(row)
        targets[day][code] = row
    traces = {}
    for day, wanted in targets.items():
        tape = np.load(DATA / "m2" / f"{day}.npy", allow_pickle=False)
        t, p = tape[:, 0].astype(int), tape[:, 1]
        for code, row in wanted.items():
            traces[code] = trace(row, t, p)
    for name, table in stage["table"].items():
        parts = [r for r in trades if r["policy"] == name]
        if (
            len(parts) != table["normal"]["n"]
            or round(sum(r["net"] for r in parts), 2) != table["normal"]["net"]
        ):
            raise ValueError("Dashboard ledger disagreement")
    stage.update(trades=trades, traces=traces)
    print(period, len(trades), "trades", len(traces), "distinct replays", flush=True)
    return stage


def seal():
    entries = {
        p.relative_to(OUT).as_posix(): digest(p)
        for p in sorted(OUT.rglob("*"))
        if p.is_file() and p.name != "sha256.json" and p.suffix in (".json", ".gz", ".html")
    }
    dump(OUT / "sha256.json", entries)


def render():
    record = check()
    data = dict(selection=dict(qualified=record["qualified"]), stages={k: pack(k) for k in STAGES})
    text = json.dumps(data, separators=(",", ":"), default=encode, allow_nan=False).replace(
        "<", r"\u003c"
    )
    page = Path(__file__).with_name("m6_report.html").read_text()
    if page.count("__M6_JSON__") != 1:
        raise ValueError("Unexpected template")
    (OUT / "report.html").write_text(page.replace("__M6_JSON__", text))
    seal()


if __name__ == "__main__":
    render()
