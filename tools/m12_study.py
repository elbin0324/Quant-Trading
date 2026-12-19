"""Run frozen account tests and sensitivity comparisons on the two scored panels."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from quant.m4_account import fills
from quant.m5_panel import dump
from quant.m6c_verify import CALENDAR
from quant.m12_account import ID, accounts
from quant.m12_execution import COLUMNS
from tools.m12_build import KEY, STORE, YEARS, dates, load

OUT = Path("artifacts/model12")
PUBLIC = [
    *ID,
    "mark",
    "level",
    "atr",
    "kind",
    "rule",
    "g_speed_change",
    "g_eff_change",
    "x_clock_cash",
    "x_level_near",
    "placebo_level_near",
    *COLUMNS,
    "p_long",
    "p_short",
    "best_side",
    "trade_side",
    "train_n",
    "p_wait",
    "wait_n",
    "wait",
    "v12_side",
    "geom_long",
    "geom_short",
    "geom_side",
    "geom_trade",
]


def csv(frame, name):
    frame.to_csv(
        OUT / f"{name}.csv.gz",
        index=False,
        compression={"method": "gzip", "compresslevel": 3, "mtime": 0},
    )


def manifest():
    files = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in sorted(OUT.iterdir())
        if p.is_file() and p.name != "sha256.json" and not p.name.startswith(".")
    }
    dump(OUT / "sha256.json", files)


def coverage(main):
    reports = {y: json.loads((STORE / (y + ".json")).read_text()) for y in YEARS + ["seconds"]}
    days = [d for y in YEARS[1:] for d in reports[y]["days"]]
    if days != CALENDAR:
        raise ValueError("Build does not cover the full scheduled calendar")
    total = Counter()
    for y in YEARS[1:]:
        total.update(reports[y]["counts"])
    if total["parents"] + total["rechecks"] != len(main):
        raise ValueError("Score population drift")
    initial = main.loc[main.stage == 0]
    checks = main.loc[main.stage == 1]
    feature_counts = {
        k: int(initial[k].sum()) for k in initial if k.startswith("x_") and k.endswith("_ok")
    }
    return dict(
        counts=total,
        features=feature_counts,
        by_part={y: r["counts"] for y, r in reports.items()},
        kinds=checks.kind.value_counts().to_dict(),
        aligned=int(initial.quality.eq("aligned").sum()),
        unverified=int(initial.quality.eq("unverified").sum()),
        waited=int(initial.wait.sum()),
        now=int(initial.v12_side.ne(0).sum()),
        later=int(checks.v12_side.ne(0).sum()),
        skipped=int((~initial.wait & initial.v12_side.eq(0)).sum()),
        passed_v11=int(initial.trade_side.ne(0).sum()),
        dates=[d for y in YEARS[1:] for d, a in reports[y]["days"].items() if a.get("missing")],
    )


def describe(panel, ledger):
    """Trade diagnostics. Never feed these realized fields back into a score."""
    out = {}
    for (policy, scenario), book in ledger.groupby(["policy", "scenario"]):
        r = fills(book)
        prefix = "n" if scenario == "normal" else "z"
        keys = KEY + ["trigger"]
        v = r.merge(
            panel[
                keys
                + [
                    "kind",
                    "x_clock_cash",
                    "x_level_near",
                    prefix + "_fixed_gross",
                    "p_long",
                    "p_short",
                ]
            ],
            how="left",
            on=keys,
            validate="one_to_one",
        )
        v["clock"] = v[prefix + "_fixed_gross"] * v.side - v.cost
        v["direction"] = v.side.eq(v.d).map({True: "follow", False: "fade"})
        v["result"] = v.net.gt(0).map({True: "win", False: "loss"})
        v["period"] = v.x_clock_cash.eq(1).map({True: "cash", False: "outside"})
        v["confidence"] = v[["p_long", "p_short"]].max(axis=1)
        v["near"] = v.x_level_near.eq(1).map({True: "near", False: "far"})

        def group(x):
            known = x.clock.notna()
            return dict(
                n=len(x),
                net=round(float(x.net.sum()), 2),
                gross=round(float(x.gross.sum()), 2),
                loss=int(x.net.lt(0).sum()),
                cost=round(float(x.cost.sum()), 2),
                favorable_before_loss=int(((x.high > x.cost) & (x.net < 0)).sum()),
                recovered=int(((x.net < 0) & (x.clock > 0)).sum()),
                fixed_n=int(known.sum()),
                clock_gain=round(float((x.clock - x.net).sum()), 2),
                predicted_best=round(float(x.confidence.sum()), 2),
            )

        out.setdefault(policy, {})[scenario] = {
            "all": group(v),
            **{
                col: {key: group(x) for key, x in v.groupby(col)}
                for col in ["reason", "kind", "result", "direction", "period", "near"]
            },
        }
    return out


def run(parts):
    OUT.mkdir(parents=True, exist_ok=True)
    main = load(["main"])
    if "accounts" in parts:
        dump(OUT / "fits.json", json.loads((STORE / "fits.json").read_text()))
        ledger, summary = accounts(main, CALENDAR)
        summary["coverage"] = coverage(main)
        dump(OUT / "summary.json", summary)
        dump(OUT / "trades.json", describe(main, ledger))
        csv(ledger, "ledger")
        print("accounts", summary["gates"], flush=True)
    if "offers" in parts:
        csv(main[PUBLIC], "offers")
        print("offers", len(main), flush=True)
    if "challenge" in parts:
        from tools.m12_challenge import study

        dump(OUT / "challenge.json", study(main))
        print("challenge", flush=True)
    if "seconds" in parts:
        from tools.m12_seconds import study

        dump(OUT / "seconds.json", study(load(["extra"]), main, dates(True)))
        print("seconds", flush=True)
    if "scale" in parts:
        from tools.m12_scale import study

        dump(OUT / "scale.json", study(main, CALENDAR))
        dump(OUT / "scale-control.json", study(main, CALENDAR, policy="always"))
        print("scale", flush=True)
    manifest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    choices = ["accounts", "offers", "challenge", "seconds", "scale"]
    cli.add_argument("--parts", nargs="+", choices=choices, default=choices)
    run(cli.parse_args().parts)
