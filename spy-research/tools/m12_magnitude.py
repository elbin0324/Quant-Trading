"""Can the decision-time inputs predict the size of the protected side contrast?"""

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from threadpoolctl import threadpool_limits

from quant.m2_sim import USD
from quant.m5_panel import dump
from quant.m12_boost import PARAMS as BOOST_PARAMS
from tools.m12_build import YEARS, load
from tools.m12_challenge import DRAWS, SEED, Months

PARAMS = dict(BOOST_PARAMS, loss="log_loss")
OUT = Path("artifacts/model12")
KEY = ["date", "s", "d"]


def _forecast(rows):
    """Only earlier, resolved ordinary pairs may set the label or reference rates."""
    geometry = sorted(c for c in rows if c.startswith(("g_", "x_clock_")))
    fields = (
        ["d", "atr"]
        + geometry
        + sorted(c for c in rows if c.startswith("x_") and c not in geometry)
    )
    x = rows[fields].to_numpy(float)
    dates = pd.to_datetime(rows.date, format="%Y-%m-%d")
    year = dates.dt.year.to_numpy()
    cash = rows.x_clock_cash.to_numpy()
    slot = rows.s.to_numpy(int) // 1800
    risk = rows.pts.to_numpy(float) * USD
    diff = (rows.n_long_gross - rows.n_short_gross).to_numpy(float) / 2
    if (
        not np.isfinite(x).all()
        or not np.isfinite(risk).all()
        or (risk <= 0).any()
        or not np.isin(cash, (0, 1)).all()
        or (slot < 0).any()
        or (slot >= 46).any()
        or np.isinf(diff).any()
        or dates.isna().any()
    ):
        raise ValueError("Invalid magnitude inputs")
    large = abs(diff) >= risk
    results = np.full((len(rows), 5), np.nan)
    audit = []
    for y in np.unique(year[year >= 2021]):
        train = (year < y) & np.isfinite(diff)
        test = year == y
        if not train.any():
            raise ValueError("Magnitude fit lacks historical outcomes")
        base = large[train].mean()
        clock = np.full(test.sum(), base)
        for session in (0, 1):
            old = train & (cash == session)
            if old.any():
                clock[cash[test] == session] = large[old].mean()
        # Supplementary control for time-of-day patterns within cash and outside hours.
        count = np.bincount(slot[train], minlength=46)[slot[test]]
        hits = np.bincount(slot[train], weights=large[train], minlength=46)[slot[test]]
        half_hour = np.divide(hits, count, out=clock.copy(), where=count > 0)
        if 0 < base < 1:
            model = HistGradientBoostingClassifier(**PARAMS).fit(x[train], large[train])
            p = model.predict_proba(x[test])[:, 1]
        else:
            p = np.full(test.sum(), base)
        # A retrospective display only. Equal forecasts stay together even if
        # this makes the groups unequal. These ranks cannot generate an order.
        q = np.ceil(5 * pd.Series(p).rank(method="average", pct=True).to_numpy())
        results[test] = np.column_stack((p, np.full(len(p), base), clock, half_hour, q))
        audit.append(
            dict(
                year=int(y),
                first=rows.loc[train, "date"].min(),
                last=rows.loc[train, "date"].max(),
                n=int(train.sum()),
                large=int(large[train].sum()),
                scored=int(test.sum()),
            )
        )
    live = year >= 2021
    if not live.any() or not np.isfinite(results[live]).all():
        raise ValueError("Missing out-of-year forecasts")
    scored = rows.loc[live].reset_index(drop=True)
    scored[["prob", "base", "clock", "half_hour", "quintile"]] = results[live]
    scored["year"] = year[live]
    return scored, dict(params=PARAMS, features=fields, fits=audit)


def _sides(rows):
    """Read only previously saved choices. They are never features or targets."""
    expected = pd.MultiIndex.from_frame(rows[KEY])
    sides = {}
    for name, file in (("frozen", "offers"), ("boost", "boost")):
        cols = KEY + ["stage", "best_side"]
        side = pd.read_csv(OUT / (file + ".csv.gz"), usecols=cols)
        parents = side.loc[side.stage.eq(0)].set_index(KEY).best_side
        if not parents.index.is_unique or len(parents) != len(rows):
            raise ValueError("Inconsistent magnitude comparison keys")
        sides[name] = parents.reindex(expected).to_numpy()
    return sides


def _calibration(rows, m, scopes):
    diff = (rows.n_long_gross - rows.n_short_gross).to_numpy(float) / 2
    label = (abs(diff) >= USD * rows.pts.to_numpy(float)).astype(float)
    p = rows.prob.to_numpy()
    brier = (p - label) ** 2
    stats = {}
    for key, mask in scopes.items():
        ok = mask & np.isfinite(diff)
        y = label[ok]
        score = m.means(
            ok,
            predicted=p,
            observed=label,
            brier=brier,
            vs_base=brier - (rows.base.to_numpy() - label) ** 2,
            vs_clock=brier - (rows.clock.to_numpy() - label) ** 2,
            vs_half_hour=brier - (rows.half_hour.to_numpy() - label) ** 2,
        )
        score.update(
            unknown=int((mask & ~ok).sum()),
            dates=int(rows.loc[ok, "date"].nunique()),
            cash=float(rows.loc[ok, "x_clock_cash"].mean()) if ok.any() else None,
            auc=float(roc_auc_score(y, p[ok])) if len(np.unique(y)) == 2 else None,
        )
        stats[key] = score
    return stats


def _direction(rows, m, scopes, sides, prefix):
    """Point estimates use the paired gross contrast and actual paid fee per event."""
    gross = rows[[prefix + k + "_gross" for k in ("long", "short")]].to_numpy(float)
    net = rows[[prefix + k + "_net" for k in ("long", "short")]].to_numpy(float)
    fee = np.round(gross - net, 2)
    pair = np.isfinite(gross).all(axis=1) & np.isfinite(net).all(axis=1)
    if np.any((fee[:, 0] != fee[:, 1]) & pair) or (fee[pair] < 0).any():
        raise ValueError("Protected sides require the same nonnegative charge")
    common = gross.mean(axis=1)
    contrast = (gross[:, 0] - gross[:, 1]) / 2
    size = abs(contrast)
    cost = fee[:, 0]
    stats = {}
    for key, mask in scopes.items():
        ok = mask & pair
        total = size[ok].sum()
        score = m.means(ok, common=common, magnitude=size, fee=cost)
        score["unknown"] = int((mask & ~ok).sum())
        score["required"] = (
            float(0.5 + 0.5 * (cost[ok] - common[ok]).sum() / total) if total else None
        )
        for name, action in sides.items():
            gain = action * contrast
            signed = common + gain
            policy = m.means(ok, gross=signed, net=signed - cost, advantage=gain)
            policy["weighted_accuracy"] = (
                float(0.5 + 0.5 * gain[ok].sum() / total) if total else None
            )
            score[name] = policy
        stats[key] = score
    return stats


def study(panel, *, sides=None):
    """Fit on the private 2020–26 panel, then compare saved out-of-year parent sides."""
    parents = panel.loc[panel.stage.eq(0)].sort_values(KEY, ignore_index=True)
    if parents.duplicated(KEY).any() or (parents.s != parents.trigger).any():
        raise ValueError("Expected one first decision at each parent clock")
    with threadpool_limits(limits=1):
        scored, audit = _forecast(parents)
        if sides is None:
            sides = _sides(scored)
        if not sides or any(
            np.shape(side) != (len(scored),) or not np.isin(side, (-1, 1)).all()
            for side in sides.values()
        ):
            raise ValueError("Unmatched forced sides")
        years = scored.year.to_numpy()
        cash = scored.x_clock_cash.to_numpy(bool)
        q = scored.quintile.to_numpy()
        scopes = {
            "all": np.ones(len(scored), bool),
            "recent": years >= 2025,
            "cash": cash,
            "outside": ~cash,
            **{str(y): years == y for y in np.unique(years)},
            **{f"q{k}": q == k for k in range(1, 6)},
            "q5_cash": (q == 5) & cash,
            "q5_outside": (q == 5) & ~cash,
        }
        months = Months(scored.date)
        return dict(
            audit=audit,
            draws=DRAWS,
            seed=SEED,
            calibration=_calibration(scored, months, scopes),
            normal=_direction(scored, months, scopes, sides, "n_"),
            both=_direction(scored, months, scopes, sides, "z_"),
        )


if __name__ == "__main__":
    dump(OUT / "magnitude.json", study(load(YEARS)))
