"""Reproduce annual scores without labels and test the time boundaries."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from .. import structure
from ..execution import simulate
from . import (
    apply,
    diagnostics,
    explain,
    fit_next,
    fit_predict,
    load_models,
    make_panel,
    predict,
    review,
    save_models,
)
from .audit import END, START, load


def _panel(data, context, labels):
    levels = {k: data[k] for k in structure.LEVELS}
    z = structure.build(data["dates"], data["bars"], data["valid"], levels=levels)
    return make_panel(data, z, context, labels=labels)


def _slice(source, n):
    return {key: value[:n].copy() for key, value in source.items()}


def _prefix(data, context, day, t, *, after=0):
    """Keep 50 earlier sessions and rewrite all same-day prices after a decision."""
    first = max(day - 50, 0)
    history = {key: val[first : day + 1].copy() for key, val in data.items()}
    ctx = {key: val[first : day + 1].copy() for key, val in context.items()}
    # Test with a younger 50-session tape, an abrupt interruption, and
    # adversarial future prices and context. Never edit original inputs.
    start = t + after + 1
    last_close = history["bars"][-1, start - 1, 3]
    history["bars"][-1, start:, :4] = 1.25 * last_close
    history["bars"][-1, start:, 4] = 0.0
    history["valid"][-1, start:] = False
    for value in ctx.values():
        value[-1, start:] = 3.0
    return history, _panel(history, ctx, False)


def _equal(old, new):
    np.testing.assert_allclose(old, new, atol=2e-11, rtol=2e-11, equal_nan=True)


def funded_diagnostics(proposals, trades):
    """Reference 90-minute outcome distribution scored on actual funded positions."""
    q = proposals.iloc[trades.order_id]
    gross = (trades.gross / trades.qty).to_numpy()
    event = (trades.net > 0.0).to_numpy()
    p = q.static90_p_net.to_numpy()
    loss = (gross / trades.risk.to_numpy()) <= -0.95
    coverage = (gross >= q.static90_q10.to_numpy()) & (gross <= q.static90_q90.to_numpy())
    unconditional = q.static90_unconditional_p_net.to_numpy()
    return dict(
        count=len(q),
        mean_predicted_p_net=float(p.mean()),
        observed_positive=float(event.mean()),
        brier=float(np.mean((p - event) ** 2)),
        brier_baseline=float(np.mean((unconditional - event) ** 2)),
        predicted_near_stop=float(q.static90_p_loss.mean()),
        observed_near_stop=float(loss.mean()),
        empirical_80=float(coverage.mean()),
        mean_predicted_R=float((q.forecast / q.risk).mean()),
        mean_realized_R=float((gross / q.risk.to_numpy()).mean()),
    )


def check(data, context, panel, directory):
    predictions, models = fit_predict(panel, start=START, end=END)
    orders, _ = apply(panel, predictions, "fixed", calibrated=False)
    results = simulate(data, orders)
    save_models(directory / "annual.json", models)
    unlabelled = replace(panel, y=None)
    restored = load_models(directory / "annual.json")
    rescored = predict(unlabelled, restored)
    for key in ("raw", "gross"):
        np.testing.assert_array_equal(getattr(predictions, key), getattr(rescored, key))
    for key in ("distribution", "distribution90"):
        for field, value in getattr(predictions, key).items():
            np.testing.assert_array_equal(value, getattr(rescored, key)[field])
    rebuilt, _ = apply(unlabelled, rescored, "fixed", calibrated=False)
    pd.testing.assert_frame_equal(orders, rebuilt, check_exact=True)
    del rescored, rebuilt

    # Independently rerun the next-year model without ever provisioning
    # the final scoring year. Require byte-equivalent numerical parameters.
    n = int(np.searchsorted(data["dates"], END * 10000))
    prior = _panel(_slice(data, n), _slice(context, n), True)
    single = fit_next(prior, year=END)
    if single[str(END)] != models[str(END)]:
        raise AssertionError("Prior-only fit does not reproduce the annual parameters")
    del prior

    # Select a deterministic pair of actual trades with both review clocks.
    supported = results.trades.loc[(results.trades.t <= 239) & (results.trades.reason == "timeout")]
    examples = supported.iloc[[0, -1]]
    observations = []
    for order in examples.itertuples():
        d, t = order.day, order.t
        _, shortened = _prefix(data, context, d, t)
        k = np.searchsorted(panel.times, t)
        for key, values in panel.features.items():
            _equal(values[d, : k + 1], shortened.features[key][-1, : k + 1])
        _equal(panel.risk[d, : k + 1], shortened.risk[-1, : k + 1])
        _equal(panel.valid[d, : k + 1], shortened.valid[-1, : k + 1])
        year = str(int(panel.dates[d]) // 10000)
        scores = predict(shortened, {year: restored[year]})
        _equal(scores.raw[-1, : k + 1], predictions.raw[d, : k + 1])
        single_decision = explain(shortened, restored, len(shortened.dates) - 1, t)
        if order.side != single_decision["proposal"]:
            raise AssertionError("The single-state replay changed the direction")
        _equal(single_decision["gross"], orders.iloc[order.order_id].forecast)
        _equal(
            single_decision["gross"],
            single_decision["intercept"]
            + sum(x["contribution"] for x in single_decision["attribution"]),
        )
        observations.append(single_decision)

    for after in (45, 90):
        train = review.states(data, panel, after=after)
        models2 = review.fit_reviews(panel, train, first=START, last=END)
        save_models(directory / f"review{after}.json", models2)
        for delay in (2, 3):
            states = review.states(data, unlabelled, after=after, delay=delay, labels=False)
            reference = review.decisions(panel, states, models2)
            for order in examples.itertuples():
                d, t = order.day, order.t
                recent_data, short = _prefix(data, context, d, t, after=after)
                truncated = review.states(
                    recent_data, short, after=after, delay=delay, labels=False
                )
                year = str(int(panel.dates[d]) // 10000)
                check = review.decisions(short, truncated, {year: models2[year]})
                k = np.searchsorted(panel.times, t)
                _equal(reference[d, : k + 1], check[-1, : k + 1])
            del states
        del train
    stats = {
        "verifications": [
            "saved JSON round trip",
            "label-free proposals",
            "prior-only annual fit",
            "50-session truncated decision",
            "future mutation",
            "position review clocks",
        ],
        "decisions": observations,
        "funded": funded_diagnostics(orders, results.trades),
        "overlapping": diagnostics(panel, predictions, calibrated=False),
    }
    (directory / "verification.json").write_text(json.dumps(stats, allow_nan=False, indent=2))
    return stats["funded"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("data", "context", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    data, panel = load(args.data, args.context)
    with np.load(args.context, allow_pickle=False) as f:
        context = {k: f[k][: len(panel.dates)] for k in f.files}
    print(check(data, context, panel, args.out))


if __name__ == "__main__":
    main()
