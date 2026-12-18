"""Learn and compare three-contract scaling, ratcheting and joint management."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m9_adapt, m9_entry, m9_exit, m9_runner, m9_state, m9_three
from quant.m5_panel import dump
from tools import m8_risk as risk
from tools import m9_dynamic as dyn
from tools import m9_partial as pair
from tools.m9_bridge import breakdown, load_context
from tools.m9_defense import checkpoint

MODES = ("runners", "first", "second", "ladder", "step", "trail", "early", "managed", "dynamic")
SCREENS = ("all", "prior", "refit")
OPTIONS = {
    "fill": ("ladder", "lock", "close", "follow"),
    "touch": ("runners", "one", "first", "managed"),
    "early": ("profit", "cut1", "cut3", "cut2"),
}
EXTRA = (
    "second_s second_reason second_net early_s early_choice prior refit est_gross train_n".split()
)


def records(raw, t, p, row, scenario, width):
    from quant.m9_ratchet import ratchets

    delay, fee = risk.SCENARIOS[scenario]
    plans = m9_exit.replay(t, p, row, delay)
    a, b, c = plans["scalp"], plans["stop"], plans["runner"]
    if c["stop_pts"] != width:
        raise ValueError("Changed structural stop")

    def x(when):
        return m9_state.features(
            raw[: t.searchsorted(when, side="right")], row, c["entry_s"], when, width
        )

    clock = dyn.first_touch(t, p, row.side, a)
    early, cut = checkpoint(t, p, row, c, delay)
    if early is not None and clock is not None and t[early] >= clock:
        early = None
    legs = dict(
        runners=(c, c, c), first=(a, a, a), second=(b, b, b), ladder=(a, b, c), one=(a, c, c)
    )
    legs.update(ratchets(t, p, row, plans, delay, fee))
    fill = m9_runner.eligible(b, c)
    if fill:
        if a["reason"] != "target" or a["exit_s"] > b["exit_s"]:
            raise ValueError("Missing earlier partial fill")
        rest = m9_runner.alternatives(t, p, row, b, c, delay, fee)
        legs.update(
            lock=(a, b, rest["lock"]), close=(a, b, rest["close"]), follow=(a, b, rest["trail"])
        )
    if early is not None:
        legs.update(cut1=(cut, c, c), cut2=(cut, cut, c), cut3=(cut, cut, cut))
    return dict(
        idx=row.Index,
        date=row.date,
        scenario=scenario,
        touch_s=clock,
        runner_barrier_s=c["barrier_s"],
        early_s=int(t[early]) if early is not None else None,
        early=x(t[early]) if early is not None else None,
        touch=x(clock) if clock is not None else None,
        fill=x(b["exit_s"]) if fill else None,
        paths={key: m9_three.combine(t, p, row, v, fee) for key, v in legs.items()},
    )


def price(pool, tape):
    data, states = [], []
    for day, group in pool.groupby("date", sort=False):
        raw = risk.read(tape / f"{day}.npy")
        t, p = raw[:, 0].astype(int), raw[:, 1]
        for row in group.itertuples():
            k = t.searchsorted(row.trigger, side="right")
            width = m9_exit.plans(t[:k], p[:k], row)["runner"]["stop_pts"]
            states.append(m9_state.features(raw[:k], row, row.trigger, row.trigger, width))
            for scenario in risk.SCENARIOS:
                data.append(records(raw, t, p, row, scenario, width))
    return data, pd.DataFrame(states, index=pool.index)


def labels(r, node):
    if r["scenario"] != "normal":
        return dict.fromkeys(m9_adapt.ACTIONS, np.nan)

    def value(p):
        if p["gross"] is None:
            return np.nan
        # Identical fees in paired contrasts. Recover the final leg's gross.
        return p["last_net"] + p["cost"] / 3 if node == "fill" else p["gross"] / 3

    return {
        key: value(r["paths"][name])
        for key, name in zip(m9_adapt.ACTIONS, OPTIONS[node], strict=True)
    }


def train(data, node):
    batch = [r for r in data if r[node] is not None]
    estimates = m9_adapt.fit_predict(
        pd.DataFrame([r[node] for r in batch]),
        pd.DataFrame([labels(r, node) for r in batch]),
        pd.Series([r["date"] for r in batch]),
    )
    for k in ("idx", "scenario", "date"):
        estimates[k] = [r[k] for r in batch]
    estimates["node"] = node
    for r, method in zip(batch, estimates.choice, strict=True):
        r[node + "_choice"] = method
    out = dict(fill="managed", touch="profit", early="dynamic")[node]
    routes = dict(zip(m9_adapt.ACTIONS, OPTIONS[node], strict=True))
    for r in data:
        paths = r["paths"]
        paths[out] = paths[routes[r.get(node + "_choice", "hold")]]
    return estimates


def execution(r, mode):
    early = r.get("early_choice") if mode == "dynamic" else None
    touch = r.get("touch_choice") if mode == "dynamic" and early in (None, "hold") else None
    fill = r.get("fill_choice") if mode == "managed" or touch == "trail" else None
    return dict(
        r["paths"][mode],
        early_s=r["early_s"],
        touch_s=r["touch_s"],
        runner_barrier_s=r["runner_barrier_s"],
        early_choice=early,
        touch_choice=touch,
        fill_choice=fill,
    )


def measure(a, rows, skip, dates, refs):
    if rows.reason.eq("unresolved").any():
        raise ValueError("Incomplete three-contract replay")
    done = risk.fills(rows)
    stats = pair.free_stats(rows, dates)
    stats.update(pair.detail(rows), **skip, **dyn.diagnostics(rows, dates))
    stats["early_actions"] = done.early_choice.value_counts().to_dict()
    stats["settlement_drawdown"] = m9_three.realized_drawdown(done)
    stats["passing"] = len(a)
    stats["three_fills"] = int(
        ((done.first_s < done.second_s) & (done.second_s < done.exit_s)).sum()
    )
    for key, base in refs.items():
        stats["vs_" + key] = risk.paired(rows, base, a, dates)
        same = risk.fills(base)
        counter = a.loc[same.index]
        if not counter.net.isna().any():
            stats["vs_" + key].update(
                effects=breakdown(same.net, counter.net),
                fixed_ci=risk.interval(
                    risk.daily_pnl(counter, dates) - risk.daily_pnl(same, dates), dates
                ),
            )
    return stats


def simulate(pool, screen, data, output):
    blocks, ledger = {}, []
    signals = pool.drop(columns=["pts", "target_pts"])
    for scenario in risk.SCENARIOS:
        batch = [r for r in data if r["scenario"] == scenario]
        if [r["idx"] for r in batch] != list(pool.index):
            raise ValueError("Shifted offers")
        panels = {
            k: pd.concat([signals, pd.DataFrame([execution(r, k) for r in batch])], axis=1)
            for k in MODES
        }
        for stage, years in risk.STAGES.items():
            dates = [d for d in risk.CALENDAR if int(d[:4]) in years]
            block = blocks.setdefault(stage, {})[scenario] = {}
            period = pool.date.isin(dates)
            take = {key: pd.Series(0, index=pool.index) for key in MODES}
            for bit, gate in enumerate(SCREENS):
                allowed = period if gate == "all" else period & screen[gate].eq(1)
                a = {k: v[allowed] for k, v in panels.items()}
                accounts = {key: pair.free_account(df) for key, df in a.items()}
                refs = {k: accounts[k][0] for k in ("runners", "ladder")}
                block[gate] = {}
                for key, (rows, skips) in accounts.items():
                    take[key].loc[rows.index] += 1 << bit
                    block[gate][key] = measure(a[key], rows, skips, dates, refs)
            for key, df in panels.items():
                table = pd.concat([df[period], screen[period]], axis=1)
                table = table.assign(
                    stage=stage, scenario=scenario, policy=key, idx=table.index, selected=take[key]
                )
                ledger.append(table[dyn.COLUMNS + EXTRA])
    dyn.save_csv(pd.concat(ledger, ignore_index=True), output / "ladder.csv.gz")
    return blocks


def run(folder=dyn.OUT, tape=Path("data/m2")):
    offers, _, _, sources = risk.sources(Path("artifacts/model8"), current=True)
    pool = pair.free_signals(offers, load_context(Path("artifacts/m8_private")))
    data, x = price(pool, tape)
    print("Paths", len(data), flush=True)
    scores = pd.concat([train(data, node) for node in OPTIONS], ignore_index=True)
    dyn.save_csv(scores, folder / "ladder-actions.csv.gz")
    normal = [r["paths"]["dynamic"]["gross"] for r in data if r["scenario"] == "normal"]
    estimate = m9_entry.entry(x, pd.Series(normal) * 2 / 3, pool.date)
    prior = pd.read_csv(folder / "integrated.csv.gz", usecols=["scenario", "policy", "idx"])
    passed = prior[prior.policy.eq("refit") & prior.scenario.eq("normal")].idx
    screen = pd.DataFrame(
        dict(
            prior=pool.index.isin(passed).astype(int),
            refit=estimate.trade.astype(int),
            est_gross=estimate.gross * 1.5,
            train_n=estimate.train_n,
        )
    )
    print("Entry counts", screen[["prior", "refit"]].sum(), flush=True)
    periods = simulate(pool, screen, data, folder)
    h = hashlib.sha256(Path("docs/m9-ladder.md").read_bytes()).hexdigest()
    dump(folder / "ladder.json", dict(sources=sources, protocol_sha256=h, periods=periods))
    for stage, block in periods.items():
        for scenario, stats in block.items():
            for gate, result in stats.items():
                print(stage, scenario, gate, [b["net"] for b in result.values()])


if __name__ == "__main__":
    run()
