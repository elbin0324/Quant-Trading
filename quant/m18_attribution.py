"""Same-side limit order vs immediate entry under four compatible fill assignments."""

import numpy as np
import pandas as pd

# Per completed round trip in cents. Each scenario reprices both alternatives.
CHARGES = {"primary": (372, 247), "fee": (122, 122), "stress": (622, 372)}
IDLE = ("outside", "tie", "crossed")
MISSING = ("prior_gap", "open_gap", "window_gap", "exit_gap")
DRAWS = 5000
SEED = 4017


def _validate(df):
    if (
        df.empty
        or df.duplicated(["date", "s"]).any()
        or df.date.isna().any()
        or not df.status.isin(["ok", *IDLE, *MISSING]).all()
    ):
        raise ValueError("Invalid or duplicate decisions")
    x = df.loc[df.status.eq("ok")]
    prices = x[["open", "real_limit", "exit"]]
    if (
        not x.side.isin([-1, 1]).all()
        or not x.real_limit.eq(x.level).all()
        or not (prices.gt(0) & prices.mod(0.25).eq(0)).all().all()
        or (x.side * (x.open - x.real_limit) <= 0.5).any()
        or not x.market_gross.eq(5 * x.side * (x.exit - x.open)).all()
        or not x.real_gross.eq(5 * x.side * (x.exit - x.real_limit)).all()
        or not x[["real_now", "real_delay"]].isin(["must", "may", "none"]).all().all()
        or (x.real_now.ne("must") & x.real_now.ne(x.real_delay)).any()
        or (x.real_now.eq("must") & x.real_delay.eq("none")).any()
    ):
        raise ValueError("Check side, fill status or common settlement")


def _days(df, activation, case, dates):
    """One column per cash component and one row per date. All amounts in cents."""
    x = df.loc[df.status.eq("ok")]
    market_fee, passive_fee = CHARGES[case]
    market = (100 * x.market_gross).astype(int) - market_fee
    passive = (100 * x.real_gross).astype(int) - passive_fee
    improvement = (500 * x.side * (x.open - x.real_limit)).astype(int)
    status = x["real_" + activation]
    must, may = status.eq("must"), status.eq("may")
    choices = {
        "must": must,
        "all": must | may,
        "lower": must | (may & passive.lt(0)),
        "upper": must | (may & passive.gt(0)),
    }
    result = {}
    for name, fill in choices.items():
        # The same feasible fill assignment applies to every component.
        cash = pd.DataFrame(
            dict(
                fills=fill.astype(int),
                market_net=market,
                price_improvement=improvement.where(fill, 0),
                cost_saving=fill.astype(int) * (market_fee - passive_fee),
                miss_effect=-market.where(~fill, 0),
                passive_net=passive.where(fill, 0),
            )
        )
        cash["delta"] = cash.passive_net - cash.market_net
        if not cash.delta.eq(cash.price_improvement + cash.cost_saving + cash.miss_effect).all():
            raise ArithmeticError("Liquidity attribution mismatch")
        result[name] = cash.groupby(x.date).sum().reindex(dates, fill_value=0)
    return result


def _totals(rows):
    return {
        key: int(value) if key == "fills" else int(value) / 100 for key, value in rows.sum().items()
    }


def _blocks(dates):
    """Whole-date resampling preserves contemporaneous outcomes and idle decisions."""
    n = len(dates)
    sample = np.random.default_rng(SEED).integers(n, size=(DRAWS, n))
    ids = sample + np.arange(DRAWS)[:, None] * n
    return np.bincount(ids.ravel(), minlength=n * DRAWS).reshape(DRAWS, n).astype(float)


def _uncertainty(cash, known, blocks):
    size = blocks @ known
    valid = size > 0
    totals = {}
    for name, rows in cash.items():
        for field in ("passive_net", "delta"):
            totals[name + "_" + field] = blocks @ rows[field].to_numpy(float)
    # Under no preferential selection of positive optional dollars, the
    # best total is the larger of all touches and mandatory fills only.
    for field in ("passive_net", "delta"):
        totals["neutral_" + field] = np.maximum(totals["all_" + field], totals["must_" + field])
    totals["market_net"] = blocks @ cash["must"].market_net.to_numpy(float)
    return dict(
        draws_with_support=int(valid.sum()),
        per_known_ci={
            key: np.quantile(value[valid] / (100 * size[valid]), [0.025, 0.975]).tolist()
            if valid.any()
            else None
            for key, value in totals.items()
        },
    )


def _calendar(cash, known):
    out = {}
    dates = cash["must"].index
    quarters = pd.to_datetime(dates).to_period("Q").astype(str)
    for group in quarters.unique():
        mask = quarters == group
        out[group] = dict(
            known=int(known[mask].sum()),
            **{name: _totals(rows.loc[mask]) for name, rows in cash.items()},
        )
    omitted = {}
    months = dates.str[:7]
    if len(months.unique()) > 1:
        for name, rows in cash.items():
            subtotal = rows.groupby(months).sum()
            remaining = rows.sum() - subtotal
            omitted[name] = {
                field: [int(remaining[field].min()) / 100, int(remaining[field].max()) / 100]
                for field in ("market_net", "passive_net", "delta")
            }
    return dict(quarters=out, without_month=omitted)


def evaluate(df):
    _validate(df)
    dates = pd.Index(sorted(df.date.unique()), name="date")
    known = (~df.status.isin(MISSING)).groupby(df.date).sum().reindex(dates).to_numpy(int)
    coverage = dict(
        days=len(dates),
        scheduled=len(df),
        known=int(known.sum()),
        unsupported=int(len(df) - known.sum()),
        eligible=int(df.status.eq("ok").sum()),
        status=df.status.value_counts().to_dict(),
    )
    blocks = _blocks(dates)
    results = {}
    for activation in ("now", "delay"):
        cases = results[activation] = {}
        for case, (market, passive) in CHARGES.items():
            cash = _days(df, activation, case, dates)
            row = cases[case] = dict(
                market_fee=market / 100,
                passive_fee=passive / 100,
                **{name: _totals(rows) for name, rows in cash.items()},
                **_uncertainty(cash, known, blocks),
            )
            if case == "primary":
                row.update(_calendar(cash, known))
    return dict(seed=SEED, draws=DRAWS, coverage=coverage, results=results)
