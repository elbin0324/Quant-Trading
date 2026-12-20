"""Evaluate V14 signed predictions, fixed-entry alternatives and approval timing."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant.m2_sim import COST, USD
from tools.m13_challenge import (
    DRAWS,
    FIELDS,
    PATH,
    SCENARIOS,
    SEED,
    Months,
    _forecast,
    _paired,
    _panel,
)

CONTROLS = {
    "clock": ("clock_r", "clock_side"),
    "market": ("market_r", "market_side"),
    "v13": ("v13_signed_r", "v13_best"),
}
EXTRA = ["signed_r", "v14_side", *(k for pair in CONTROLS.values() for k in pair)]


def _validated(offers):
    """All scores point long when positive. Only V13 breaks ties by approach."""
    risk = USD * offers.pts
    value = risk * offers.signed_r
    # Match the account's floating-point tie treatment at the cost boundary.
    approved = abs(value) - COST > 1e-12
    if (
        not offers.pts.between(8, 20).all()
        or (offers.pts % 0.25).any()
        or not np.isfinite(offers[EXTRA].to_numpy(float)).all()
        or not np.allclose(offers.p_long, value - COST, rtol=0, atol=1e-10)
        or not np.allclose(offers.p_short, -value - COST, rtol=0, atol=1e-10)
        or not np.array_equal(offers.best_side, np.where(value >= 0, 1, -1))
        or not np.array_equal(offers.v14_side, np.where(approved, offers.best_side, 0))
    ):
        raise ValueError("Inconsistent signed forecast, stop or economic gate")
    for name, (score, side) in CONTROLS.items():
        ties = offers.d if name == "v13" else 1
        expected = np.where(offers[score] == 0, ties, np.sign(offers[score]))
        if not np.array_equal(offers[side], expected):
            raise ValueError(f"Inconsistent {name} direction")
    # Reuse the original protected-path and ledger checks. Their approval
    # argument is named v13_side. Supply the V14 decision to those checks only.
    return offers.assign(v13_side=offers.v14_side)


def _sample(a, months, mask, fee):
    """Use complete pairs for signed losses and each same-entry comparison."""
    paired = _paired(a, months, mask)
    long, short = a.long_net.to_numpy(), a.short_net.to_numpy()
    valid = mask & np.isfinite(long) & np.isfinite(short)
    contrast = (long - short) / 2
    y = contrast / (USD * a.pts.to_numpy())
    x, sign = a.signed_r.to_numpy(), a.best_side.to_numpy()
    loss = {"model": (y - x) ** 2, "zero": y**2}
    deltas = {}
    for name, (score, side) in CONTROLS.items():
        loss[name] = (y - a[score].to_numpy()) ** 2
        control = a[side].to_numpy()
        deltas["vs_" + name] = (sign - control) * contrast
        paired["changed_" + name] = int((valid & (sign != control)).sum())
    for name in ("zero", *CONTROLS):
        loss["vs_" + name] = loss["model"] - loss[name]
    # Ordinary cost anchors the original forecast even under stress. The
    # shared component includes any fee change or saving on a cancellation.
    directional = sign * contrast
    expected = a.predicted.to_numpy() + COST
    paid = np.where(a.reason.eq("cancel"), 0.0, fee)
    extra = months.means(
        valid,
        **deltas,
        expected_directional=expected,
        realized_directional=directional,
        directional_error=directional - expected,
        common_gross=(long + short) / 2 + paid,
        fee_change=paid - COST,
    )
    paired.update(extra)
    return dict(
        n=int(mask.sum()),
        longs=int((mask & (sign == 1)).sum()),
        shorts=int((mask & (sign == -1)).sum()),
        canceled=int((mask & a.reason.eq("cancel")).sum()),
        unresolved=int((mask & a.reason.eq("unresolved")).sum()),
        forecast=_forecast(a, months, mask),
        paired=paired,
        signed_mse=months.means(valid, **loss),
        slope=months.means(valid, weights=x**2, model=x * y),
    )


def _selection(a, months):
    """Expected net from the same approval counts in matched cells, before routing."""
    known = a.net.notna()
    cells = a.loc[known].groupby(["date", "cash", "best_side", "stop_band"])
    control = cells.net.transform("mean").reindex(a.index)
    share = cells.active.transform("mean").reindex(a.index)
    varied = share.between(0, 1, inclusive="neither").to_numpy()
    approved = (known & a.active).to_numpy()
    values = dict(actual=a.net, placebo=control, lift=a.net - control)
    return dict(
        all=months.means(approved, **values),
        varied=months.means(approved & varied, **values),
    )


def _period(a, days, fee):
    months = Months(days, a.date)
    masks = dict(all=np.ones(len(a), bool), active=a.active.to_numpy(), fills=a.fills.to_numpy())
    result = {name: _sample(a, months, mask, fee) for name, mask in masks.items()}
    result["selection"] = _selection(a, months)
    # Fixed forecast bins measured in ordinary net dollars, including passes.
    band = np.searchsorted([0, COST, 2 * COST], a.predicted)
    labels = ("nonpositive", "to_3.72", "to_7.44", "above_7.44")
    result["calibration"] = {name: _forecast(a, months, band == i) for i, name in enumerate(labels)}
    return result


def periods(offers, days):
    """Use the same scheduled dates and volume cutoff for both studies."""
    days = list(days)
    if not days or days != sorted(set(days)) or not set(offers.date).issubset(days):
        raise ValueError("Expected a unique ordered calendar covering all offers")
    periods = dict(
        all=days,
        recent=[d for d in days if d[:4] in ("2025", "2026")],
        late_2026=[d for d in days if "2026-08-01" <= d < "2027"],
    )
    for year in sorted({day[:4] for day in days}):
        periods[year] = [d for d in days if d.startswith(year)]
    return {name: calendar for name, calendar in periods.items() if calendar}


def challenge(offers, ledger, days):
    """Audit the historical predictions without adjusting a score or an order."""
    calendars = periods(offers, days)
    offers = _validated(offers)
    result = dict(draws=DRAWS, seed=SEED)
    for scenario, (prefix, fee) in SCENARIOS.items():
        rows = ledger.loc[ledger.policy.eq("model") & ledger.scenario.eq(scenario)]
        a = _panel(offers, rows, prefix, fee)
        a[EXTRA] = offers[EXTRA].reset_index(drop=True)
        a["stop_band"] = np.searchsorted([10, 15], a.pts)
        result[scenario] = {
            name: _period(a.loc[a.date.isin(calendar)], calendar, fee)
            for name, calendar in calendars.items()
        }
    return result


def published(root=Path("artifacts/model14")):
    fields = FIELDS + EXTRA + [prefix + k for prefix, _ in SCENARIOS.values() for k in PATH]
    offers = pd.read_csv(root / "offers.csv.gz", usecols=fields, float_precision="round_trip")
    ledger = pd.read_csv(root / "ledger.csv.gz", float_precision="round_trip")
    days = json.loads((root / "summary.json").read_text())["days"]
    return challenge(offers, ledger, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model14"))
    root = parser.parse_args().root
    data = json.dumps(published(root), allow_nan=False, separators=(",", ":"))
    (root / "challenge.json").write_text(data + "\n", encoding="utf-8")
