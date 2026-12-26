# Forecasting the payoff of a stopped SPY position

The research question is whether the tape, a map of historical levels, and broader volatility conditions together predict a move large enough to pay for a complete transaction. The model estimates **gross dollars per share** for two directions at the same clock. The account decides whether a proposed position is feasible. All calculations are offline.

## Decision clock and market state

At each five-minute boundary the latest completed bar has index `t` counted from zero at 09:30 New York time. The first decision at 09:45 uses bar 14. Fresh entries end at 15:30 using bar 359. Review clocks continue through 15:50. A normal simulated entry is the open of bar `t+2`, following one full embargo minute. A day with a gap can produce entries only before its first missing bar. At least 20 complete earlier full sessions within the last 40 available rows are required.

Each decision uses the following evidence.

* **Price and volume.** Returns across several horizons, move from the open, deviation from a volume-weighted average of minute closes, average slope, movement efficiency, candle body and closing location, same-clock volume, opening gap, and interactions with current activity. Candle direction weighted by volume is only a pressure proxy. A minute bar does not identify the aggressor.
* **Levels.** Nearby support and resistance, room to the next reference, prior responses and their strength, current rejection or break, time accepted beyond a level, pullback and retest. The model learns the signs of these associations on prior years. A level need not repel price.
* **Context.** Overnight move, daily trend, movement outside the ordinary same-clock band, premarket range when available, prior closes of volatility indices, and a third-Friday flag. Some volatility, activity and level effects interact. These features do not supply dealer inventory.
* **Scale.** Estimate each minute's typical absolute log move from the previous 40 full-session rows, rescale by the normal absolute moment, and smooth the historical intraday pattern. Use the projected next 30 minutes of that historical pattern with a multiplier based on the latest 30 minutes and session so far. Near the close, extrapolate only the available historical minutes. The frozen price distance `R` is 1.4 projected standard deviations with a floor of 10 basis points. R controls risk and normalization. It is an estimate, and the actual loss may exceed it.

The price model's gap feature compares with the last available full-session close. This can span an early close or a missing month. The external context uses the preceding scheduled close when available, including early closes. Neither series is adjusted for dividends. The independent source and missing-data checks matter because an outlying high or low can trigger a protective stop.

## What is fitted

For every eligible training state, simulate a long and a short from the same delayed open, each with the original stop and a maximum of 15, 45 or 90 minutes. Cap the final exit at 15:59. Use realized gross price change divided by R. An interruption before settlement leaves that training outcome missing. Require all six valid outcomes for fitting. Future completeness never controls the admission of a proposal in the funded account.

For horizon h let L and S be those signed gross returns in R. Fit the directional component `(L−S)/2` and the common component `(L+S)/2`. Either side can be stopped, so the common component can be meaningful. The objective is weighted squared error with ridge penalties. Clip training outcomes to ±4 R, give each prior trading day one total weight before applying a four-year half-life, normalize the weights to sum to one, and standardize each input from the training sample. Shrink the more complex groups more heavily. Common effects receive three times the directional penalties. The directional estimates are 65% horizon-specific and 35% pooled across horizons after scaling by the square root of duration. Realized account returns are never clipped.

The reference takes the larger raw 90-minute estimate if it exceeds a modeled round-trip charge. This charge uses the initial $30,000 account and $75 per-position allowance at the decision price. The sizing comparisons share those proposals. Actual quantity, entries, costs, account constraints and delayed settlement are computed separately. A rejected proposal does not require a replacement. The clock alone never creates a trade.

Training for scoring year Y uses dates through the preceding December. Prediction starts after the early training and calibration years. A comparison shrinks directional and common predictions separately using a slope fitted on earlier annual out-of-sample outcomes. The reference omits this extra shrinkage. It was selected on 2015–21 development comparisons.

## Reading probabilities and ranges

The fields `static90_*` describe the original 90-minute stopped outcome. The fields `static45_*` describe the 45-minute alternative. Earlier out-of-year forecasts form six score bins per side and time regime. Split the time regime where the 15:59 deadline first shortens the holding period. A sparse group falls back to its broader historical sample.

| Field | Meaning |
| --- | --- |
| `forecast` | Fitted gross dollars per share for the proposed direction |
| `cost_est` | Estimated round trip in dollars per share at the decision price |
| `expected_net` | Difference between these two estimates |
| `static90_mean` | Historical average in the matching score bin, rescaled to today's R |
| `static90_q10`, `static90_q50`, `static90_q90` | Empirical gross outcome quantiles in dollars per share |
| `static90_p_net` | Fraction exceeding the historical estimated round trip in that bin |
| `static90_p_loss` | Fraction with gross loss of at least 0.95 R |
| `static90_unconditional_p_net` | Earlier positive-net frequency for that side and close regime without score binning |

These are noisy frequencies from overlapping histories. The quantiles describe possible single-position outcomes. They do not measure uncertainty about the strategy's profitability. A change of stop, fill assumptions or holding deadline changes the outcome being forecast.

## Reproduction

From the parent package directory, prepare the private array files with the study's data pipeline. For example, the following Python code builds the initial development segment using the packaged namespace. Replace the two paths with their local copies.

```python
from pathlib import Path
from quant.m28 import execution, learning
from quant.m28.learning.audit import load

data, panel = load(Path("data/dev.npz"), Path("data/context.npz"))
orders, controls, models, scores = learning.run(
    panel, start=2015, end=2021, management="fixed", horizon=90, calibrated=False
)
book = execution.simulate(data, orders, controls=controls)
learning.save_models("annual.json", models)
models = learning.load_models("annual.json")
row = book.trades.iloc[0]
quote = learning.explain(panel, models, int(row.day), int(row.t))
```

The audit loader intentionally ends in 2021. A study spanning other years builds its panel with `learning.make_panel(data, zones, context)`. Use `labels=False` for scoring only and call `learning.predict(panel, models)` followed by `learning.apply(panel, predictions, management="fixed", calibrated=False)`. The result is a list of hypothetical proposals before any account decision. A quote explains one such comparison, including the intercept and each standardized feature's contribution in dollars per share.

To prepare an independent next-year snapshot, pass only the available historical years to `learning.fit_next(panel)` and save its one-year mapping. The caller must document the final training date and any incompleteness of that year. Fitting does not require a future bar. No live connection or order route is provided.

## Audits

Run the modules below with the same three arguments, in order, the path to `dev.npz`, the path to `context.npz` and a destination directory. Set `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, and `MKL_NUM_THREADS=1` for deterministic local checks.

| Module | Checks |
| --- | --- |
| `quant.m28.learning.audit` | Refitted information subsets, side controls, execution costs, management |
| `quant.m28.learning.review_audit` | Deadlines, matched and funded exits, delayed single reviews |
| `quant.m28.learning.sensitivity` | Drop one chronological block of fitting years per fold |
| `quant.m28.learning.verify` | JSON round-trip, label-free scoring, prior-only fit, future mutations and truncated replay |

Review models are experimental comparisons. The 45-minute review decides whether to keep the original stop through minute 90. The 90-minute review can extend the deadline to minute 180. Each learns the gross difference between waiting and selling with the usual delay, conditioned on an open position and evidence available at the review. The stress replay rebuilds entry and path inputs at the later fill. A review flag is consulted only after the indicated clock. Compare matched entry outcomes with the funded account, because earlier or later exits change which opportunities can be taken next.
