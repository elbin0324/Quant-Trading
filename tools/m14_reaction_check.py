"""Follow every observed reaction, then measure the effect of selective approvals."""

import numpy as np

from quant.m2_sim import COST, USD
from tools.m13_challenge import DRAWS, ID, PATH, SCENARIOS, SEED, Months, _forecast
from tools.m14_challenge import _selection, periods


def _period(a, days):
    months = Months(days, a.date)
    known = a.net.notna().to_numpy()
    actual = a.gross.to_numpy() / (USD * a.pts.to_numpy())
    model = (a.reaction_r.to_numpy() - actual) ** 2

    def sample(mask):
        return dict(
            n=int(mask.sum()),
            unresolved=int((mask & ~known).sum()),
            canceled=int((mask & a.reason.eq("cancel")).sum()),
            forecast=_forecast(a, months, mask),
            signed_mse=months.means(
                mask & known, model=model, zero=actual**2, vs_zero=model - actual**2
            ),
        )

    return dict(
        all=sample(np.ones(len(a), bool)),
        active=sample(a.active.to_numpy()),
        selection=_selection(a, months),
    )


def check(offers, forecast, days):
    """Measure overlapping proposals before cash and position constraints."""
    calendars = periods(offers, days)
    fields = [*ID, "pts", "rule", *(p + k for p, _ in SCENARIOS.values() for k in PATH)]
    a = offers[fields].merge(
        forecast[[*ID, "reaction_r", "side"]], how="left", on=ID, validate="1:1"
    )
    a["predicted"] = a.reaction_r * (USD * a.pts) - COST
    a["active"] = a.predicted > 1e-12
    if (
        len(a) != len(forecast)
        or not np.isfinite(a.predicted).all()
        or not a.pts.between(8, 20).all()
        or (a.pts % 0.25).any()
        or not a.rule.isin([-1, 1]).all()
        or not np.array_equal(a.side, np.where(a.active, a.rule, 0))
    ):
        raise ValueError("Expected one forecast and a valid reaction decision per opportunity")
    a["best_side"] = a.rule
    a["stop_band"] = np.searchsorted([10, 15], a.pts)
    a["cash"] = a.trigger.between(55_800, 79_200, inclusive="left")
    result = dict(draws=DRAWS, seed=SEED)
    for scenario, (prefix, fee) in SCENARIOS.items():
        for k in ("net", "gross", "reason"):
            a[k] = np.where(a.rule == 1, a[prefix + "long_" + k], a[prefix + "short_" + k])
        cancel = a.reason.eq("cancel")
        if (
            not a.reason.isin(["time", "stop", "gap", "cancel", "unresolved"]).all()
            or not a.reason.eq("unresolved").equals(a.gross.isna())
            or (cancel & a.gross.ne(0)).any()
            or not np.allclose(a.net, a.gross - fee * ~cancel, rtol=0, atol=1e-8, equal_nan=True)
        ):
            raise ValueError("Inconsistent protected reaction path or costs")
        result[scenario] = {
            name: _period(a.loc[a.date.isin(calendar)], calendar)
            for name, calendar in calendars.items()
        }
    return result
