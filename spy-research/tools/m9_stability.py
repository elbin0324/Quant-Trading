"""Read-only analysis of the published two-MES forecasts and independently checked routing."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m6c_verify import CALENDAR

OUT = Path("artifacts/model9")
FEES = {"normal": 7.44, "both": 12.44}
GATE = FEES["normal"]
DRAWS, SEED = 5000, 9091
KEYS = "stage date idx s trigger plan side entry_s entry pts score est_gross train_n".split()
PERIODS = {
    "development": (2022, 2023),
    "validation": (2024,),
    "recent": (2025, 2026),
    "all_scored": (2022, 2023, 2024, 2025, 2026),
}


def money(x):
    return round(float(x), 2)


def checked_orders(frame):
    """Reconstruct unrestricted selection, resetting each account at each period."""
    chosen = []
    cash = 3_000_000
    day = None
    for r in frame.itertuples(index=False):
        if day != r.date:
            day, ready, daily = r.date, 0, 0
        if (
            r.trigger < ready
            or cash < 2_000_000
            or round(100 * r.risk) > min(24_000, 30_000 + daily)
        ):
            continue
        chosen.append(r.idx)
        if r.reason == "unresolved":
            raise ValueError("Unresolved order")
        cash += round(100 * r.net)
        daily += round(100 * r.net)
        ready = 82800 if r.reason in ("gap", "cancel") else r.exit_s
    if chosen != frame.loc[frame.selected == 1, "idx"].tolist():
        raise ValueError("Account order mismatch")
    return money((cash - 3_000_000) / 100)


def validate(a, report):
    """Audit the prior training count and compare the two frozen entry sets."""
    if (
        a.duplicated(["scenario", "policy", "idx"]).any()
        or not a.date.isin(CALENDAR).all()
        or not a.selected.isin([0, 1]).all()
        or not a.gross.isna().equals(a.reason.eq("unresolved"))
        or not np.isfinite(a.est_gross).all()
    ):
        raise ValueError("Invalid opportunity panel")
    normal = a[(a.policy == "integrated") & (a.scenario == "normal")]
    ordered = normal.sort_values(
        ["date", "trigger", "score", "s", "plan"], ascending=[True, True, False, True, True]
    )
    if not ordered.index.equals(normal.index) or not np.array_equal(
        normal.idx, np.arange(len(normal))
    ):
        raise ValueError("Signal priority")
    if not normal.loc[normal.date < "2022", "est_gross"].eq(0).all():
        raise ValueError("Cold start")
    for year, rows in normal.groupby(normal.date.str[:4]):
        prior = normal.loc[normal.date < year, "gross"].count()
        if not rows.train_n.eq(prior).all():
            raise ValueError("Incorrect earlier training count")
    for scenario, fee in FEES.items():
        source = a[a.scenario == scenario]
        base = source[source.policy == "integrated"]
        mask = base.est_gross > GATE
        common = [k for k in KEYS if k not in ("entry_s", "entry")]
        if not normal[common].reset_index(drop=True).equals(base[common].reset_index(drop=True)):
            raise ValueError("Different stressed signals")
        for policy in ("refit", "control"):
            cols = KEYS + (["gross", "net", "exit_s", "reason"] if policy == "refit" else [])
            gated = source.loc[source.policy == policy, cols].reset_index(drop=True)
            if not gated.equals(base.loc[mask, cols].reset_index(drop=True)):
                raise ValueError("Different screened entries or outcomes")
        filled = source[~source.reason.isin(["cancel", "unresolved"])]
        np.testing.assert_allclose(filled.cost, fee, rtol=0, atol=1e-9)
        np.testing.assert_allclose(filled.gross - fee, filled.net, rtol=0, atol=1e-9)
        np.testing.assert_allclose(source.risk, 10 * source.pts + fee, rtol=0, atol=1e-9)
        for (stage, policy), rows in source.groupby(["stage", "policy"]):
            if not rows.idx.is_monotonic_increasing or not rows.date.is_monotonic_increasing:
                raise ValueError("Account order")
            if checked_orders(rows) != report["periods"][stage][scenario][policy]["net"]:
                raise ValueError("Account total")


def clusters(dates, unit):
    d = pd.DatetimeIndex(dates)
    if unit == "day":
        return d
    return d.to_period(unit)


def sample_totals(frame, unit="M"):
    """Draw entire blocks together, preserving all columns and their denominators."""
    totals = frame.groupby(clusters(frame.index, unit)).sum().to_numpy(float)
    rng = np.random.default_rng(SEED)
    ids = rng.integers(len(totals), size=(DRAWS, len(totals)))
    return {k: totals[ids, j].sum(axis=1) for j, k in enumerate(frame)}


def interval(values):
    valid = values[np.isfinite(values)]
    return np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None


def ratio(a, b):
    return np.divide(a, b, out=np.full(len(b), np.nan), where=b > 1e-10)


def forecast_stats(rows):
    """Gross calibration on known paths, including overlaps, never a portfolio sum."""
    if rows.empty:
        return dict(n=0, days=0)
    x, y = rows.est_gross, rows.gross
    by_day = rows.groupby("date").net.sum()
    others = rows.net[rows.date != by_day.idxmax()]
    return dict(
        n=len(rows),
        days=rows.date.nunique(),
        estimated=x.mean(),
        actual=y.mean(),
        bias=(x - y).mean(),
        mean_net=rows.net.mean(),
        median_net=rows.net.median(),
        hit=(rows.net > 0).mean(),
        excluding_best_day=others.mean() if len(others) else None,
    )


def calibration(rows, dates):
    x, y = rows.est_gross, rows.gross
    daily = (
        pd.DataFrame(dict(n=1, x=x, y=y, xx=x * x, xy=x * y, bias=x - y, delta=x * (x - 2 * y)))
        .groupby(rows.date)
        .sum()
        .reindex(dates, fill_value=0)
    )
    sums = sample_totals(daily)
    slope = ratio(
        sums["xy"] * sums["n"] - sums["x"] * sums["y"],
        sums["xx"] * sums["n"] - sums["x"] ** 2,
    )
    point = x.cov(y) / x.var() if x.nunique() > 1 else None
    # Average tied ranks. The bootstrap below targets dollar calibration.
    rho = x.rank().corr(y.rank()) if x.nunique() > 1 and y.nunique() > 1 else None
    return dict(
        **forecast_stats(rows),
        spearman=rho,
        slope=point,
        slope_ci=interval(slope),
        intercept=y.mean() - point * x.mean() if point is not None else None,
        bias_ci=interval(ratio(sums["bias"], sums["n"])),
        mse=((y - x) ** 2).mean(),
        mse_minus_zero=daily.delta.sum() / len(y),
        mse_minus_zero_ci=interval(ratio(sums["delta"], sums["n"])),
        daily_bias=daily.loc[daily.n > 0, "bias"].div(daily.n[daily.n > 0]).mean(),
    )


def composition(rows, dates):
    """Decompose the raw spread while retaining the actual passing-signal weights."""
    mask = rows.est_gross > GATE
    yes = rows.loc[mask].groupby("date").net.agg(["sum", "size"])
    no = rows.loc[~mask].groupby("date").net.agg(["mean", "sum", "size"])
    if not len(yes) or not yes.index.isin(no.index).all():
        return None
    daily = (
        pd.DataFrame(
            dict(
                accepted=yes["sum"],
                passed=yes["size"],
                weighted=no["mean"] * yes["size"],
                rejected=no["sum"],
                failed=no["size"],
            )
        )
        .reindex(dates)
        .fillna(0)
    )
    draws = sample_totals(daily)
    p = ratio(draws["accepted"], draws["passed"])
    c = ratio(draws["weighted"], draws["passed"])
    r = ratio(draws["rejected"], draws["failed"])
    accepted = daily.accepted.sum() / daily.passed.sum()
    weighted = daily.weighted.sum() / daily.passed.sum()
    rejected = daily.rejected.sum() / daily.failed.sum()
    return dict(
        raw=accepted - rejected,
        raw_ci=interval(p - r),
        passing_ci=interval(p),
        rejected_at_pass_weights=weighted,
        within=accepted - weighted,
        within_ci=interval(p - c),
        date_mix=weighted - rejected,
        date_mix_ci=interval(c - r),
    )


def matched(rows, dates, keys):
    """Compare above- and below-cost proposals within each stratum and then date."""
    passes = rows.est_gross > GATE
    by = rows.groupby(["date", *keys, passes.rename("pass")]).net.mean().unstack()
    both = by.reindex(columns=[False, True]).dropna()
    if both.empty:
        return dict(cells=0, days=0)
    spread = (both[True] - both[False]).groupby(level="date").mean()
    frame = pd.DataFrame(dict(diff=spread, n=1)).reindex(dates, fill_value=0)
    draws = sample_totals(frame)
    return dict(
        cells=len(both),
        days=len(spread),
        better=int((spread > 0).sum()),
        average=spread.mean(),
        median=spread.median(),
        ci=interval(ratio(draws["diff"], draws["n"])),
        without_best=spread.drop(spread.idxmax()).mean() if len(spread) > 1 else None,
    )


def concentration(fills, daily):
    values = daily.groupby(daily.index.str[:7]).sum()
    quarters = daily.groupby(clusters(daily.index, "Q")).sum()
    net = daily.sum()
    trades = fills.nlargest(3, "net")
    return dict(
        peak_dates={day: money(v) for day, v in daily.nlargest(3).items()},
        peak_trades=trades[["idx", "date", "plan", "side", "reason", "est_gross", "net"]].to_dict(
            "records"
        ),
        without_best_positions=[money(net - trades.net.iloc[:k].sum()) for k in (1, 2, 3)],
        without_best_dates=[money(net - daily.nlargest(k).sum()) for k in (1, 2, 3)],
        symmetric_trim=money(net - daily.nlargest(2).sum() - daily.nsmallest(2).sum()),
        positive_months=int((values > 0).sum()),
        negative_months=int((values < 0).sum()),
        best_month=values.idxmax(),
        without_best_month=money(net - values.max()),
        best_quarter=str(quarters.idxmax()),
        without_best_quarter=money(net - quarters.max()),
        quarters={str(q): money(v) for q, v in quarters.items()},
    )


def accounts(frame, dates):
    """Keep all scheduled sessions, including zeros, in each daily comparison."""

    def chosen(name):
        return frame[(frame.policy == name) & frame.selected.eq(1)]

    def pnl(b):
        return b.groupby("date").net.sum().reindex(dates, fill_value=0)

    selected = chosen("refit")
    fills = selected[selected.reason != "cancel"]
    control = frame[frame.policy == "control"].set_index("idx").loc[selected.idx]
    if control.net.isna().any():
        raise ValueError("Missing matched control")
    net = pnl(selected)
    daily = pd.DataFrame(
        dict(
            refit=net,
            refit_minus_control=net - pnl(chosen("control")),
            same_entries_minus_control=net - pnl(control),
            refit_minus_unscreened=net - pnl(chosen("integrated")),
            days=1,
        )
    )
    differences = {}
    for unit in ("day", "M", "Q"):
        totals = sample_totals(daily, unit)
        for key in daily.columns.drop("days"):
            result = differences.setdefault(
                key, dict(net=money(daily[key].sum()), mean=daily[key].mean())
            )
            result[unit + "_ci"] = interval(totals[key] / totals["days"])
    return dict(
        **forecast_stats(fills),
        expected_net=money((fills.est_gross - fills.cost).sum()),
        realized=money(net.sum()),
        scheduled=len(dates),
        differences=differences,
        concentration=concentration(fills, net),
    )


def analyze(frame, years, before="2027"):
    dates = [d for d in CALENDAR if int(d[:4]) in years and d < before]
    a = frame[frame.date.isin(dates)]
    raw = a[(a.policy == "integrated") & a.gross.notna()]
    passed = raw.est_gross > GATE
    bins = pd.cut(
        raw.est_gross,
        bins=[-np.inf, 0, GATE, GATE + 2.50, np.inf],
        labels=["nonpositive", "below_cost", "first_pair_tick", "above_first_pair_tick"],
    )
    return dict(
        offers=calibration(raw, dates),
        passed=forecast_stats(raw[passed]),
        failed=forecast_stats(raw[~passed]),
        bands={str(k): forecast_stats(b) for k, b in raw.groupby(bins, observed=False)},
        composition=composition(raw, dates),
        matched_day=matched(raw, dates, []),
        matched_setup=matched(raw, dates, ["plan", "side"]),
        account=accounts(a, dates),
    )


def study(root=OUT):
    path = root / "integrated.csv.gz"
    a = pd.read_csv(path, float_precision="round_trip")
    report = json.loads((root / "integrated.json").read_text())
    validate(a, report)
    output = dict(
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        draws=DRAWS,
        seed=SEED,
        gate=GATE,
        years=PERIODS,
        scenarios={},
    )
    for scenario, frame in a.groupby("scenario"):
        periods = {**PERIODS, **{str(y): (y,) for y in range(2022, 2027)}}
        output["scenarios"][scenario] = {k: analyze(frame, years) for k, years in periods.items()}
        output["scenarios"][scenario]["recent_through_sep_2026"] = analyze(
            frame, PERIODS["recent"], before="2026-10"
        )
    return output


if __name__ == "__main__":
    result = study()
    (OUT / "stability.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
