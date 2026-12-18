"""Preregistered research comparison across independent accounts."""

import argparse
import json
from pathlib import Path

import pandas as pd

from .m2_sim import sessions
from .m4_account import daily_pnl, interval, stats
from .m4_freeze import digest
from .m5_account import CANDIDATES, NAMES, STRESS, checks, decision, predictions, simulate
from .m5_panel import OUT, STORE, dump

LOCK = OUT / "selection.json"
MIRROR = Path("docs/m5-selection.json")
ROOT = Path(__file__).parent
MODULES = (
    "m2_sim",
    "m3_engine",
    "m3_levels",
    "m3_replay",
    "m4_context",
    "m4_market",
    "m4_touch",
    "m4_account",
    "m4_learner",
    "m5_account",
    "m5_events",
    "m5_exits",
    "m5_market",
    "m5_panel",
    "m5_quality",
    "m5_structure",
    "m5_train",
    "m5_study",
)


def source_state():
    files = [ROOT / (k + ".py") for k in MODULES] + [Path("docs/m5-plan.md")]
    if Path("docs/m5-revision.md").exists():
        files.extend([Path("docs/m5-revision.md"), ROOT / "m5_revision.py"])
    return {p.name: digest(p) for p in files}


def frozen():
    return dict(
        source=source_state(),
        fits={p.name: digest(p) for p in sorted((OUT / "fits").glob("*.json")) if p.name < "2025"},
        revised={
            p.name: digest(p) for p in sorted((OUT / "revised").glob("*.json")) if p.name < "2025"
        },
        panels={p.name: digest(p) for p in sorted(STORE.glob("*.parquet")) if p.name < "2025"},
        development={
            k: digest(OUT / k)
            for k in ("predictions-2024.parquet", "development.csv", "validation.json")
        },
    )


def verify():
    record = json.loads(LOCK.read_bytes())
    state = frozen()
    if (
        any(record[k] != v for k, v in state.items())
        or len(state["fits"]) != 9
        or len(state["panels"]) != 10
        or len(state["revised"]) != 9
    ):
        raise ValueError("Frozen model or development evidence has changed")
    if not MIRROR.exists() or record != json.loads(MIRROR.read_bytes()):
        raise ValueError("Missing or conflicting Git record")
    return record


def compare(frame, years):
    calendar = [d for d in sessions() if int(d[:4]) in years]
    a = frame.loc[frame.date.str[:4].astype(int).isin(years)].reset_index(drop=True)
    checks(a)
    table, ledgers = {}, {}
    for key in NAMES:
        if key == "revision" and "rev_stack" not in a:
            continue
        signal = decision(a, key)
        table[key] = {}
        for stress in STRESS:
            rows = simulate(a, signal, stress)
            table[key][stress] = stats(rows, calendar)
            if stress == "normal":
                if key == "revision":
                    for k in ("structure", "market", "trees"):
                        rows[k] = a.loc[rows.index, "rev_" + k]
                ledgers[key] = rows
                for year in years:
                    cut = str(year)
                    table[key][cut] = stats(
                        rows[rows.date.str.startswith(cut)],
                        [d for d in calendar if d.startswith(cut)],
                    )
    return table, ledgers


def present(table):
    print("Policy             N       Net USD       Both    unresolved       daily CI")
    for k, t in table.items():
        a = t["normal"]
        print(
            f"{k:16s} {a['n']:4d}   {a['net']:10.2f} {t['both']['net']:10.2f}  {a['unresolved']:3d}    {a['ci'][0]:.2f} to {a['ci'][1]:.2f}"
        )


def choose(dev, val, whole):
    eligible = {}
    for k in CANDIDATES:
        a, b, total = dev[k]["normal"], val[k]["normal"], whole[k]
        if (
            a["net"] > 0
            and b["net"] > 0
            and a["n"] >= 150
            and b["n"] >= 50
            and total["both"]["net"] > 0
            and all(run[k][z]["unresolved"] == 0 for run in (dev, val, whole) for z in STRESS)
        ):
            eligible[k] = total["normal"]["ci"][0]
    return dict(
        chosen=max(eligible, key=eligible.get) if eligible else "stack",
        qualified=bool(eligible),
        eligible=eligible,
    )


def gates(t, baseline):
    a = t["normal"]
    return dict(
        sample=a["n"] >= 100,
        consistent=min(t["2025"]["net"], t["2026"]["net"]) > 0,
        stress=all(t[z]["net"] > 0 for z in ("fees", "delay", "both")),
        interval=a["ci"][0] > 0,
        drawdown=a["drawdown"] < 3000,
        resolved=all(t[z]["unresolved"] == 0 for z in STRESS),
        beats_m4=a["net"] > baseline["normal"]["net"],
    )


def save(path, ledgers):
    pd.concat([a.assign(policy=k) for k, a in ledgers.items()], ignore_index=True).to_csv(
        path, index=False
    )


def compare_m4(rows):
    old = OUT.parent / "model4"
    before = pd.read_csv(old / "final.csv")
    benchmark = json.loads((old / "final.json").read_bytes())["table"]["blend"]
    dates = [d for d in sessions() if d >= "2025"]
    delta = daily_pnl(rows, dates) - daily_pnl(before[before.policy == "blend"], dates)
    return dict(
        m4=benchmark,
        delta=dict(
            net=round(float(delta.sum()), 2), per_day=float(delta.mean()), ci=interval(delta, dates)
        ),
    )


def evaluate(stage):
    if stage == "test":
        record = verify()
        a = predictions(2026)
        pd.testing.assert_frame_equal(
            predictions(2024), a[a.date < "2025"], check_exact=True, check_dtype=False
        )
        table, ledgers = compare(a, [2025, 2026])
        ref = compare_m4(ledgers[record["chosen"]])
        hurdles = gates(table[record["chosen"]], ref["m4"])
        dump(
            OUT / "final.json",
            dict(
                table=table,
                chosen=record["chosen"],
                qualified=record["qualified"],
                **ref,
                hurdles=hurdles,
                passed=record["qualified"] and all(hurdles.values()),
            ),
        )
        save(OUT / "final.csv", ledgers)
        present(table)
        print(hurdles, ref["delta"])
        return
    a = predictions(2023 if stage == "dev" else 2024)
    dev, ledgers = compare(a, [2021, 2022, 2023])
    present(dev)
    if stage == "dev":
        dump(OUT / "pilot.json", dev)
        save(OUT / "pilot.csv", ledgers)
        return
    pd.testing.assert_frame_equal(
        predictions(2023),
        a.loc[a.date < "2024", ~a.columns.str.startswith("rev_")],
        check_dtype=False,
        check_exact=True,
    )
    val, _ = compare(a, [2024])
    whole, ledgers = compare(a, range(2021, 2025))
    chosen = choose(dev, val, whole)
    present(val)
    print("Frozen decision", chosen)
    if LOCK.exists():
        verify()
        raise ValueError("This study has already been frozen")
    save(OUT / "development.csv", ledgers)
    dump(OUT / "validation.json", dict(development=dev, validation=val, all=whole))
    dump(LOCK, dict(**chosen, through="2024-12-31", **frozen()))
    if MIRROR.exists() and MIRROR.read_bytes() != LOCK.read_bytes():
        raise ValueError("Retain separate records for a new experiment")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["dev", "freeze", "test"])
    evaluate(cli.parse_args().stage)
