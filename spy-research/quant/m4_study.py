"""Model 4 preregistered portfolio comparisons and economic acceptance checks."""

import argparse
import json

import numpy as np
import pandas as pd

from .m2_sim import sessions
from .m4_account import daily_pnl, interval, simulate, stats
from .m4_freeze import state, verify
from .m4_hypothesis import score as opening
from .m4_replay import DEST, encode

STRESS = {
    "normal": {},
    "delay": {"slow": True},
    "fees": {"extra": True},
    "both": {"slow": True, "extra": True},
}


def read(end, folder=DEST):
    return pd.read_csv(
        folder / f"actions-{end}.csv.gz", float_precision="round_trip", low_memory=False
    )


def forecasts(frame):
    a = frame.learned.to_numpy()
    b = frame.analogs.to_numpy()
    scores = dict(
        blend=(a + b) / 2,
        learned=a,
        analogs=b,
        agree=np.where(np.minimum(a, b) > 0, (a + b) / 2, 0.0),
        opening=opening(frame),
        raw=np.where(frame.raw.to_numpy() > 6, frame.raw.to_numpy(), 0.0),
        chart=frame.chart.to_numpy(),
        clock=(frame.plan == "clock").to_numpy(float),
    )
    if "revision" in frame:
        scores["revision"] = frame.revision.to_numpy()
    return scores


def compare(frame, years, stress=False):
    years = tuple(str(y) for y in years)
    a = frame.loc[frame.date.str[:4].isin(years)].reset_index(drop=True)
    calendar = [d for d in sessions() if d[:4] in years]
    report, ledgers = {}, {}
    for name, score in forecasts(a).items():
        shifts = {}
        for key, opts in STRESS.items():
            if not stress and key not in ("normal", "fees"):
                continue
            trades = simulate(a, score, **opts)
            shifts[key] = stats(trades, calendar)
            if key == "normal":
                ledgers[name] = trades
        for y in years:
            part = ledgers[name]
            shifts[y] = stats(
                part.loc[part.date.str.startswith(y)], [d for d in calendar if d.startswith(y)]
            )
        report[name] = shifts
    delta = daily_pnl(ledgers["learned"], calendar) - daily_pnl(ledgers["chart"], calendar)
    return (
        report,
        ledgers,
        dict(net=float(delta.sum()), mean=float(delta.mean()), ci=interval(delta, calendar)),
    )


def choose(dev, validation, allperiod):
    ranking = {}
    for k in ("blend", "learned", "analogs", "agree", "opening", "revision"):
        if k not in allperiod:
            continue
        d = dev[k]["normal"]
        v = validation[k]["normal"]
        both = allperiod[k]
        if (
            d["net"] > 0
            and v["net"] > 0
            and d["n"] >= 100
            and v["n"] >= 30
            and both["fees"]["net"] > 0
            and both["normal"]["unresolved"] == 0
        ):
            ranking[k] = both["normal"]["ci"][0]
    return dict(
        chosen=max(ranking, key=ranking.get) if ranking else "blend",
        qualified=bool(ranking),
        eligible=ranking,
    )


def hurdles(test):
    normal = test["normal"]
    return dict(
        sample=normal["n"] >= 100,
        consistent=all(test[str(y)]["net"] > 0 for y in (2025, 2026)),
        stress=all(test[k]["net"] > 0 for k in ("delay", "fees", "both")),
        interval=normal["ci"][0] > 0,
        drawdown=normal["drawdown"] < 3000,
        resolved=not any(test[k]["unresolved"] for k in STRESS),
    )


def present(table):
    print(
        "rule          N    net        gross        DD       95% per day  | +2 ticks     unresolved",
        flush=True,
    )
    for k, parts in table.items():
        r = parts["normal"]
        print(
            f"{k:10} {r['n']:5} {r['net']:10.2f} {r['gross']:10.2f} {r['drawdown']:9.2f} {r['ci'][0]:8.2f} {r['ci'][1]:7.2f}  {parts['fees']['net']:10.2f} {r['unresolved']}"
        )


def dump(path, obj):
    path.write_text(json.dumps(obj, allow_nan=False, default=encode, indent=2) + "\n")


def save_ledger(path, ledgers):
    df = pd.concat([r.assign(policy=k) for k, r in ledgers.items()], ignore_index=True)
    df.to_csv(path, index=False)


def evaluate(stage):
    final = stage == "test"
    frozen = DEST / "selection.json"
    if final and not frozen.exists():
        raise ValueError("No frozen selection")
    data = read(2026 if final else 2024)
    if final:
        verify(DEST, data)
    if final or stage == "freeze":
        from .m4_revision import add

        data = add(data)
    if stage == "dev":
        table, _, delta = compare(data, range(2021, 2024))
        present(table)
        print("Richer context incremental", delta)
        dump(DEST / "development.json", table)
    elif stage == "freeze":
        dev, _, _ = compare(data, range(2021, 2024))
        val, _, _ = compare(data, [2024])
        whole, ledgers, delta = compare(data, range(2021, 2025), True)
        selection = choose(dev, val, whole)
        selection.update(
            through="2024-12-31",
            **state(DEST),
        )
        if frozen.exists() and json.loads(frozen.read_text()) != selection:
            raise ValueError("Frozen decision differs")
        dump(
            DEST / "validation.json", dict(development=dev, validation=val, all=whole, delta=delta)
        )
        dump(frozen, selection)
        save_ledger(DEST / "development.csv", ledgers)
        print("2021-23")
        present(dev)
        print("2024")
        present(val)
        print("combined")
        present(whole)
        print(selection)
    else:
        choice = json.loads(frozen.read_text())
        table, ledgers, delta = compare(data, [2025, 2026], True)
        gate = hurdles(table[choice["chosen"]])
        passed = choice["qualified"] and all(gate.values())
        save_ledger(DEST / "final.csv", ledgers)
        dump(
            DEST / "final.json",
            dict(table=table, selection=choice, delta=delta, hurdles=gate, passed=passed),
        )
        present(table)
        print("Hurdles", gate, "Passed", passed, "Additional context", delta)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["dev", "freeze", "test"])
    evaluate(p.parse_args().stage)
