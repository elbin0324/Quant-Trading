"""Build and audit lagged peer and volume context for V16, without fitting models."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m16_context as ctx
from quant.m2_sim import MAX_GAP
from quant.m5_panel import dump
from quant.m15_learn import initial_visits
from quant.m16_context import AUDIT, EMBARGO, FEATURES, INPUT, KEY

ROOT = Path("artifacts/model16")
SOURCE = Path("artifacts/model15")
FIRST_VIX = "2023-07-24"
END_VOLUME = "2026-07-31"


def check_days(visits):
    """Predefined boundaries, regardless of later payoffs."""
    days = set()
    for _, group in visits.groupby(visits.date.str[:4]):
        days.update((group.date.min(), group.date.max()))
    for mask in (visits.date.ge(FIRST_VIX), visits.date.gt(END_VOLUME)):
        if mask.any() and (~mask).any():
            days.update((visits.date[~mask].max(), visits.date[mask].min()))
    return days


def _prefix(day, raw, bars, group, features, clocks):
    """Truncate ES at arrival, peers six seconds earlier, and minute bars two seconds late."""
    for index, s in group.s.items():
        cropped = raw[raw[:, 0] <= s].copy()
        cropped[cropped[:, 0] > s - EMBARGO, 2:] = np.nan
        completed = bars[bars[:, 0] * 60 + 62 <= s] if bars is not None else None
        measured, evidence = ctx.measure(day, cropped, group.loc[[index], INPUT], completed)
        pd.testing.assert_frame_equal(measured, features.loc[[index]], check_exact=True)
        pd.testing.assert_frame_equal(evidence, clocks.loc[[index]], check_exact=True)


def collect(visits, data):
    dates = check_days(visits)
    values, flags = [], []
    checks = {}
    for day, group in visits.groupby("date"):
        file = day + ".npy"
        raw = np.load(data / "m2" / file, allow_pickle=False)
        path = data / "m3bars" / file
        bars = np.load(path, allow_pickle=False) if path.exists() else None
        measured, evidence = ctx.measure(day, raw, group[INPUT], bars)
        if day in dates:
            _prefix(day, raw, bars, group, measured, evidence)
            checks[day] = len(group)
        values.append(measured)
        flags.append(evidence)
    return visits[KEY].join(pd.concat(values)), visits[KEY].join(pd.concat(flags)), checks


def validate(visits, values, audit):
    if (
        list(values) != [*KEY, *FEATURES]
        or list(audit) != [*KEY, *AUDIT]
        or not values[KEY].equals(visits[KEY])
        or not audit[KEY].equals(visits[KEY])
        or visits.duplicated(KEY).any()
        or not visits.pivot_s.eq(audit.pivot_s).all()
        or not np.isfinite(values[list(FEATURES)]).all().all()
        or values[list(FEATURES)].abs().gt(4).any().any()
        or values.c_volume_pressure.abs().gt(1).any()
        or not np.isfinite(audit[list(AUDIT)]).all().all()
        or (audit[list(AUDIT)] % 1).any().any()
    ):
        raise ValueError("Invalid context schema, order or bounds")
    end = visits.s - EMBARGO
    if (
        not audit.peer_s.between(end - MAX_GAP, end).all()
        or not audit.start_1m.between(end - 60 - MAX_GAP, end - 60).all()
        or not audit.start_5m.between(end - 300 - MAX_GAP, end - 300).all()
        or not audit.volume_m.eq((visits.s - 2) // 60 - 1).all()
        or not audit.pivot_m.eq((visits.pivot_s - 2) // 60 - 1).all()
    ):
        raise ValueError("Invalid as-of clocks")
    for key in FEATURES:
        present = audit[key + "_ok"]
        if not present.isin([0, 1]).all() or values.loc[present.eq(0), key].ne(0).any():
            raise ValueError("Unavailable predictor must be zero")
        if key.startswith("c_volume"):
            if present[visits.date.gt(END_VOLUME)].any():
                raise ValueError("Volume beyond archive")
            continue
        name = key.split("_")[1]
        age = audit[name + "_age"]
        vix = name == "vix"
        if not age.between(-1, 180).all():
            raise ValueError("Invalid age")
        ok = age.ge(0) & (age + end - audit.peer_s).lt(90 if vix else 30)
        if vix:
            ok &= visits.date.ge(FIRST_VIX) & audit.start_5m.ge(55800) & visits.s.lt(79200)
        if key.endswith("_pivot"):
            ok &= audit.pivot_s.lt(audit.peer_s)
        if (present.eq(1) & ~ok).any():
            raise ValueError("Stale or unavailable peer mark")
    if (
        not audit.c_volume_pressure_ok.eq(audit.c_volume_surge_ok).all()
        or audit.c_volume_change_ok.gt(audit.c_volume_surge_ok).any()
    ):
        raise ValueError("Inconsistent volume flags")


def counts(a):
    cash = a.s.between(55800, 79200, inclusive="left")
    return dict(
        visits=len(a),
        dates=a.date.nunique(),
        cash=int(cash.sum()),
        peers_5m=int((a.c_nq_5m_ok & a.c_rty_5m_ok).sum()),
        available={key: int(a[key + "_ok"].sum()) for key in FEATURES},
    )


def coverage(audit, prior, checks):
    approved = prior.loc[prior.hit_side.ne(0), KEY]
    samples = {year: group for year, group in audit.groupby(audit.date.str[:4])}
    mask = audit.date.ge("2021")
    evaluation = audit.loc[mask]
    if not evaluation[KEY].equals(prior[KEY].reset_index(drop=True).set_axis(evaluation.index)):
        raise ValueError("V15 evaluation visits differ")
    selected = evaluation.merge(approved, on=KEY, validate="1:1")
    samples.update(
        all=evaluation,
        recent=evaluation[evaluation.date.ge("2025")],
        late_2026=evaluation[evaluation.date.gt(END_VOLUME)],
        v15_hit=selected,
    )
    if checks != audit[audit.date.isin(check_days(audit))].groupby("date").size().to_dict():
        raise ValueError("Incomplete prefix replay")
    return dict(
        features=FEATURES,
        checked=sum(checks.values()),
        prefix_dates=checks,
        samples={key: counts(value) for key, value in samples.items()},
    )


def write(root=ROOT, *, source=SOURCE, data=Path("data"), rebuild=False):
    timing = pd.read_csv(
        source / "timing.csv.gz", usecols=[*INPUT, "excursion"], float_precision="round_trip"
    )
    visits = initial_visits(timing)
    prior = pd.read_csv(source / "learn.csv.gz", usecols=[*KEY, "hit_side"])
    panel = root / "context.csv.gz"
    flags = root / "context-audit.csv.gz"
    summary = root / "context.json"
    if rebuild:
        values, audit, checks = collect(visits, data)
    else:
        values = pd.read_csv(panel, float_precision="round_trip")
        audit = pd.read_csv(flags)
        checks = json.loads(summary.read_text())["prefix_dates"]
    validate(visits, values, audit)
    result = coverage(audit, prior, checks)
    if rebuild:
        root.mkdir(parents=True, exist_ok=True)
        for path, frame in ((panel, values), (flags, audit)):
            frame.to_csv(path, index=False, compression={"method": "gzip", "mtime": 0})
    dump(summary, result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--source", type=Path, default=SOURCE)
    cli.add_argument("--data", type=Path, default=Path("data"))
    cli.add_argument("--rebuild", action="store_true")
    print(write(**vars(cli.parse_args()))["samples"]["all"])
