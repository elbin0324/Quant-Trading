"""Rebuild or verify V17 ETF features and their timing against the ES decision grid."""

import argparse
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from quant import m17_context as ctx
from quant.m2_sim import USD, sessions
from quant.m2_tape import ODD_WEEK, WEEK
from quant.m5_panel import dump
from quant.m17_context import AUDIT, FEATURES, GRID, KEY

ROOT = Path("artifacts/model17")


def _weeks(source):
    names = [n for n in source.namelist() if WEEK.fullmatch(n) or n == ODD_WEEK]
    for name in sorted(names, key=lambda n: n.replace("013csv.csv", "13.csv")):
        with source.open(name) as stream:
            yield ctx.weekly(stream)


def prefix(day, samples, panel):
    """An anchor must give the same result with observations after its embargo removed."""
    for j, s in enumerate(GRID):
        cropped = samples[samples[:, 0] <= s - ctx.EMBARGO]
        observed = ctx.measure(day, cropped)
        pd.testing.assert_frame_equal(observed.iloc[[j]], panel.iloc[[j]], check_exact=True)


def collect(archive, data, calendar):
    panels = {}
    first_last = {}
    counts = Counter()
    with ZipFile(archive) as source:
        for day, rows in ctx.by_day(_weeks(source), counts):
            ref = np.load(data / "m2" / f"{day}.npy", allow_pickle=False)
            samples = ctx.align(day, ref, rows)
            counts["dates"] += 1
            counts["aligned_cash"] += len(rows)
            if day in calendar:
                panel = ctx.measure(day, samples)
                panels[day] = panel
                if panel.c_ok.any():
                    year = day[:4]
                    first_last.setdefault(year + "_first", (day, samples))
                    first_last[year + "_last"] = (day, samples)
    checked = {}
    for day, samples in first_last.values():
        prefix(day, samples, panels[day])
        checked[day] = len(GRID)
    results = [panels[d] if d in panels else ctx.measure(d, None) for d in calendar]
    return pd.concat(results, ignore_index=True), dict(archive=dict(counts), prefix_dates=checked)


def validate(panel, calendar):
    expected = pd.MultiIndex.from_product([calendar, GRID], names=KEY).to_frame(index=False)
    if (
        list(panel) != [*KEY, *FEATURES, *AUDIT]
        or not panel[KEY].equals(expected)
        or not np.isfinite(panel.drop(columns="date").to_numpy()).all()
        or (panel[list(AUDIT)] % 1).any().any()
        or not panel.c_ok.isin([0, 1]).all()
        or not panel.c_sign.between(-1, 1).all()
        or ((panel.c_sign * 4) % 1).any()
        or panel[list(FEATURES)].abs().gt(4).any().any()
        or panel.loc[panel.c_ok.eq(0), list(FEATURES)].ne(0).any().any()
    ):
        raise ValueError("Unexpected V17 breadth grid, bounds or unavailable feature")
    for kind, shift in (("start", ctx.EMBARGO + ctx.WINDOW), ("end", ctx.EMBARGO)):
        t = panel["c_" + kind]
        age = panel["age_" + kind]
        lag = panel.s - shift - t
        if (
            not (t.eq(-1) | lag.between(0, ctx.MAX_LAG)).all()
            or not age.between(-1, ctx.STALE).all()
            or (t.eq(-1) & age.ne(-1)).any()
            or (age.ge(0) & age.lt(lag)).any()
            or (panel.c_ok.eq(1) & ~age.between(0, ctx.AGE_LIMIT - 1)).any()
        ):
            raise ValueError("Invalid ETF endpoint or stale observation")


def matched(panel, root):
    clock = pd.read_csv(root / "clock.csv.gz", usecols=[*KEY, "cash"])
    audit = pd.read_csv(root / "clock-audit.csv.gz", usecols=[*KEY, "s_16", "s_1"])
    cash = clock.loc[clock.cash.eq(1), KEY]
    paired = cash.merge(panel, on=KEY, validate="1:1").merge(audit, on=KEY, validate="1:1")
    if len(paired) != len(cash):
        raise ValueError("Missing breadth data for a cash opportunity")
    if (paired.c_start.ge(0) & paired.c_start.ne(paired.s_16)).any() or (
        paired.c_end.ge(0) & paired.c_end.ne(paired.s_1)
    ).any():
        raise ValueError("ETF and ES comparison clocks differ")
    return paired


def counts(group):
    missing = group.c_start.eq(-1) | group.c_end.eq(-1)
    stale = ~missing & (
        ~group.age_start.between(0, ctx.AGE_LIMIT - 1)
        | ~group.age_end.between(0, ctx.AGE_LIMIT - 1)
    )
    return dict(
        cash=len(group),
        ok=int(group.c_ok.sum()),
        fallback=int(group.c_ok.eq(0).sum()),
        missing_endpoints=int(missing.sum()),
        stale_or_unavailable=int(stale.sum()),
        interrupted=int((~missing & ~stale & group.c_ok.eq(0)).sum()),
    )


def contributions(approved, fits):
    """Trace approved gross forecasts through their saved coefficients, including ES fallbacks."""
    result = []
    keys = [approved.date.str[:4], approved.c_ok]
    for (year, ok), group in approved.groupby(keys):
        record = fits[year]["breadth" if ok else "es"]
        names = record["terms"]
        scale = USD * group.pts.to_numpy()[:, None]
        x = group[names].to_numpy(float)
        folded = np.column_stack((np.ones(len(group)), abs(x) - record["common_center"]))
        common = scale * folded * record["common_coef"]
        direction = scale * x * record["direction_coef"]
        side = group.breadth_side.to_numpy()
        if (
            not np.isin(side, [-1, 1]).all()
            or not np.allclose(common.sum(axis=1), group.breadth_common, rtol=0, atol=1e-10)
            or not np.allclose(direction.sum(axis=1), group.breadth_direction, rtol=0, atol=1e-10)
            or not np.array_equal(np.sign(group.breadth_direction), side)
        ):
            raise ValueError("Contributions do not reconstruct the approved forecast")
        signed = side[:, None] * direction
        keep = [k for k, name in enumerate(names) if name not in FEATURES]
        rows = group[[*KEY, "pts", "c_ok"]].copy()
        rows["es_common"] = common[:, 0] + common[:, 1:][:, keep].sum(axis=1)
        rows["es_signed"] = signed[:, keep].sum(axis=1)
        for name in FEATURES:
            if ok:
                j = names.index(name)
                rows[name + "_common"] = common[:, j + 1]
                rows[name + "_signed"] = signed[:, j]
            else:
                rows[name + "_common"] = rows[name + "_signed"] = 0.0
        result.append(rows)
    return pd.concat(result, ignore_index=True)


def explain(root, panel):
    """Describe pre-routing selection. No outcomes, model changes or hypothetical trades."""
    fits = json.loads((root / "fits.json").read_text())
    learn = pd.read_csv(root / "learn.csv.gz", float_precision="round_trip")
    clock = pd.read_csv(root / "clock.csv.gz", float_precision="round_trip")
    approved = learn[learn.breadth_side.ne(0)]
    scored = approved.merge(clock, on=KEY, validate="1:1").merge(panel, on=KEY, validate="1:1")
    if len(scored) != len(approved):
        raise ValueError("Missing inputs for approved forecast")
    details = contributions(scored, fits)

    def summarize(group):
        parts = {}
        for name in ("es", *FEATURES):
            c = group[name + "_common"].mean()
            d = group[name + "_signed"].mean()
            parts[name] = dict(common=c, signed=d, gross=c + d)
        return dict(
            proposals=len(group),
            fallback=int(group.c_ok.eq(0).sum()),
            dates=group.date.nunique(),
            at_cap=int(group.pts.eq(20).sum()),
            average_points=group.pts.mean(),
            gross=sum(x["gross"] for x in parts.values()),
            terms=parts,
        )

    result = {year: summarize(v) for year, v in details.groupby(details.date.str[:4])}
    result["evaluation"] = summarize(details)
    result["recent"] = summarize(details[details.date.ge("2025")])
    return result


def write(root=ROOT, *, archive=None, data=Path("data"), explain_scores=False):
    panel_path, summary_path = root / "breadth.csv.gz", root / "breadth.json"
    calendar = sessions()
    if archive:
        panel, source = collect(archive, data, calendar)
    else:
        panel = pd.read_csv(panel_path, float_precision="round_trip")
        saved = json.loads(summary_path.read_text())
        source = saved["source"]
    validate(panel, calendar)
    for day, n in source["prefix_dates"].items():
        if n != len(GRID) or not panel.loc[panel.date.eq(day), "c_ok"].any():
            raise ValueError("Invalid prefix audit date")
    cash = matched(panel, root)
    samples = {year: counts(group) for year, group in cash.groupby(cash.date.str[:4])}
    samples["evaluation"] = counts(cash[cash.date.ge("2021")])
    samples["recent"] = counts(cash[cash.date.ge("2025")])
    result = dict(source=source, grid=counts(panel), samples=samples)
    if archive:
        panel.to_csv(panel_path, index=False, compression={"method": "gzip", "mtime": 0})
        dump(summary_path, result)
    elif result != saved:
        raise ValueError("Inconsistent breadth summary")
    if explain_scores:
        dump(root / "breadth-explain.json", explain(root, panel))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--archive", type=Path, help="Rebuild using the original M2 weekly ZIP")
    parser.add_argument(
        "--explain",
        dest="explain_scores",
        action="store_true",
        help="Trace existing approvals using learn.csv.gz and fits.json",
    )
    print(write(**vars(parser.parse_args()))["samples"]["evaluation"])
