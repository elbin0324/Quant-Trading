"""Matched watches around genuine swing pivots. See docs/m15-levels.md."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

from quant import m5_quality
from quant.m2_sim import USD, read
from quant.m5_exits import TICK
from quant.m5_panel import dump
from quant.m6c_verify import CALENDAR
from quant.m12_execution import DELAYS
from quant.m15_levels import ARMS, EVENT, KEY, PATH, PIVOT, evaluate
from tools.m13_challenge import DRAWS, SCENARIOS, SEED, Months

OUT = Path("artifacts/model15")
OLD = Path("artifacts/model14")
FILES = ("levels-pivots.csv.gz", "levels.csv.gz", "levels-audit.csv.gz")
REFERENCE = [
    k for k in EVENT if k not in ("arm", "pivot", "confirmed_s", "visit_mark", "null_prob")
]
REFERENCE += ["quality", *PATH]
KINDS = ("break", "reject", "sweep", "hold", "fail")


def source():
    manifest = json.loads((OLD / "sha256.json").read_text())
    inputs = {name: manifest[name] for name in ("summary.json", "offers.csv.gz")}
    for name, digest in inputs.items():
        if sha256((OLD / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"V14 checksum mismatch for {name}")
    if json.loads((OLD / "summary.json").read_text())["days"] != CALENDAR:
        raise ValueError("Unexpected V14 calendar")
    return inputs


def compare(rows, reference):
    """Real decisions must reproduce every shared clock, quality and path field."""

    def aligned(frame):
        return (
            frame[REFERENCE]
            .set_index(["date", "s", "d", "stage"], verify_integrity=True)
            .sort_index()
        )

    real = aligned(rows.loc[rows.arm.eq("real")])
    pd.testing.assert_frame_equal(real, aligned(reference), check_dtype=False, check_exact=True)
    return len(real)


def build():
    """Read private V14 tapes and write pivots, screened reactions and daily counts."""
    source()
    parents, rows, audits = [], [], []
    for i, day in enumerate(CALENDAR):
        path = Path("data/m2") / f"{day}.npy"
        status = "roll" if m5_quality.roll_window(day) else "tape" if path.exists() else "missing"
        counts = {arm: {} for arm in ARMS}
        if status == "tape":
            pivots, frame, counts = evaluate(day, read(path))
            if len(pivots):
                parents.append(pivots)
            if len(frame):
                rows.append(frame)
        for arm in ARMS:
            audits.append(dict(date=day, arm=arm, status=status, **counts[arm]))
        if (i + 1) % 250 == 0:
            print(i + 1, "dates processed", flush=True)
    pivots = pd.concat(parents, ignore_index=True)
    events = pd.concat(rows, ignore_index=True)
    audit = pd.DataFrame(audits).fillna(0)
    nums = audit.columns[3:]
    audit[nums] = audit[nums].astype(int)
    reference = pd.read_csv(OLD / "offers.csv.gz", usecols=REFERENCE, float_precision="round_trip")
    validate(pivots, events, audit, CALENDAR)
    compare(events, reference)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, panel in zip(FILES, (pivots, events, audit), strict=True):
        panel.to_csv(
            OUT / name,
            index=False,
            compression={"method": "gzip", "compresslevel": 4, "mtime": 0},
        )


def validate(pivots, events, audit, days):
    """Check the watch population before any grouping or payoff exclusion."""
    expected = pd.MultiIndex.from_product([days, ARMS])
    got = pd.MultiIndex.from_frame(audit[["date", "arm"]])
    if not got.equals(expected) or not audit.status.isin(["roll", "missing", "tape"]).all():
        raise ValueError("Incomplete watch calendar")
    tape_days = audit.loc[audit.status.eq("tape"), "date"]
    if (
        audit.groupby("date").status.nunique().ne(1).any()
        or not pivots.date.isin(tape_days).all()
        or pivots.duplicated(KEY).any()
        or not ((pivots.origin_s < pivots.pivot_s) & (pivots.pivot_s < pivots.confirmed_s)).all()
        or not pivots.d.isin([-1, 1]).all()
        or not events.arm.isin(ARMS).all()
        or events.duplicated([*KEY, "arm", "stage"]).any()
        or not events.kind.isin(KINDS).all()
    ):
        raise ValueError("Invalid pivots or reaction identities")
    idx = indices(pivots, events)
    pd.testing.assert_frame_equal(
        pivots.iloc[idx][PIVOT].reset_index(drop=True),
        events[PIVOT].reset_index(drop=True),
        check_dtype=False,
        check_exact=True,
    )
    retest = events.kind.isin(["hold", "fail"])
    offset = TICK * np.floor(3 * events.excursion / (4 * TICK))
    shift = events.arm.map(dict(near=-1, real=0, far=1)) * events.d * offset
    width = 2 * TICK * np.ceil(events.excursion / (2 * TICK))
    null = (0.5 + events.d * (events.visit_mark - events.level) / width).clip(0, 1)
    if (
        not events.level.eq(events["pivot"] + shift).all()
        or not events.stage.eq(1 + retest.astype(int)).all()
        or not events.rule.eq(
            np.where(events.kind.isin(["break", "hold"]), events.d, -events.d)
        ).all()
        or not null.eq(events.null_prob).all()
        or not (events.s > events.confirmed_s).all()
        or not (events.base_trigger >= events.s).all()
        or not np.where(
            retest, events.visit_s > events.base_trigger, events.visit_s == events.s
        ).all()
        or not (retest | events.base_trigger.eq(events.trigger)).all()
        or not (events.visit_s <= events.trigger).all()
        or not events.quality.isin(["aligned", "unverified"]).all()
    ):
        raise ValueError("Inconsistent geometry or chronology")
    for stage, field, excluded in (
        (1, "primary", "primary_excluded"),
        (2, "retests", "retest_excluded"),
    ):
        n = events.loc[events.stage.eq(stage)].groupby(["date", "arm"]).size()
        if not np.array_equal(n.reindex(expected, fill_value=0), audit[field] - audit[excluded]):
            raise ValueError("Screened reaction counts disagree with the audit")
    if (
        not audit.contacts.eq(audit.primary + audit.primary_pending + audit.primary_late).all()
        or not audit.retest_contacts.eq(
            audit.retests + audit.retest_pending + audit.retest_late
        ).all()
    ):
        raise ValueError("Visit counts do not reconcile")
    for prefix, fee in SCENARIOS.values():
        entry = events[prefix + "entry"]
        when = events[prefix + "entry_s"]
        if (when < events.trigger + DELAYS[prefix[0]]).any() or not entry.isna().equals(
            when.isna()
        ):
            raise ValueError("Inconsistent delayed entry")
        for side, sign in (("long", 1), ("short", -1)):
            leg = prefix + side + "_"
            reason = events[leg + "reason"]
            cancel, unknown = reason.eq("cancel"), reason.eq("unresolved")
            exit_price = events[leg + "exit"]
            gross = ((exit_price - entry) * sign * USD).mask(cancel, 0)
            net = (gross - fee).round(2).mask(cancel, 0)
            if (
                not reason.isin(["time", "stop", "gap", "cancel", "unresolved"]).all()
                or not entry.isna().equals(cancel)
                or not exit_price.isna().equals(cancel | unknown)
                or not gross.equals(events[leg + "gross"])
                or not net.equals(events[leg + "net"])
            ):
                raise ValueError("Inconsistent protected payoffs")


def indices(pivots, events):
    pos = pd.MultiIndex.from_frame(pivots[KEY]).get_indexer(pd.MultiIndex.from_frame(events[KEY]))
    if (pos < 0).any():
        raise ValueError("Reaction without a matching pivot")
    return pos


def _estimates(m, names, panels):
    """Compare real to equal-weight flanks, recomputing denominators per month draw.

    Each arm supplies its own mask and row-by-metric array. For the pivot
    analysis all masks are identical, including every known zero.
    """
    result, samples, points = {}, {}, {}
    k = m.counts.shape[1]
    for arm, (mask, values) in panels.items():
        ids, x = m.index[mask], values[mask]
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite observations in an active comparison")
        denom = np.bincount(ids, minlength=k)
        support = int(np.count_nonzero(denom))
        result[arm] = dict(n=len(ids), months=support)
        points[arm] = x.mean(axis=0) if len(x) else np.full(len(names), np.nan)
        sums = np.zeros((k, len(names)))
        np.add.at(sums, ids, x)
        size = m.counts @ denom
        draws = m.counts @ sums
        if support < 2:
            draws[:] = np.nan
        else:
            draws /= np.where(size > 0, size, np.nan)[:, None]
        samples[arm] = draws
    for v in (points, samples):
        v["contrast"] = v["real"] - (v["near"] + v["far"]) / 2
    result["contrast"] = {}
    for arm, draws in samples.items():
        valid = draws[np.isfinite(draws).all(axis=1)]
        limits = np.quantile(valid, [0.025, 0.975], axis=0) if len(valid) else None
        for i, name in enumerate(names):
            value = points[arm][i]
            result[arm][name] = float(value) if np.isfinite(value) else None
            result[arm][name + "_ci"] = limits[:, i].tolist() if limits is not None else None
    return result


def _coverage(days, pivots, events, audit):
    status = audit.drop_duplicates("date").status.value_counts()
    out = dict(scheduled=len(days), pivots=len(pivots), **status.to_dict())
    for arm in ARMS:
        rows = events.loc[events.arm.eq(arm)]
        counts = audit.loc[audit.arm.eq(arm)].sum(numeric_only=True).to_dict()
        out[arm] = dict(
            **counts,
            unvisited=len(pivots) - counts["contacts"],
            eligible=len(rows),
            active=rows.date.nunique(),
            aligned=rows.quality.eq("aligned").sum(),
            unverified=rows.quality.eq("unverified").sum(),
            cash=rows.trigger.between(55800, 79200, inclusive="left").sum(),
            instant=rows.visit_s.eq(rows.trigger).sum(),
            median_seconds_to_first_visit=(rows.s - rows.confirmed_s)[rows.stage.eq(1)].median(),
            median_seconds_to_decide=(rows.trigger - rows.visit_s).median(),
            by_kind=rows.kind.value_counts().to_dict(),
        )
    m = Months(days, events.date)
    positive = events.rule.eq(events.d).to_numpy(float)
    null = events.null_prob.to_numpy()
    x = np.column_stack((positive, null, positive - null))
    for stage in (1, 2):
        panels = {
            arm: ((events.stage.eq(stage) & events.arm.eq(arm)).to_numpy(), x) for arm in ARMS
        }
        out[f"stage{stage}"] = _estimates(m, ("positive", "null", "excess"), panels)
    return out


def payoffs(days, pivots, events, prefix):
    """Use protected L/S on the same entry. Both outcomes must be known."""
    long = events[prefix + "long_net"].to_numpy(float)
    short = events[prefix + "short_net"].to_numpy(float)
    coin = (long + short) / 2
    known = np.isfinite(coin)
    advantage = events.rule.to_numpy() * (long - short) / 2
    values = np.column_stack((long, short, coin, coin + advantage, coin - advantage, advantage))
    names = ("long", "short", "coin", "follow", "fade", "advantage")

    # Index costs to the original watch, retaining untouched pivots as zeros.
    idx = indices(pivots, events)
    include = np.ones(len(pivots), dtype=bool)
    include[idx[~known]] = False
    arms = {arm: events.arm.eq(arm).to_numpy() for arm in ARMS}
    panels, execution = {}, {}
    for arm, mask in arms.items():
        sums = np.zeros((len(pivots), len(names)))
        np.add.at(sums, idx[mask], values[mask])
        panels[arm] = include, sums
        reasons = events.loc[mask, [prefix + k + "_reason" for k in ("long", "short")]]
        execution[arm] = dict(
            unresolved=int((mask & ~known).sum()),
            canceled=int(reasons.eq("cancel").any(axis=1).sum()),
            gap_either=int(reasons.eq("gap").any(axis=1).sum()),
        )
    primary = _estimates(Months(days, pivots.date), names, panels)
    primary.update(n=int(include.sum()), omitted=int((~include).sum()), total=len(pivots))

    # Secondary quality comparison. Reaching either offset can change the
    # population. Never restrict to watches touched in the other arms.
    m = Months(days, events.date)
    groups = dict(
        all=known, stage1=events.stage.eq(1).to_numpy(), stage2=events.stage.eq(2).to_numpy()
    )
    groups.update({kind: events.kind.eq(kind).to_numpy() for kind in KINDS})
    conditional = {}
    for label, group in groups.items():
        panels = {arm: (mask & known & group, values) for arm, mask in arms.items()}
        conditional[label] = _estimates(m, names, panels)
    return dict(execution=execution, pivots=primary, conditional=conditional)


def summary():
    """Recalculate all estimates from the released tables and V14 reference."""
    info = source()
    pivots, events, audit = [
        pd.read_csv(OUT / name, float_precision="round_trip") for name in FILES
    ]
    validate(pivots, events, audit, CALENDAR)
    ref = pd.read_csv(OLD / "offers.csv.gz", usecols=REFERENCE, float_precision="round_trip")
    result = dict(
        draws=DRAWS,
        seed=SEED,
        source=info,
        matched_real=compare(events, ref),
        matched_fields=REFERENCE,
        coverage={},
        normal={},
        both={},
    )
    for period, days in (("all", CALENDAR), ("recent", [d for d in CALENDAR if d >= "2025"])):
        p, e, a = (x.loc[x.date.isin(days)] for x in (pivots, events, audit))
        result["coverage"][period] = _coverage(days, p, e, a)
        for scenario, (prefix, _) in SCENARIOS.items():
            result[scenario][period] = payoffs(days, p, e, prefix)
    dump(OUT / "levels.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rebuild", action="store_true", help="Regenerate panels from private tapes"
    )
    if parser.parse_args().rebuild:
        build()
    result = summary()
    for name in SCENARIOS:
        for period in ("all", "recent"):
            diff = result[name][period]["pivots"]["contrast"]
            print(name, period, diff["advantage"], diff["advantage_ci"])
