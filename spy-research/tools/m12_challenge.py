"""Paired counterfactuals on Model 12 opportunities, before account routing."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DRAWS, SEED = 5000, 12026
KEY = ["date", "s", "d"]
ID = [*KEY, "stage", "trigger"]
SCORES = ["p_long", "p_short", "best_side", "trade_side", "p_wait", "wait", "v12_side"]
FIELDS = [
    *ID,
    "pts",
    "x_clock_cash",
    "x_level_near",
    "placebo_level_near",
    "geom_long",
    "geom_short",
    "geom_side",
    *SCORES,
]
PATH = [
    "entry",
    "fixed_reason",
    "fixed_gross",
    *(f"{s}_{k}" for s in ("long", "short") for k in ("gross", "net", "exit")),
]


class Months:
    """Use the same month multiplicities for every contrast in a period."""

    def __init__(self, dates):
        self.days, day = np.unique(dates, return_inverse=True)
        labels, months = np.unique(pd.Index(self.days).str[:7], return_inverse=True)
        self.by_day, self.by_row = months, months[day]
        n = len(labels)
        draws = np.random.default_rng(SEED).integers(n, size=(DRAWS, n))
        # One frequency vector per draw. Ratios use the resampled denominators.
        self.counts = (
            np.bincount((draws + n * np.arange(DRAWS)[:, None]).ravel(), minlength=n * DRAWS)
            .reshape(DRAWS, n)
            .astype(float)
        )

    def means(self, mask, *, by_day=False, **values):
        m = (self.by_day if by_day else self.by_row)[mask]
        k = self.counts.shape[1]
        freq = np.bincount(m, minlength=k)
        size = self.counts @ freq
        good = size > 0
        support = int(np.count_nonzero(freq))
        out = dict(n=len(m), months=support)
        for name, x in values.items():
            v = np.asarray(x, float)[mask]
            if not np.isfinite(v).all():
                raise ValueError(f"Unpriced observations in {name}")
            out[name] = float(v.mean()) if len(v) else None
            ci = None
            if support > 1:
                totals = np.bincount(m, weights=v, minlength=k)
                sampled = (self.counts @ totals)[good] / size[good]
                ci = np.quantile(sampled, [0.025, 0.975]).tolist()
            out[name + "_ci"] = ci
        return out


def _paired(panel):
    """Attach an optional recheck to each initial decision without dropping parents."""
    if panel.empty or panel.duplicated(KEY + ["stage"]).any() or not panel.stage.isin([0, 1]).all():
        raise ValueError("Expected one row per date, return, approach and stage")
    a = panel.loc[panel.stage == 0].set_index(KEY)
    b = panel.loc[panel.stage == 1].set_index(KEY)
    if not b.index.isin(a.index).all():
        raise ValueError("Orphan recheck")
    b = b.reindex(a.index).reset_index()
    a = a.reset_index()
    w = a.wait.to_numpy(bool)
    if (
        not a.trigger.eq(a.s).all()
        or (b.trigger <= a.s).any()
        or (b.trigger.notna() & b.pts.ne(a.pts)).any()
        or not a.best_side.isin([-1, 1]).all()
        or not a.geom_side.isin([-1, 1]).all()
        or not np.array_equal(a.v12_side, np.where(w, 0, a.trade_side))
        or not np.array_equal(b.v12_side.fillna(0), np.where(w, b.trade_side.fillna(0), 0))
    ):
        raise ValueError("Inconsistent recheck, risk or out-of-year decisions")
    return a, b


def _pick(frame, side, field="net"):
    """An unsubmitted order is worth zero even if a forced exit is unresolved."""
    return np.where(
        side > 0, frame["long_" + field], np.where(side < 0, frame["short_" + field], 0)
    )


def _direction(a, m):
    # The two stops can both lose. An even coin earns the midpoint, not zero.
    long, short = a.long_gross.to_numpy(), a.short_gross.to_numpy()
    d = (long - short) / 2
    forecast = (a.p_long - a.p_short).to_numpy() / 2
    geometry = (a.geom_long - a.geom_short).to_numpy() / 2
    side = a.best_side.to_numpy()
    risk2 = (5 * a.pts.to_numpy()) ** 2
    known = np.isfinite(d)
    return m.means(
        known,
        accuracy=(1 + np.sign(forecast) * np.sign(d)) / 2,
        coin_gross=(long + short) / 2,
        advantage=side * d,
        gross=(long + short) / 2 + side * d,
        vs_follow=(side - a.d) * d,
        vs_fade=(side + a.d) * d,
        vs_geometry=(side - a.geom_side) * d,
        mse_vs_zero=forecast * (forecast - 2 * d) / risk2,
        mse_vs_geometry=((forecast - d) ** 2 - (geometry - d) ** 2) / risk2,
    )


def _calibration(m, forecast, realized, selected):
    known = np.isfinite(forecast) & np.isfinite(realized)
    x, y = np.asarray(forecast), np.asarray(realized)
    values = dict(predicted=x, realized=y, bias=x - y, mse_vs_zero=x * (x - 2 * y))
    return dict(
        all=m.means(known, **values),
        selected=m.means(known & selected, **values),
    )


def _bridge(a, b, baseline, m, *, force_later=False):
    """First change entry time keeping the initial side, then change side."""
    if force_later:
        # Exploratory timing control. Keep the absent watches and frozen sides.
        wait = np.ones(len(a), bool)
        side = b.best_side.fillna(0).to_numpy()
    else:
        wait = a.wait.to_numpy(bool)
        side = np.where(wait, b.v12_side.fillna(0), a.v12_side)
    g0, n0 = _pick(a, baseline, "gross"), _pick(a, baseline)
    g1 = np.where(wait, _pick(b, side, "gross"), _pick(a, side, "gross"))
    n1 = np.where(wait, _pick(b, side), _pick(a, side))
    c0, c1 = np.round(g0 - n0, 2), np.round(g1 - n1, 2)
    old, new = c0 > 0, c1 > 0
    both = old & new
    missed, added = old & ~new, new & ~old
    same = np.where(wait, _pick(b, baseline, "gross"), g0)
    pair = np.isfinite(n0) & np.isfinite(n1)
    known = pair & (~both | np.isfinite(same))

    entry = np.where(both & wait, 5 * baseline * (a.entry - b.entry), 0)
    exits = _pick(b, baseline, "exit") - _pick(a, baseline, "exit")
    exit_move = np.where(both & wait, 5 * baseline * exits, 0)
    change = np.where(both, g1 - same, 0)
    terms = dict(
        missed_gains=np.where(missed, -np.maximum(g0, 0), 0),
        avoided_losses=np.where(missed, -np.minimum(g0, 0), 0),
        added_gross=np.where(added, g1, 0),
        entry=entry,
        exit=exit_move,
        side=change,
        saved_cost=c0 - c1,
    )
    delta = np.round(n1 - n0, 2)
    if not np.array_equal(np.rint(100 * sum(terms.values())[known]), np.rint(100 * delta[known])):
        raise ArithmeticError("Unreconciled gross, fee, timing or direction change")
    shared = known & both & wait
    plans = {"base": n0, "later" if force_later else "v12": n1}
    return dict(
        unresolved=int((~pair).sum()),
        missing_same_side=int((pair & ~known).sum()),
        paired=m.means(pair, net=delta),
        per_parent=m.means(known, **plans, net=delta, gross=g1 - g0, **terms),
        removed=m.means(known & missed, net=delta),
        added=m.means(known & added, net=delta),
        delayed_both=m.means(
            shared, entry=entry, exit=exit_move, timing=entry + exit_move, side=change, net=delta
        ),
        reversed=m.means(shared & (side != baseline), side=change),
    )


def _shuffle(a, m, action, mask, continuation=None):
    """Exact conditional expectation over permutations, retaining action counts."""
    payoffs = {1: a.long_net.to_numpy(), -1: a.short_net.to_numpy(), 0: np.zeros(len(a))}
    if continuation is not None:
        payoffs[2] = continuation
    known = mask & np.logical_and.reduce([np.isfinite(x) for x in payoffs.values()])
    # Compute composition only among eligible, fully priced alternatives.
    index = a.loc[known, ["date", "d", "x_clock_cash"]]
    cells = index.groupby(list(index)).ngroup().to_numpy(int)
    count = np.bincount(cells)
    mix = np.zeros(len(count), int)
    actual, control = np.zeros(len(a)), np.zeros(len(a))
    for label, y in payoffs.items():
        chosen = action[known] == label
        n = np.bincount(cells, weights=chosen, minlength=len(count))
        mix += n > 0
        actual[known] += chosen * y[known]
        control[known] += (n / count)[cells] * y[known]
    informative = known.copy()
    informative[known] = mix[cells] > 1
    values = dict(actual=actual, placebo=control, lift=actual - control)
    return dict(
        unresolved=int((mask & ~known).sum()),
        cells=len(count),
        varied_cells=int((mix > 1).sum()),
        all=m.means(known, **values),
        varied=m.means(informative, **values),
    )


def _levels(a, m):
    """Compare real-only with shifted-only proximity using uninterrupted marks."""
    real = a.x_level_near.eq(1)
    sham = a.placebo_level_near.eq(1)
    known = a.fixed_reason.eq("time")
    group = ["date", "d", "x_clock_cash"]
    sample = a.loc[known & (real ^ sham), group].copy()
    sample["real"] = real
    sample["follow"] = a.d * a.fixed_gross
    cells = sample.groupby(group + ["real"]).follow.mean().unstack()
    pairs = cells.reindex(columns=[False, True]).dropna()
    days = pairs.groupby(level="date").mean().reindex(m.days)
    return dict(
        real_only=int((known & real & ~sham).sum()),
        shifted_only=int((known & ~real & sham).sum()),
        excluded_path=int((~known).sum()),
        cells=len(pairs),
        daily=m.means(
            days[True].notna().to_numpy(),
            by_day=True,
            real=days[True],
            shifted=days[False],
            spread=days[True] - days[False],
        ),
    )


def _period(a, b):
    m = Months(a.date)
    wait = a.wait.to_numpy(bool)
    present = b.trigger.notna().to_numpy()
    forced = a.best_side.to_numpy()
    gated = a.trade_side.to_numpy()
    later = b.trade_side.fillna(0).to_numpy()
    continuation = _pick(b, later)
    return dict(
        parents=len(a),
        waits=int(wait.sum()),
        absent=int((~present).sum()),
        waits_absent=int((wait & ~present).sum()),
        direction=_direction(a, m),
        immediate=_calibration(m, np.maximum(a.p_long, a.p_short), _pick(a, forced), gated != 0),
        wait=_calibration(m, a.p_wait, continuation, wait),
        vs_forced=_bridge(a, b, forced, m),
        vs_gated=_bridge(a, b, gated, m),
        exploratory=dict(
            later_vs_now=_bridge(a, b, forced, m, force_later=True),
            shuffle_later=_shuffle(b, m, b.best_side.fillna(0).to_numpy(), present),
        ),
        shuffles=dict(
            forced=_shuffle(a, m, forced, np.ones(len(a), bool)),
            first=_shuffle(a, m, np.where(wait, 2, gated), np.ones(len(a), bool), continuation),
            immediate=_shuffle(a, m, gated, ~wait),
            recheck=_shuffle(b, m, later, wait & present),
        ),
        levels=_levels(a, m),
    )


def study(panel):
    """Summarize the joined panel with frozen forecasts at both execution settings."""
    out = dict(draws=DRAWS, seed=SEED)
    for scenario, prefix in (("normal", "n_"), ("both", "z_")):
        paths = {prefix + k: k for k in PATH}
        a, b = _paired(panel[[*FIELDS, *paths]].rename(columns=paths))
        year = a.date.str[:4]
        groups = {"all": np.ones(len(a), bool), "recent": year.isin(["2025", "2026"])}
        groups.update({y: year.eq(y) for y in sorted(year.unique())})
        out[scenario] = {
            label: _period(a.loc[mask], b.loc[mask]) for label, mask in groups.items() if mask.any()
        }
    return out


def _replace_scores(offers, scores):
    """Retain paths and the original geometry control when changing forecasts."""
    joined = offers.drop(columns=SCORES).merge(
        scores[[*ID, *SCORES]], on=ID, how="left", validate="one_to_one", indicator=True
    )
    if len(scores) != len(offers) or not joined["_merge"].eq("both").all():
        raise ValueError("Boosted forecasts do not match the published decision keys")
    return joined.drop(columns="_merge")


def published(root=Path("artifacts/model12"), *, boost=False):
    keep = FIELDS + [f"{s}_{k}" for s in ("n", "z") for k in PATH]
    offers = pd.read_csv(root / "offers.csv.gz", usecols=keep, float_precision="round_trip")
    if boost:
        scores = pd.read_csv(
            root / "boost.csv.gz", usecols=[*ID, *SCORES], float_precision="round_trip"
        )
        offers = _replace_scores(offers, scores)
    return study(offers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--boost", action="store_true", help="Replay the exploratory forecasts")
    print(json.dumps(published(boost=cli.parse_args().boost), allow_nan=False, indent=2))
