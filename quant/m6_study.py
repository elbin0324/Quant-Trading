"""Keep development, model selection and the final historical comparison distinct."""

import argparse
import json
from pathlib import Path

from .m4_freeze import digest
from .m5_panel import dump
from .m6_account import simulate
from .m6_panel import OUT, STORE
from .m6_train import train

MODULES = """m2_sim m3_engine m3_levels m3_replay m3_context sp_gamma m4_context m4_market
m4_account m4_touch m4_replay m4_freeze m5_quality m5_exits m5_panel m6_account m6_learn
m6_exit m6_levels m6_panel m6_train m6_study""".split()
MIRROR = Path("docs/m6-selection.json")
LOCK = OUT / "selection.json"


def get(path):
    return json.loads(path.read_bytes())


def snapshot():
    paths = [Path("quant") / (k + ".py") for k in MODULES] + [
        Path("docs/m6-plan.md"),
        Path("tools/m6_walls.py"),
    ]
    keys = [
        f"{period}.{ext}" for period in ("development", "validation") for ext in ("csv.gz", "json")
    ]
    private = [
        f"{year}-{kind}.parquet"
        for year in range(2020, 2025)
        for kind in ("events", "pred", "controls", "menu")
    ]
    fits = {
        str(p.relative_to(OUT)): digest(p)
        for p in sorted((OUT / "fits").glob("*.json"))
        if p.name < "2025"
    }
    if len(fits) != 9:
        raise ValueError("Need nine completed development fits")
    return dict(
        source={str(p): digest(p) for p in paths},
        files={k: digest(OUT / k) for k in keys},
        fits=fits,
        panels={k: digest(STORE / k) for k in private},
    )


def qualify(dev, val):
    a, b = (q["table"]["engine"] for q in (dev, val))
    return bool(
        a["normal"]["n"] >= 150
        and b["normal"]["n"] >= 50
        and min(a["normal"]["net"], b["normal"]["net"]) > 0
        and a["both"]["net"] + b["both"]["net"] > 0
        and all(t["unresolved"] == 0 for z in (a, b) for t in z.values())
    )


def decision():
    return dict(
        qualified=qualify(get(OUT / "development.json"), get(OUT / "validation.json")),
        through="2024-12-31",
        policy="engine",
        **snapshot(),
    )


def check():
    if LOCK.read_bytes() != MIRROR.read_bytes() or decision() != get(LOCK):
        raise ValueError("Different frozen selection, code or private panels")
    return get(LOCK)


def final_gates(record, report):
    table = report["table"]["engine"]
    a = table["normal"]
    gates = dict(
        qualified=record["qualified"],
        sample=a["n"] >= 100,
        years=all(t["net"] > 0 for t in report["annual"]["engine"].values()),
        profit=all(v["net"] > 0 for v in table.values()),
        resolved=all(v["unresolved"] == 0 for v in table.values()),
        drawdown=a["drawdown"] < 3000,
        lower=a["ci"][0] > 0,
        benefit=report["paired"]["engine-touch"]["ci"][0] > 0,
    )
    return dict(gates=gates, passed=all(gates.values()))


def write(stage, record=None):
    report = simulate(stage)
    if stage == "final":
        report.update(final_gates(record, report))
    dump(OUT / (stage + ".json"), report)
    print(stage, "policy, closes, USD net, stressed, unresolved", flush=True)
    for name, t in report["table"].items():
        print(
            name,
            t["normal"]["n"],
            t["normal"]["net"],
            t["both"]["net"],
            t["normal"]["unresolved"],
            flush=True,
        )
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("train", "review", "freeze", "test"))
    choice = cli.parse_args().stage
    if choice == "test":
        frozen = check()
        train((2025, 2026))
        write("final", frozen)
        check()
    elif LOCK.exists():
        raise ValueError("Preserve the frozen study. Start a separate run for new research.")
    elif choice == "train":
        train(range(2020, 2025))
    elif choice == "review":
        write("development")
        write("validation")
    else:
        current = decision()
        if MIRROR.exists() and get(MIRROR) != current:
            raise ValueError("Keep a separate record of a new study")
        dump(LOCK, current)
        if not MIRROR.exists():
            MIRROR.write_bytes(LOCK.read_bytes())
        print("Engine qualified:", check()["qualified"])
