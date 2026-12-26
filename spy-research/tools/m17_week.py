"""Apply saved 2026 forecasts to a separately pinned additional week, without refitting."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from quant import (
    m2_tape,
    m5_quality,
    m15_learn,
    m15_timing,
    m16_account,
    m16_context,
    m16_learn,
    m16_paths,
    m16_structure,
    m17_account,
    m17_clock,
    m17_context,
    m17_learn,
    m17_paths,
)
from quant.m2_sim import sessions

SHA = "b540808d83af04b82e6aa586fe0b80b344242ecba04b27c09da4f8aebb3e7d0e"
DAYS = ("2026-12-17", "2026-12-18")


def parse_week(file):
    class Source:
        def read(self, name):
            return blob

    blob = file.read_bytes()
    if hashlib.sha256(blob).hexdigest() != SHA:
        raise ValueError("Expected Kaggle version 373 week ending Dec 18")
    counts = Counter()
    dates, raw = m2_tape._read(Source(), file.name, counts)
    eligible = [d for d in sessions("2026-12-14", "2026-12-18") if not m5_quality.roll_window(d)]
    if tuple(eligible) != DAYS:
        raise ValueError("Unexpected weekly calendar")
    out = {}
    for day in DAYS:
        part = raw[dates == (date.fromisoformat(day) - m2_tape.EPOCH).days]
        if not len(part):
            out[day] = part
            continue
        out[day] = m2_tape._clean(part, counts)
    return out


def visit_estimates(frame, prior, fits):
    """Use published tree thresholds and prior V15 distance-offset coefficients."""
    left, right = np.datetime64("2026-01-01"), np.datetime64("2027-01-01")
    _, core, b, ref = m15_learn._design(frame, left, right)
    _, x, scale = m16_learn._design(frame, left, right)
    if prior["latest"] >= "2026" or prior["terms"] != m15_learn.TERMS:
        raise ValueError("Invalid V15 fit")
    probability = m15_learn._fraction(ref, core @ prior["coef"]["hit"])
    hit = 10 * b * (probability - ref)
    out = frame[m16_learn.ID].assign(b=b, hit_gross=hit, hit_side=m15_learn.decision(frame.d, hit))
    for model, terms in m16_learn.DESIGNS.items():
        fit = fits[model]
        if list(terms) != fit["features"] or any(
            fit[k]["latest"] >= "2026" for k in m16_learn.TARGETS
        ):
            raise ValueError("Unexpected V16 training cutoff")
        scores = {
            k: m16_learn.predict(fit[k], x[:, : len(terms)], classifier=k == "reject")
            for k in m16_learn.TARGETS
        }
        out[model + "_reject"] = scores["reject"]
        for path in ("early", "wide"):
            prefix = path + "_" + model + "_"
            c = scale * scores.get(path + "_common", np.zeros(len(frame)))
            v = scale * scores[path + "_direction"]
            out[prefix + "common"] = c
            out[prefix + "direction"] = v
            out[prefix + "side"] = m16_learn.decision(frame.d, c, v)
    return out


def week(file, home):
    raw = parse_week(file)
    inputs, anchors = [], []
    for day, a in raw.items():
        if not len(a):
            continue
        # There is no auxiliary minute series for this week.
        if (home / "m3bars" / (day + ".npy")).exists():
            raise ValueError("Unexpected supplemental bars")
        v = m15_learn.initial_visits(m15_timing.visits(day, a, data=home))
        new = m16_paths.paths(day, a, v)
        inputs.append(
            pd.concat(
                [
                    v,
                    m16_structure.features(day, a, v),
                    m16_context.features(day, a, v),
                    new[m16_paths.COLUMNS[3:]],
                ],
                axis=1,
                verify_integrity=True,
            )
        )
        c = m17_clock.build_day(day, a, data=home)
        anchors.append((c, m17_context.fresh_day(day, a, file), m17_paths.paths(day, a, c)))
    events = pd.concat(inputs, ignore_index=True)

    def load(folder, name="fits"):
        return json.loads((home / folder / (name + ".json")).read_text())

    predictions = visit_estimates(
        events, load("model15", "learn")["fits"]["2026"], load("model16")["2026"]
    )
    visits = m16_account.join(events, predictions)
    clock, breadth, paths = (
        pd.concat(frames, ignore_index=True) for frames in zip(*anchors, strict=True)
    )
    scores = m17_learn.predict(clock, breadth, load("model17")["2026"])
    clocks = m17_account.join(clock, paths, scores)
    clocks = clocks.merge(breadth, on=["date", "s"], how="left", validate="one_to_one")
    counts = {
        day: {
            "n": len(rows),
            "first": int(rows[0, 0]) if len(rows) else None,
            "last": int(rows[-1, 0]) if len(rows) else None,
        }
        for day, rows in raw.items()
    }
    return visits, clocks, counts


def validate_coverage(source, v, c):
    """Keep missing Dec 17 separate from Dec 18's partial observations."""
    bounds = source.get("rows", {})
    if source.get("sha256") != SHA or set(bounds) != set(DAYS):
        raise ValueError("Incorrect week source or date inventory")
    for day, info in bounds.items():
        if info["n"] == 0:
            if info["first"] is not None or info["last"] is not None:
                raise ValueError("Missing session has times")
        elif (
            not 0 <= info["first"] <= info["last"] < 82800
            or not 0 < info["n"] <= info["last"] - info["first"] + 1
        ):
            raise ValueError("Bad tape span")
    for frame, keys in ((v, ["date", "s", "d"]), (c, ["date", "s"])):
        if frame.duplicated(keys).any() or not set(frame.date).issubset(DAYS):
            raise ValueError("Extra or duplicate later-week event")
        for day, rows in frame.groupby("date"):
            info = bounds[day]
            if not info["n"] or not rows.s.between(info["first"], info["last"]).all():
                raise ValueError("A decision falls outside available observations")


def run(root, file=None):
    if file is not None:
        v, c, counts = week(file, root.parent)
        for name, frame in (("visits", v), ("clocks", c)):
            frame.to_csv(
                root / ("week-" + name + ".csv.gz"),
                index=False,
                compression={"method": "gzip", "mtime": 0},
            )
        (root / "week-source.json").write_text(
            json.dumps(dict(sha256=SHA, rows=counts), indent=2) + "\n"
        )
    v, c = (
        pd.read_csv(root / ("week-" + name + ".csv.gz"), float_precision="round_trip")
        for name in ("visits", "clocks")
    )
    source = json.loads((root / "week-source.json").read_text())
    validate_coverage(source, v, c)
    prior = json.loads((root.parent / "model15/learn.json").read_text())["fits"]["2026"]
    vp = visit_estimates(
        v, prior, json.loads((root.parent / "model16/fits.json").read_text())["2026"]
    )
    cp = m17_learn.predict(c, c, json.loads((root / "fits.json").read_text())["2026"])
    for frame, estimates in [(v, vp), (c, cp)]:
        pd.testing.assert_frame_equal(
            frame[list(estimates)], estimates, check_dtype=False, rtol=0, atol=1e-10
        )
    info = dict(
        days=DAYS,
        missing=[d for d in DAYS if source["rows"][d]["n"] == 0],
        visits=len(v),
        clocks=len(c),
        cash=int(c.cash.sum()),
        etf=int(c.c_ok.sum()),
        models={},
    )
    for name, frame, lib in (("v16", v, m16_account), ("v17", c, m17_account)):
        books = {}
        for policy in lib.POLICIES:
            books[policy] = {}
            for mode in ("normal", "stress"):
                log = lib.route(frame, policy, mode)
                books[policy][mode] = dict(
                    trades=int(log.net.count()),
                    unresolved=int(log.reason.eq("unresolved").sum()),
                    approved=len(log),
                    net=round(float(log.net.sum()), 2),
                )
        info["models"][name] = books
    (root / "week.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n")
    print({k: v for k, v in info.items() if k != "models"})
    for books in info["models"].values():
        for k, scenarios in books.items():
            print(k, [(r["trades"], r["net"]) for r in scenarios.values()])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("artifacts/model17"))
    cli.add_argument("--file", type=Path, help="Pinned weekly CSV for rebuilding the two panels")
    args = cli.parse_args()
    run(args.root, args.file)
