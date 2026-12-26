"""Predict and replay the full management strategy on the same chronological orders."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_adapt, m9_entry, m9_exit, m9_state
from quant.m5_panel import dump
from tools import m8_risk as risk
from tools import m9_dynamic as dyn
from tools import m9_partial as pair
from tools.m9_bridge import load_context
from tools.m9_defense import checkpoint

ACTIONS = {"hold": "continue", "lock": "cut_one", "close": "cut_both", "trail": "cut_and_target"}
FIELDS = "entry_s entry first_s exit_s first_reason last_reason reason pts risk cost gross net first_net last_net low high intra_drawdown".split()


def intervene(raw, row, scenario, width):
    """Only a half-stop reached before any profit order can activate this extra node."""
    t, p = raw[:, 0].astype(int), raw[:, 1]
    delay, fee = risk.SCENARIOS[scenario]
    paths = m9_exit.replay(t, p, row, delay)
    first, runner = paths["scalp"], paths["runner"]
    if runner["stop_pts"] != width:
        raise ValueError("Width changed")
    j, early = checkpoint(t, p, row, runner, delay)
    if j is None or (first["barrier_s"] is not None and first["barrier_s"] <= t[j]):
        return None
    now = int(t[j])
    features = m9_state.features(raw[: j + 1], row, runner["entry_s"], now, width)
    return dict(
        idx=row.Index,
        date=row.date,
        now=now,
        scenario=scenario,
        x=features,
        paths={
            key: pair.combine(t, p, row, early, leg, width, fee)
            for key, leg in (("lock", runner), ("close", early), ("trail", first))
        },
    )


def paths(pool, tape):
    sample, states = [], []
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples():
            k = t.searchsorted(row.trigger, side="right")
            width = m9_exit.plans(t[:k], p[:k], row)["runner"]["stop_pts"]
            states.append(m9_state.features(raw[:k], row, row.trigger, row.trigger, width))
            for scenario in risk.SCENARIOS:
                item = intervene(raw, row, scenario, width)
                if item is not None:
                    sample.append(item)
    return sample, pd.DataFrame(states, index=pool.index)


def labels(r, current):
    if r["scenario"] != "normal":
        return dict.fromkeys(ACTIONS, np.nan)
    results = {"hold": current["normal"].at[r["idx"], "gross"]}
    results.update({k: p["gross"] for k, p in r["paths"].items()})
    return {k: v / 2 if v is not None else np.nan for k, v in results.items()}


def management(sample, current):
    Y = pd.DataFrame([labels(r, current) for r in sample])
    fit = m9_adapt.fit_predict(
        pd.DataFrame([r["x"] for r in sample]), Y, pd.Series([r["date"] for r in sample])
    )
    # Record which counterfactual was selected before attaching outcomes.
    output = {
        key: a.copy().assign(check_s=np.nan, early=pd.Series(index=a.index, dtype=object))
        for key, a in current.items()
    }
    for r, choice in zip(sample, fit.choice, strict=True):
        a = output[r["scenario"]]
        i = r["idx"]
        if a.at[i, "touch_s"] <= r["now"]:
            raise ValueError("Profit order already active")
        a.at[i, "check_s"] = r["now"]
        a.at[i, "early"] = ACTIONS[choice]
        if choice != "hold":
            leg = r["paths"][choice]
            for k in FIELDS:
                a.at[i, k] = leg.get(k, np.nan)
            for k in ("touch_choice", "fill_choice", "touch_s"):
                a.at[i, k] = np.nan
    for k in ("scenario", "idx", "date", "now"):
        fit[k] = [r[k] for r in sample]
    return output, fit


def restore(pool, source):
    def select(mode, scenario):
        a = source[source.scenario.eq(scenario) & source.policy.eq(mode)].set_index("idx")
        for k in ("date", "s", "trigger", "plan", "side", "score"):
            if not a.index.equals(pool.index) or not np.array_equal(pool[k], a[k]):
                raise ValueError("Order mismatch")
        return a.assign(agreement=pool.agreement).drop(columns=["selected", "policy"])

    return [{k: select(mode, k) for k in risk.SCENARIOS} for mode in ("dynamic", "runners")]


def study(frames, runners, screen, folder):
    blocks = {}
    ledger = []
    for scenario, all_rows in frames.items():
        ref = runners[scenario].assign(early=None, check_s=np.nan)
        for stage, years in risk.STAGES.items():
            days = [d for d in risk.CALENDAR if int(d[:4]) in years]
            stats = blocks.setdefault(stage, {})[scenario] = {}
            group = all_rows.date.isin(days)
            allowed = group & screen.trade
            tables = dict(
                integrated=all_rows[group],
                refit=all_rows[allowed],
                aligned=all_rows[group & all_rows.agreement.eq("agreed")],
                control=ref[allowed],
            )
            for key, a in tables.items():
                rows, skip = pair.free_account(a)
                if rows.reason.eq("unresolved").any():
                    raise ValueError("Unpriced outcome")
                b = pair.free_stats(rows, days)
                b.update(pair.detail(rows), **skip, **dyn.diagnostics(rows, days))
                b["passing"] = len(a)
                b["settlement_drawdown"] = pair.realized_drawdown(risk.fills(rows))
                b["early_actions"] = risk.fills(rows).early.value_counts().to_dict()
                control = ref.loc[a.index]
                baseline, _ = pair.free_account(control)
                b["vs_runners"] = risk.paired(rows, baseline, a, days)
                stats[key] = b
                signed = a.assign(
                    idx=a.index,
                    policy=key,
                    selected=a.index.isin(rows.index).astype(int),
                    est_gross=screen.gross,
                    train_n=screen.train_n,
                )
                ledger.append(
                    signed[dyn.COLUMNS + ["check_s", "early", "est_gross", "train_n", "agreement"]]
                )
    dyn.save_csv(pd.concat(ledger, ignore_index=True), folder / "integrated.csv.gz")
    return blocks


def run(folder=dyn.OUT, tape=Path("data/m2")):
    offers, _, _, sources = risk.sources(Path("artifacts/model8"), current=True)
    pool = pair.free_signals(offers, load_context(Path("artifacts/m8_private")))
    ledger = pd.read_csv(folder / "dynamic.csv.gz", float_precision="round_trip", low_memory=False)
    dynamic, runners = restore(pool, ledger)
    sample, X = paths(pool, tape)
    print("Checkpoints", len(sample), flush=True)
    frames, fit = management(sample, dynamic)
    dyn.save_csv(fit, folder / "early.csv.gz")
    screen = m9_entry.entry(X, frames["normal"].gross, pool.date)
    periods = study(frames, runners, screen, folder)
    h = hashlib.sha256(Path("docs/m9-integrated.md").read_bytes()).hexdigest()
    dump(folder / "integrated.json", dict(sources=sources, protocol_sha256=h, periods=periods))
    for stage, block in periods.items():
        for scenario, stats in block.items():
            print(stage, scenario, [(k, b["n"], b["net"]) for k, b in stats.items()])


if __name__ == "__main__":
    run()
