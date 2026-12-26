"""Generate the offline entry research dashboard from the verified replay tables."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import read
from quant.m4_account import daily_pnl, fills
from quant.m4_replay import encode
from quant.m12_account import ID
from tools.m12_study import OUT, manifest


def get(name):
    return json.loads((OUT / (name + ".json")).read_text())


@lru_cache(maxsize=4)
def prices(day):
    path = read(Path("data/m2") / f"{day}.npy")
    return path[:, 0].astype(int), path[:, 1]


def trace(r):
    """Illustrate only. Sample observed 20-second extremes and the event anchors."""
    t, p = prices(r.date)
    i, j = t.searchsorted([r.entry_s, r.exit_s])
    if p[i] != r.entry or p[j] != r.exit or t[j] != r.exit_s:
        raise ValueError("Inconsistent illustrated fill")
    start = max(int(t[0]), r.s - 90)
    first = t.searchsorted(start)
    edge = np.arange(start, r.exit_s, 20)
    indices = {first, i, j, int(t.searchsorted(r.s)), int(t.searchsorted(r.trigger))}
    for a, b in zip(t.searchsorted(edge), t.searchsorted(edge + 20)):
        end = min(b, j + 1)
        if a < end:
            indices.update((a + int(np.argmin(p[a:end])), a + int(np.argmax(p[a:end]))))
    keep = sorted(indices)
    # P&L in USD from the eventual fill, excluding costs. Before fill this
    # gives orientation only. Do not imply intrabar execution at the extrema.
    return np.column_stack((t[keep] - r.s, (p[keep] - r.entry) * r.side * 5)).ravel().tolist()


def examples(main, ledger):
    fields = ID + [
        "kind",
        "level",
        "mark",
        "band",
        "x_level_count",
        "x_volume_ok",
        "x_volume_surge",
        "x_clock_cash",
        "g_speed_change",
        "g_eff_change",
        "p_long",
        "p_short",
        "p_wait",
    ]
    sample = fills(ledger[ledger.policy == "v12"]).copy()
    trials = sample.merge(main[fields], on=ID, validate="m:1").sort_values(["date", "trigger"])
    prior = main[main.stage == 0].set_index(["date", "s", "d"]).p_wait
    samples = {"normal": [], "both": []}
    for r in trials.itertuples(index=False):
        case = dict(
            day=r.date,
            s=r.s,
            d=r.d,
            kind=r.kind,
            side=r.side,
            trigger=r.trigger,
            entry=int(r.entry_s),
            exit=int(r.exit_s),
            net=r.net,
            gross=r.gross,
            reason=r.reason,
            stop=5 * r.pts,
            level=(r.level - r.entry) * r.side * 5,
            radius=r.band * 5,
            speed=r.g_speed_change,
            eff=r.g_eff_change,
            levels=int(r.x_level_count),
            volume=round(2**r.x_volume_surge, 2) if r.x_volume_ok else None,
            long=r.p_long,
            short=r.p_short,
            wait=prior.at[(r.date, r.s, r.d)],
            trace=trace(r),
        )
        samples[r.scenario].append(case)
    return samples


def payload():
    primary, boost = get("summary"), get("boost")
    days = primary["days"]
    data = dict(
        days=days,
        coverage=primary["coverage"],
        boost=boost["coverage"],
        models={},
        secondary=get("boost-seconds")["one_second"]["accounts"]["v12"],
    )
    for prefix, results in (("", primary), ("boost-", boost)):
        trades = pd.read_csv(OUT / (prefix + "ledger.csv.gz"))
        diagnostics = get(prefix + "trades")
        for key, pair in results["accounts"].items():
            entry = data["models"][prefix + key] = {}
            for scenario, totals in pair.items():
                rows = trades[(trades.policy == key) & (trades.scenario == scenario)]
                values = (30000 + daily_pnl(rows, days).cumsum()).round(2)
                if values[-1] != totals["ending"]:
                    raise ValueError("Chart balance mismatch")
                entry[scenario] = dict(
                    stats=totals,
                    equity=values.tolist(),
                    slices=diagnostics.get(key, {}).get(scenario, {}),
                )
        if prefix:
            from tools.m12_extension import joined

            data["cases"] = examples(joined(), trades)
    data["magnitude"] = get("magnitude")
    data["stress"] = get("stress")
    data["scale"] = {name: get("scale-" + name) for name in ["control", "research"]}
    data["direction"] = {s: get("challenge")[s]["all"]["direction"] for s in ["normal", "both"]}
    return data


def render(data):
    encoded = json.dumps(data, default=encode, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    template = Path("quant/m12_report.html").read_text()
    if template.count("__DATA__") != 1:
        raise ValueError("Missing dashboard data slot")
    (OUT / "report.html").write_text(template.replace("__DATA__", encoded), encoding="utf-8")
    manifest()


if __name__ == "__main__":
    render(payload())
