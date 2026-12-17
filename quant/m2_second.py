"""Re-score new intraday ES observations. Save summary statistics only."""

import argparse
import json
from pathlib import Path

from . import m2_fit, m2_quotes, m2_twoside
from .m2_eval import summarize
from .m2_sim import read
from .m2_watch import Monitor, replay


def study(folder, tape, out):
    spec = json.loads((out / "selection.json").read_text())
    if spec["winner"] != "linear" or spec["study"] != "activity":
        raise ValueError("Use the recorded selections from the Model 2 study")
    models = {
        "selected": m2_fit.load(out / "models/linear-2026.json"),
        "ranked": m2_twoside.load(out / "models/two-2026.json"),
    }
    results = {}
    for source in ("archive", "seconds"):
        days = {}
        ledgers = {k: [] for k in models}
        for day in m2_quotes.DAYS:
            a = read(tape / (day + ".npy"))
            if source == "seconds":
                a = m2_quotes.one_second(folder, day, a)
            else:
                a = a[a[:, 0] >= 46800]  # 07:00 ET. Reset context on both feeds.
            for k, model in models.items():
                monitor = Monitor(day, model, activity=k == "ranked")
                replay(monitor, ((int(s), p) for s, *p in a.tolist()))
                ledgers[k].extend(dict(t, date=day) for t in monitor.ledger)
                days[day] = dict(
                    observed=bool(len(a)),
                    candidates=monitor.candidates,
                    samples=monitor.clock.samples,
                )
        results[source] = dict(
            observations=sum(d["samples"] for d in days.values()),
            dates=days,
            portfolios={
                k: summarize(days, items, "Feed", "May 1–15, 2026", k)[0]
                for k, items in ledgers.items()
            },
        )
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--tape", type=Path, default=Path("data/m2"))
    p.add_argument("--out", type=Path, default=Path("artifacts/model2"))
    args = p.parse_args()
    results = study(args.folder, args.tape, args.out)
    with (args.out / "seconds.json").open("x") as f:
        json.dump(results, f, indent=2, allow_nan=False)
    for k, row in results.items():
        print(
            k,
            row["observations"],
            [(p["name"], p["trades"], p["net"]) for p in row["portfolios"].values()],
        )
