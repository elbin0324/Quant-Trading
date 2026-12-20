"""Model 13. Does the activity screen select better opportunities and directions?"""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ID = ["date", "s", "d", "stage", "trigger"]
FIELDS = [*ID, "kind", "rule", "pts", "p_long", "p_short", "best_side", "v13_side"]
PATH = [f"{side}_{k}" for side in ("long", "short") for k in ("reason", "gross", "net")]
SCENARIOS = {"normal": ("n_", 3.72), "both": ("z_", 6.22)}
DRAWS, SEED = 5000, 4017


class Months:
    """Paired resampling of complete calendar months, including those without offers."""

    def __init__(self, days, dates):
        months = sorted({day[:7] for day in days})
        self.index = pd.Index(months).get_indexer(dates.str[:7])
        n = len(months)
        draws = np.random.default_rng(SEED).integers(n, size=(DRAWS, n))
        ids = draws + n * np.arange(DRAWS)[:, None]
        self.counts = np.bincount(ids.ravel(), minlength=n * DRAWS).reshape(DRAWS, n).astype(float)

    def means(self, mask, *, weights=None, **values):
        """Optionally divide totals by resampled sums of weights instead of counts."""
        months = self.index[mask]
        k = self.counts.shape[1]
        w = np.ones(len(months)) if weights is None else weights[mask]
        denom = np.bincount(months, weights=w, minlength=k)
        support = int(np.count_nonzero(denom))
        out = dict(n=len(months), months=support)
        size = self.counts @ denom
        good = size > 0
        for name, value in values.items():
            selected = np.asarray(value)[mask]
            if not np.isfinite(selected).all():
                raise ValueError(f"Missing observations in {name}")
            out[name] = float(selected.sum() / denom.sum()) if support else None
            ci = None
            if support > 1:
                totals = np.bincount(months, weights=selected, minlength=k)
                sampled = (self.counts @ totals)[good] / size[good]
                ci = np.quantile(sampled, [0.025, 0.975]).tolist()
            out[name + "_ci"] = ci
        return out


def _panel(offers, ledger, prefix, fee):
    """Verify matched keys and prices and mark the actual completed positions."""
    path = {prefix + k: k for k in PATH}
    a = offers[[*FIELDS, *path]].rename(columns=path).reset_index(drop=True)
    a["month"] = a.date.str[:7]
    a["cash"] = a.trigger.between(55_800, 79_200, inclusive="left")
    a["active"] = a.v13_side.ne(0)
    a["predicted"] = np.maximum(a.p_long, a.p_short)
    a["positive"] = a.predicted.gt(0)
    side = a.best_side.to_numpy()
    if (
        a.duplicated(ID).any()
        or not a.rule.isin([-1, 1]).all()
        or not a.best_side.isin([-1, 1]).all()
        or (a.active & a.v13_side.ne(a.best_side)).any()
        or not np.isfinite(a[["p_long", "p_short"]]).all().all()
        or ((a.p_long - a.p_short) * side < -1e-10).any()
    ):
        raise ValueError("Ambiguous keys or inconsistent decisions")
    for name in ("long", "short"):
        reason = a[name + "_reason"]
        gross, net = a[name + "_gross"], a[name + "_net"]
        cancel, unknown = reason.eq("cancel"), reason.eq("unresolved")
        if (
            not reason.isin(["time", "stop", "gap", "cancel", "unresolved"]).all()
            or not unknown.equals(gross.isna())
            or not unknown.equals(net.isna())
            or (cancel & gross.ne(0)).any()
            or not np.allclose(net, gross - fee * ~cancel, rtol=0, atol=1e-8, equal_nan=True)
        ):
            raise ValueError(f"Inconsistent {name} path or costs")
    for field in ("net", "reason"):
        a[field] = np.where(side > 0, a["long_" + field], a["short_" + field])
    if ledger.duplicated(ID).any():
        raise ValueError("Duplicate model orders")
    pos = pd.MultiIndex.from_frame(a[ID]).get_indexer(pd.MultiIndex.from_frame(ledger[ID]))
    selected = a.iloc[pos]
    if (
        (pos < 0).any()
        or not selected.active.all()
        or not np.array_equal(selected.best_side, ledger.side)
        or not np.array_equal(selected.reason, ledger.reason)
        or not np.allclose(
            selected.net, ledger.net.astype(float), rtol=0, atol=1e-8, equal_nan=True
        )
    ):
        raise ValueError("Ledger does not match decisions and selected paths")
    a["fills"] = False
    a.loc[pos, "fills"] = ~ledger.reason.isin(["cancel", "unresolved"]).to_numpy()
    return a


def _forecast(a, m, mask):
    """Actual chosen payoffs, even if the alternative side is unknown."""
    known = mask & a.net.notna().to_numpy()
    return m.means(known, predicted=a.predicted, realized=a.net, bias=a.predicted - a.net)


def _paired(a, m, mask):
    """Every alternate side uses its own stop and shares the actual signal and entry."""
    valid = mask & a.long_net.notna().to_numpy() & a.short_net.notna().to_numpy()
    side = a.best_side.to_numpy()
    rule = a.rule.to_numpy()
    long, short = a.long_net.to_numpy(), a.short_net.to_numpy()
    d, coin = (long - short) / 2, (long + short) / 2
    net = coin + side * d
    # In each cell every position receives the observed mean sign under permutation.
    cells = a.loc[valid].groupby(["month", "rule", "cash"])
    mix = np.zeros(len(a))
    mix[valid] = cells.best_side.transform("mean")
    out = m.means(
        valid,
        net=net,
        rule=coin + rule * d,
        fade=coin - rule * d,
        coin=coin,
        long=long,
        side_mix=coin + mix * d,
        vs_rule=(side - rule) * d,
        vs_fade=(side + rule) * d,
        vs_coin=side * d,
        vs_long=(side - 1) * d,
        vs_mix=(side - mix) * d,
        accuracy=(1 + side * np.sign(d)) / 2,
    )
    out["mixed_entries"] = int((valid & (abs(mix) < 1)).sum())
    # Sum net = sum coin + (2 * capture - 1) * sum |D|. Zero D contributes
    # common P&L but no directional mass. Break-even can lie outside [0, 1].
    mag = abs(d)
    ratio = m.means(
        valid,
        weights=mag,
        capture=(mag + side * d) / 2,
        break_even=(mag - coin) / 2,
        margin=net / 2,
    )
    out.update({k: v for k, v in ratio.items() if k not in ("n", "months")})
    return out


def _sample(a, m, mask):
    positive = mask & a.positive.to_numpy()
    count = int(mask.sum())
    return dict(
        n=count,
        positive=int(positive.sum()),
        positive_share=float(positive.sum() / count) if count else None,
        canceled=int((mask & a.reason.eq("cancel")).sum()),
        unresolved=int((mask & a.reason.eq("unresolved")).sum()),
        forecast=_forecast(a, m, mask),
        paired=_paired(a, m, mask),
    )


def _timing(a, m):
    """Reallocate active flags in a cell, preserving each opportunity's own side."""
    known = a.net.notna()
    cells = a.loc[known].groupby(["date", "rule", "cash"])
    # The expected sum over k selections in a cell is k times its mean payoff.
    # Attribute that mean to each actual selection to retain the correct weight.
    control = cells.net.transform("mean").reindex(a.index)
    varied = cells.active.transform("mean").reindex(a.index).between(0, 1, inclusive="neither")
    eligible = (known & a.active).to_numpy()
    values = dict(actual=a.net, placebo=control, lift=a.net - control)
    return dict(
        all=m.means(eligible, **values),
        varied=m.means(eligible & varied.to_numpy(), **values),
    )


def _period(a, days, *, details):
    m = Months(days, a.date)
    masks = {
        "all": np.ones(len(a), bool),
        "active": a.active.to_numpy(),
        "economic": a.positive.to_numpy(),
        "fills": a.fills.to_numpy(),
    }
    out = {name: _sample(a, m, mask) for name, mask in masks.items()}
    out["timing"] = _timing(a, m)
    if details:
        fills = masks["fills"]
        out["conflicts"] = _paired(a, m, fills & a.best_side.ne(a.rule).to_numpy())
        out["by_kind"] = {
            kind: _sample(a, m, fills & a.kind.eq(kind).to_numpy())
            for kind in sorted(a.kind.unique())
        }
        # Fixed boundaries in ordinary net USD. Stress keeps the same forecasts.
        band = np.searchsorted([0, 3.72, 7.44], a.predicted)
        labels = ("nonpositive", "to_3.72", "to_7.44", "above_7.44")
        out["calibration"] = {
            name: {k: _forecast(a, m, masks[name] & (band == j)) for j, k in enumerate(labels)}
            for name in ("all", "active", "fills")
        }
    return out


def challenge(offers, ledger, days, *, policy="model"):
    """Compare active proposals, positive forecasts and routed trades at both clocks."""
    days = list(days)
    if not days or len(set(days)) != len(days) or not set(offers.date).issubset(days):
        raise ValueError("Expected a unique calendar covering every opportunity")
    calendars = {"all": days, "recent": [d for d in days if d[:4] in ("2025", "2026")]}
    for year in sorted({d[:4] for d in days}):
        calendars[year] = [d for d in days if d.startswith(year)]
    result = dict(draws=DRAWS, seed=SEED, policy=policy)
    for scenario, (prefix, fee) in SCENARIOS.items():
        records = ledger.loc[ledger.policy.eq(policy) & ledger.scenario.eq(scenario)]
        panel = _panel(offers, records, prefix, fee)
        result[scenario] = {
            name: _period(
                panel.loc[panel.date.isin(calendar)], calendar, details=name in ("all", "recent")
            )
            for name, calendar in calendars.items()
            if calendar
        }
    return result


def published(root=Path("artifacts/model13")):
    fields = FIELDS + [prefix + k for prefix, _ in SCENARIOS.values() for k in PATH]
    offers = pd.read_csv(root / "offers.csv.gz", usecols=fields, float_precision="round_trip")
    ledger = pd.read_csv(root / "ledger.csv.gz", float_precision="round_trip")
    days = json.loads((root / "summary.json").read_text())["days"]
    return challenge(offers, ledger, days)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("artifacts/model13"))
    print(json.dumps(published(parser.parse_args().root), allow_nan=False, indent=2))
