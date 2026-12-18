"""Paired Model 6 entry timing on ordinary contacts, before account restrictions."""

import argparse
import json
from pathlib import Path

import numpy as np

PLANS = ("touch", "delay", "reject")
PAIRS = (("delay", "touch"), ("reject", "touch"), ("reject", "delay"))
FIELDS = "side entry_s entry exit_s exit reason gross stop".split()
COLUMNS = ["date", "s", "d", "pts", *(f"{k}_{f}" for k in PLANS for f in FIELDS)]
FEE, DRAWS, SEED = 372, 5000, 4017  # Integer cents per round trip.


class Months:
    """Keep all observations from a month together and pair resamples across plans."""

    def __init__(self, dates):
        labels, self.index = np.unique(dates.str[:7], return_inverse=True)
        self.n = len(labels)
        self.draws = np.random.default_rng(SEED).integers(self.n, size=(DRAWS, self.n))

    def summary(self, cents, mask=None):
        """Mean USD per eligible contact, optionally conditional on a stated subset."""
        if mask is None:
            mask = np.ones(len(cents), dtype=bool)
        if not mask.any():
            return dict(n=0, net=0.0, mean=None, ci95=None)
        m = self.index[mask]
        totals = np.bincount(m, weights=cents[mask], minlength=self.n)
        sizes = np.bincount(m, minlength=self.n)
        n = sizes[self.draws].sum(axis=1)
        good = n > 0
        sampled = totals[self.draws[good]].sum(axis=1) / (100 * n[good])
        return dict(
            n=int(mask.sum()),
            net=int(cents[mask].sum()) / 100,
            mean=float(cents[mask].mean() / 100),
            ci95=np.quantile(sampled, [0.025, 0.975]).tolist() if self.n > 1 else None,
        )


def _path(a, plan):
    """Independently recover filled USD cents from prices and check the common geometry."""
    x = {k: a[f"{plan}_{k}"].to_numpy(str if k == "reason" else float) for k in FIELDS}
    reason = x["reason"]
    closed = np.isin(reason, ("stop", "time", "gap"))
    absent = np.isin(reason, ("skip", "cancel"))
    side = -a.d.to_numpy()
    gross = 500 * side * (x["exit"] - x["entry"])
    if (
        not np.all(closed | absent)
        or not np.all(side == x["side"])
        or not np.all(np.isin(side, (-1, 1)))
        or not np.all(np.isfinite(gross[closed]) & (gross[closed] % 125 == 0))
        or not np.all(gross[closed] == x["gross"][closed] * 100)
        or not np.all(x["gross"][absent] == 0)
        or not np.array_equal(np.isfinite(x["entry"]), closed)
        or not np.array_equal(np.isfinite(x["exit"]), closed)
        or not np.all((side * (x["entry"] - x["stop"]))[closed] == a.pts.to_numpy()[closed])
        or not np.all(x["exit_s"][closed] > x["entry_s"][closed])
    ):
        raise ValueError(f"Unexpected {plan} outcomes or geometry")
    x["gross"] = np.where(closed, gross, 0).astype(np.int64)
    x["net"] = x["gross"] - FEE * closed
    x["filled"] = closed
    return x


def _difference(wait, base, months):
    """Signed amounts add exactly to wait minus base for each matched observation."""
    both = wait["filled"] & base["filled"]
    missed = ~wait["filled"] & base["filled"]
    added = wait["filled"] & ~base["filled"]
    delta = wait["net"] - base["net"]
    entry = np.where(both, 500 * base["side"] * (base["entry"] - wait["entry"]), 0).astype(int)
    exit_move = np.where(both, 500 * base["side"] * (wait["exit"] - base["exit"]), 0).astype(int)
    lost = np.where(missed, -np.maximum(base["gross"], 0), 0)
    avoided = np.where(missed, -np.minimum(base["gross"], 0), 0)
    saved = missed * FEE
    extra = np.where(added, wait["net"], 0)
    skipped = lost + avoided + saved
    shared = entry + exit_move
    if not np.array_equal(delta, skipped + shared + extra):
        raise ArithmeticError("Paired decomposition failed to reconcile in cents")

    # The shared deadline makes the exit-price term zero when both plans time out.
    by_exit = {}
    for left in ("time", "stop", "gap"):
        for right in ("time", "stop", "gap"):
            mask = (base["reason"] == left) & (wait["reason"] == right)
            if not mask.any():
                continue
            if left == right == "time" and (
                np.any(exit_move[mask]) or np.any(wait["exit_s"][mask] != base["exit_s"][mask])
            ):
                raise ValueError("Common time exit mismatch")
            by_exit[f"{left}-{right}"] = dict(
                n=int(mask.sum()),
                entry=int(entry[mask].sum()) / 100,
                exit=int(exit_move[mask].sum()) / 100,
                net=int(shared[mask].sum()) / 100,
            )
    if sum(v["n"] for v in by_exit.values()) != int(both.sum()):
        raise ArithmeticError("Incomplete exit partition")
    return dict(
        difference=months.summary(delta),
        gross_difference=months.summary(wait["gross"] - base["gross"]),
        components={
            k: months.summary(v)
            for k, v in dict(
                missed_gross_profits=lost,
                avoided_gross_losses=avoided,
                saved_fees=saved,
                skipped=skipped,
                entry_change=entry,
                exit_change=exit_move,
                shared=shared,
                additional_trades=extra,
            ).items()
        },
        base_only=dict(
            **months.summary(delta, missed),
            skipped=int((missed & (wait["reason"] == "skip")).sum()),
            cancelled=int((missed & (wait["reason"] == "cancel")).sum()),
            cancel_net=int(skipped[wait["reason"] == "cancel"].sum()) / 100,
            gross_wins=int((lost < 0).sum()),
            gross_losses=int((avoided > 0).sum()),
            gross_flat=int((missed & (base["gross"] == 0)).sum()),
            net_wins=int((missed & (base["net"] > 0)).sum()),
            net_losses=int((missed & (base["net"] < 0)).sum()),
        ),
        wait_only=months.summary(delta, added),
        neither=int((~(base["filled"] | wait["filled"])).sum()),
        both=dict(
            **months.summary(delta, both),
            base_net=int(base["net"][both].sum()) / 100,
            wait_net=int(wait["net"][both].sum()) / 100,
            entry_change=months.summary(entry, both),
            exit_change=months.summary(exit_move, both),
            mean_entry_delay_s=float((wait["entry_s"] - base["entry_s"])[both].mean())
            if both.any()
            else None,
            by_exit=by_exit,
        ),
    )


def compare(a):
    if a.empty or a.duplicated(["date", "s"]).any():
        raise ValueError("One row required per contact")
    unknown = {k: a[f"{k}_reason"] == "unresolved" for k in PLANS}
    common = ~np.logical_or.reduce(list(unknown.values()))
    for k, mask in unknown.items():
        if not np.array_equal(mask, a[f"{k}_gross"].isna()):
            raise ValueError(f"Unresolved {k} path mismatch")
    if not common.any():
        raise ValueError("No jointly resolved contacts")
    months = Months(a.date[common])
    paths = {k: _path(a[common], k) for k in PLANS}
    return dict(
        contacts=len(a),
        resolved=int(common.sum()),
        unresolved={k: int(mask.sum()) for k, mask in unknown.items()},
        months=months.n,
        plans={
            k: dict(
                **months.summary(x["net"]),
                filled=int(x["filled"].sum()),
                gross=int(x["gross"].sum()) / 100,
                fees=int(x["filled"].sum()) * FEE / 100,
            )
            for k, x in paths.items()
        },
        pairs={f"{w}-{b}": _difference(paths[w], paths[b], months) for w, b in PAIRS},
    )


def study(folder=Path("artifacts/m6panels"), *, final=False):
    import duckdb

    periods = dict(development=(2021, 2022, 2023), validation=(2024,))
    if final:
        periods["final"] = (2025, 2026)
    results = dict(fee=FEE / 100, draws=DRAWS, seed=SEED)
    with duckdb.connect(config={"threads": 1}) as db:
        for stage, years in periods.items():
            files = [str(folder / f"{y}-events.parquet") for y in years]
            a = db.read_parquet(files).project(", ".join(COLUMNS)).order("date,s").df()
            expected = {f"{year}-{m:02d}" for year in years for m in range(1, 13)}
            if set(a.date.str[:7]) != expected or (a.date > "2026-12-11").any():
                raise ValueError(f"Invalid or incomplete panel for {stage}")
            results[stage] = compare(a)
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--final", action="store_true", help="Include the frozen comparison years")
    cli.add_argument("--folder", type=Path, default=Path("artifacts/m6panels"))
    args = cli.parse_args()
    print(json.dumps(study(args.folder, final=args.final), indent=2, allow_nan=False))
