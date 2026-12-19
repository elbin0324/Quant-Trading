"""Exploratory sequential boosting following the empty primary trading screen."""

import argparse
from time import monotonic

import numpy as np
import pandas as pd

from quant.m5_panel import dump, write_table
from quant.m6c_verify import CALENDAR
from quant.m12_account import ID, accounts
from tools import m12_challenge, m12_scale, m12_seconds
from tools.m12_build import STORE, YEARS, dates, load
from tools.m12_study import OUT, csv, describe, manifest

POLICIES = ("always", "v11", "late", "v12")
SCORES = "p_long p_short best_side trade_side p_wait wait v12_side train_n wait_n".split()


def fit():
    from quant.m12_boost import fit_predict

    start = monotonic()
    panel, extra = load(YEARS), load(["seconds"])
    pred, audit = fit_predict(panel, extra=extra)
    dump(OUT / "boost-fits.json", audit)
    for part, features, scores in [
        ("boost", panel, pred.iloc[: len(panel)]),
        ("boost-extra", extra, pred.iloc[len(panel) :]),
    ]:
        if not features.index.equals(scores.index):
            raise ValueError("Unexpected score alignment")
        frame = pd.concat([features[ID], scores[SCORES]], axis=1, verify_integrity=True)
        frame = frame[frame.date >= "2021"]
        if (
            frame[["p_long", "p_short"]].isna().any().any()
            or frame.p_wait.isna().ne(frame.stage.eq(1)).any()
        ):
            raise ValueError("Incomplete fitted values")
        write_table(STORE / f"{part}.parquet", frame)
        csv(frame, part)
        print(part, len(frame), round(monotonic() - start, 1), flush=True)


def joined(extra=False):
    source = load(["extra" if extra else "main"])
    scores = load(["boost-extra" if extra else "boost"])
    if not scores[ID].equals(source[ID]):
        raise ValueError("Score keys do not match")
    return pd.concat([source.drop(columns=SCORES), scores[SCORES]], axis=1, verify_integrity=True)


def calibration(rows):
    """Fixed dollar bands, scored on all offers. No risk or capacity filtering."""
    gross = rows[["p_long", "p_short"]].max(axis=1).to_numpy() + 3.72
    net = np.where(rows.best_side == 1, rows.n_long_net, rows.n_short_net)
    action = np.where(rows.best_side == 1, rows.n_long_reason, rows.n_short_reason)
    groups = {
        "all": np.ones(len(rows), bool),
        "pass": gross > 3.72,
        "below_one": gross <= 1,
        "one_to_cost": (gross > 1) & (gross <= 3.72),
        "cost_to_five": (gross > 3.72) & (gross <= 5),
        "over_five": gross > 5,
    }
    out = {}
    for name, mask in groups.items():
        valid = mask & np.isfinite(net)
        traded = valid & (action != "cancel")
        out[name] = dict(
            rows=int(mask.sum()),
            known=int(valid.sum()),
            fills=int(traded.sum()),
            days=int(rows.date[valid].nunique()),
            predicted=float(np.mean(gross[valid]) - 3.72) if valid.any() else None,
            actual=float(np.mean(net[valid])) if valid.any() else None,
            ordinary_gross=float(net[traded].mean() + 3.72) if traded.any() else None,
            stop_fraction=float(np.mean(action[traded] == "stop")) if traded.any() else None,
        )
    return out


def report():
    main = joined()
    ledger, summary = accounts(main, CALENDAR, POLICIES)
    csv(ledger, "boost-ledger")
    parts = main[main.stage == 0], main[main.stage == 1]
    summary["calibration"] = {key: calibration(part) for key, part in zip(["now", "later"], parts)}
    summary["coverage"] = dict(
        waited=int(main.wait.sum()),
        now=int(parts[0].v12_side.ne(0).sum()),
        later=int(parts[1].v12_side.ne(0).sum()),
        passed_v11=int(parts[0].trade_side.ne(0).sum()),
    )
    dump(OUT / "boost.json", summary)
    dump(OUT / "boost-trades.json", describe(main, ledger))
    print("V12 exploratory", summary["coverage"], summary["gates"], flush=True)
    dump(OUT / "boost-challenge.json", m12_challenge.study(main))
    dump(OUT / "boost-seconds.json", m12_seconds.study(joined(extra=True), main, dates(True)))
    main["research_side"] = main.v12_side
    dump(OUT / "scale-research.json", m12_scale.study(main, CALENDAR, policy="research"))
    manifest()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--reuse", action="store_true")
    if not cli.parse_args().reuse:
        fit()
    report()
