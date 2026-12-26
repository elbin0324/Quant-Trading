# SPY event study

Does a reclaim, a directional push, its volume or a retest help predict the
next move after a level breach? `quant.sp_attribution.analyze(rows)` compares
six forecasts on the same events. This diagnostic measures prediction error.
The trading simulation separately measures attainable timing and costs.

## One clock for every event

Supply one row for each first breach of a prior regular-session high or low
or the first 30 minutes' high or low. Include failed setups. The minute
starting at 09:30 Eastern has index zero. Let `t` be the breach bar's start.
Freeze all predictors at the **close of bar t+8**. This gives every setup
the same opportunity to develop. Allow one complete minute for delay.
Measure the directional move from the open of t+10 to the open of t+13.
For a 10:00 breach, the last feature bar ends at 10:09 and the outcome
spans the 10:10 and 10:13 opens.

The caller supplies the directional return as
`10,000 × side × (open[t+13] / open[t+10] − 1)` in basis points (bp)
before costs. A low breach has side +1 and a high breach has side −1.
Every event has equal weight, including overlapping observations at different
levels. There is no simulated position limit in this diagnostic. The caller
must verify bar continuity, full sessions, causal features and the availability
of the outcome. A missing or nonfinite outcome on a supplied event fails
the analysis. Missing events cannot be detected from this table alone.

## Frozen comparisons

Pool both level families in a single regression at each step. The families
share slopes and have a regularized difference in intercepts. The models
accumulate features in the following order.

| Stage | Added predictors |
| --- | --- |
| Controls | Opening-range indicator, side, minute, squared distance in minutes from the session midpoint, trailing average range, signed approach momentum, penetration |
| Reclaim | Whether the price reclaimed the level |
| Push | Whether the directional push occurred |
| Volume | Volume rank at the first push and a high-volume indicator |
| Retest | Whether the push level was retested successfully |
| Volume × retest | Product of the high-volume and retest indicators |

The three control distances use basis points. Rank push volume against
earlier sessions at the same clock minute to control for intraday seasonality.
Use ranks from zero to one and supply zero when there was no push. The push
indicator distinguishes absence of a push from a low rank. The retest flag
should be measured for pushes at either volume level so the interaction
can distinguish the combined setup.

Fit the feature means, population standard deviations and regression
coefficients once using 2010–19. For a constant feature use a scale of one.
Minimize mean squared error plus 0.01 times the sum of squared standardized
slopes, with an unpenalized intercept. The equivalent scikit-learn Ridge
penalty is 0.01 times the training event count. Score 2020–22 for validation
and 2023–25 for the locked test. Neither period changes the coefficients,
features or penalty. Dates outside 2010–25 are excluded.

## Reading the results

Each row in `models` gives validation and test root mean squared error
(`validation_rmse`, `test_rmse`) in bp. Lower is better. The test statistic
`improvement` subtracts the model's mean squared error from the control
model's mean squared error in **bp²**. A positive number favors the added
features. `step_improvement` uses the immediately preceding model as the
reference, so it depends on the prespecified order. The corresponding
`interval` and `step_interval` give paired 95% percentile intervals.

For each comparison take the difference of squared errors on each event.
Aggregate sums and counts by month. Draw 12 independent starting months
uniformly from the 36 test months, with replacement, and take each start
and its next two months, wrapping December 2025 to January 2023. Divide
the resampled sum of differences by the resampled event count. All models
use the same 5,000 draws from NumPy's default generator with seed 37517.
Empty months stay on the calendar. A draw containing no events has no mean
and is omitted. The bootstrap metadata report active months and valid draws.

This preserves same-day dependence and short clusters across months. The
intervals condition on the fitted models and observed market history. They
are pointwise and do not correct for examining multiple comparisons. Sparse
months, regime shifts or dependence beyond the block length can weaken
their coverage. Predictive improvements alone establish neither causal
effects nor profitability after fees, spread and slippage.

Run the synthetic checks with `python -m unittest tests.test_sp_attribution`
after installing the project's `research` extra.
