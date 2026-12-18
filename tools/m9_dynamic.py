"""Relearn the first profit decision and the remaining stop on expanding annual history."""

import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_adapt as learn
from quant import m9_exit, m9_runner, m9_state
from quant.m5_panel import dump
from tools import m8_risk as risk
from tools import m9_partial as pair
from tools.m9_bridge import load_context, usd

OUT = Path("artifacts/model9")
MODES = (*pair.METHODS, "adaptive", "dynamic")
TOUCH = dict(hold="runners", lock="split", close="targets", trail="adaptive")
COLUMNS = (
    "stage scenario policy idx date s trigger score plan side entry_s entry first_s exit_s "
    "first_reason last_reason reason pts risk cost gross net first_net last_net selected touch_s "
    "touch_choice fill_choice low high intra_drawdown runner_barrier_s"
).split()


def first_touch(t, p, side, leg):
    """Require an actual favorable barrier, before learning what happens on the fill."""
    when = leg["barrier_s"]
    if when is None:
        return None
    i = t.searchsorted(when)
    if t[i] != when:
        raise ValueError("Unobserved touch")
    return when if (p[i] - leg["target"]) * side >= 0 else None


def records(raw, row, scenario):
    delay, fee = risk.SCENARIOS[scenario]
    t, p = raw[:, 0].astype(int), raw[:, 1]
    paths = m9_exit.replay(t, p, row, delay)
    first, runner = paths["scalp"], paths["runner"]
    width = runner["stop_pts"]
    clock = first_touch(t, p, row.side, first)
    touch = fill = None
    if clock is not None:
        touch = m9_state.features(raw, row, first["entry_s"], clock, width)
    if m9_runner.eligible(first, runner):
        if touch is None:
            raise ValueError("No target preceding fill")
        fill = m9_state.features(raw, row, first["entry_s"], first["exit_s"], width)
    second = m9_runner.alternatives(t, p, row, first, runner, delay, fee)

    def join(a, b):
        return pair.combine(t, p, row, a, b, width, fee)

    priced = {name: join(first, leg) for name, leg in second.items()}
    priced.update(runners=join(runner, runner), targets=join(first, first))
    return dict(
        date=row.date,
        idx=row.Index,
        scenario=scenario,
        touch_s=clock,
        runner_barrier_s=runner["barrier_s"],
        touch=touch,
        fill=fill,
        paths=priced,
        outcomes={key: value["gross"] for key, value in second.items()},
    )


def price(pool, tape):
    data = []
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        for row in group.itertuples():
            for scenario in risk.SCENARIOS:
                data.append(records(raw, row, scenario))
    return data


def targets(rec, node):
    if rec["scenario"] != "normal":
        return dict.fromkeys(learn.ACTIONS, np.nan)
    if node == "fill":
        return rec["outcomes"]
    labels = {}
    for label, name in TOUCH.items():
        value = rec["paths"][name]["gross"]
        labels[label] = value / 2 if value is not None else np.nan
    return labels


def decide(data, node):
    ready = [r for r in data if r[node] is not None]
    X = pd.DataFrame([r[node] for r in ready])
    Y = pd.DataFrame([targets(r, node) for r in ready])
    dates = pd.Series([r["date"] for r in ready])
    decision = learn.fit_predict(X, Y, dates)
    for r, item in zip(ready, decision.itertuples(index=False), strict=True):
        r[node + "_choice"] = item.choice
    for r in data:
        paths = r["paths"]
        if node == "fill":
            paths["split"], paths["tighten"] = paths["hold"], paths["lock"]
            paths["adaptive"] = paths[r.get("fill_choice", "hold")]
        else:
            paths["dynamic"] = paths[TOUCH[r.get("touch_choice", "hold")]]
    decision["node"] = node
    decision["date"] = dates
    for field in ("idx", "scenario"):
        decision[field] = [r[field] for r in ready]
    return decision


def assemble(pool, records, mode):
    if list(pool.index) != [rec["idx"] for rec in records]:
        raise ValueError("Changed order")

    def pick(r):
        p = r["paths"][mode]
        touch = r.get("touch_choice") if mode == "dynamic" else None
        fill = r.get("fill_choice") if mode == "adaptive" or touch == "trail" else None
        return dict(
            p,
            touch_s=r["touch_s"],
            runner_barrier_s=r["runner_barrier_s"],
            touch_choice=touch,
            fill_choice=fill,
        )

    paths = pd.DataFrame([pick(r) for r in records], index=pool.index)
    return pd.concat([pool.drop(columns=["pts", "target_pts"]), paths], axis=1)


def save_csv(frame, path):
    with (
        path.open("wb") as file,
        gzip.GzipFile(filename="", fileobj=file, mode="wb", mtime=0, compresslevel=5) as target,
    ):
        frame.to_csv(target, index=False)


def diagnostics(rows, dates):
    done = risk.fills(rows)
    gaps = done[done.reason.eq("gap")]
    losses = done[done.net < 0]

    def by(x):
        return {
            name: dict(n=len(b), net=usd(b.net.sum()), gross=usd(b.gross.sum()))
            for name, b in done.groupby(x)
        }

    return dict(
        gap_net=usd(gaps.net.sum()),
        active_net_ex_gaps=usd(done.net.sum() - gaps.net.sum()),
        loss_total=usd(losses.net.sum()),
        gross_losers=int((done.gross < 0).sum()),
        cost_flips=int(((done.gross >= 0) & (done.net < 0)).sum()),
        by_exit=by("last_reason"),
        by_signal=by("plan"),
        by_agreement=by("agreement"),
        touch_actions=done.touch_choice.value_counts().to_dict(),
        fill_actions=done.fill_choice.value_counts().to_dict(),
        curve=np.cumsum(np.rint(risk.daily_pnl(rows, dates) * 100).astype("int64")).tolist(),
    )


def summarize(pool, data, output, reference):
    blocks = {}
    ledger = []
    for scenario in risk.SCENARIOS:
        observations = [rec for rec in data if rec["scenario"] == scenario]
        controls = {mode: assemble(pool, observations, mode) for mode in MODES}
        for stage, years in risk.STAGES.items():
            dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
            status = blocks.setdefault(stage, {})[scenario] = dict()
            signals = {key: df[df.date.isin(dates)] for key, df in controls.items()}
            ordered = {key: pair.free_account(frame) for key, frame in signals.items()}
            for mode, a in signals.items():
                rows, skip = ordered[mode]
                if rows.reason.eq("unresolved").any():
                    raise ValueError("Unpriced leg. Withhold comparison")
                info = pair.free_stats(rows, dates)
                info.update(pair.detail(rows), **skip, **diagnostics(rows, dates))
                info["settlement_drawdown"] = pair.realized_drawdown(risk.fills(rows))
                for ctrl in ("runners", "split"):
                    base = ordered[ctrl][0]
                    paired = risk.paired(rows, base, a, dates)
                    paired["fixed_ci"] = (
                        risk.interval(
                            risk.daily_pnl(a.loc[risk.fills(base).index], dates)
                            - risk.daily_pnl(base, dates),
                            dates,
                        )
                        if not paired["fixed_unresolved"]
                        else None
                    )
                    info["vs_" + ctrl] = paired
                if mode in pair.METHODS:
                    old = reference[stage][scenario][mode]
                    for k in (
                        "n",
                        "active",
                        "gross",
                        "cost",
                        "net",
                        "risk_overruns",
                        "marked_drawdown",
                        "settlement_drawdown",
                        "partial",
                        "counts",
                    ):
                        if info[k] != old[k]:
                            raise ValueError((k, stage, scenario, mode, info[k], old[k]))
                status[mode] = info
                b = a.assign(
                    stage=stage,
                    scenario=scenario,
                    policy=mode,
                    idx=a.index,
                    selected=a.index.isin(rows.index).astype(int),
                )
                ledger.append(b[COLUMNS])
    save_csv(pd.concat(ledger, ignore_index=True), output / "dynamic.csv.gz")
    return blocks


def run(tape=Path("data/m2"), output=OUT):
    offers, _, _, sources = risk.sources(Path("artifacts/model8"), current=True)
    pool = pair.free_signals(offers, load_context(Path("artifacts/m8_private")))
    data = price(pool, tape)
    print("Paths calculated", len(data), flush=True)
    forecasts = pd.concat([decide(data, node) for node in ("fill", "touch")], ignore_index=True)
    save_csv(forecasts, output / "actions.csv.gz")
    print("Node decisions", forecasts.groupby(["node", "scenario", "choice"]).size(), flush=True)
    reference = json.loads((output / "partial-open.json").read_bytes())["periods"]
    periods = summarize(pool, data, output, reference)
    protocol = hashlib.sha256(Path("docs/m9-dynamic.md").read_bytes()).hexdigest()
    report = dict(
        sources=sources, protocol_sha256=protocol, contracts=2, passing=len(pool), periods=periods
    )
    dump(output / "dynamic.json", report)
    for stage, block in periods.items():
        for scenario, status in block.items():
            print(stage, scenario, {k: r["net"] for k, r in status.items()})


if __name__ == "__main__":
    run()
