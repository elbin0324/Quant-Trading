# Model 3 · Can a setup pay for both fills?

At one instant, two exits on the same signal can imply quite different returns. The [estimator](../quant/m3_fit.py) scores each available action using only the current setup and its planned exposure. It compares **expected net dollars per dollar of planned risk** across actions at that instant. A separate check lets the system stay flat.

For example, suppose all orders fill and the estimated gross return is 0.18 times risk for a $10 plan and 0.14 times risk for a $30 plan. The plans would earn $1.80 and $4.20 before costs. After the assumed $3.72 round trip, their forecasts are −$1.92 and +$0.48. Only the second plan could pass the positive-profit check. It would also have to clear the historical threshold. This example uses invented forecasts.

## What the model learns

The response for an action is the gross USD payoff from its own [delayed execution and exit](m3-exits.md), divided by R. Here **R is the USD distance from the signal price to the planned stop** for one MES contract. Price can move during the delay, so the realized loss can exceed R. Estimation and calibration clip this ratio to ±5. Portfolio ledgers retain the full result.

- Keep valid actions even if a different position would have blocked the order. Canceled entries have zero gross profit and zero cost. Exclude unresolved outcomes from training. The portfolio still has to account for any selected unresolved trade.
- Give each of a day's N distinct decision times weight 1/√N. At a time with K actions, divide that weight equally among them for training. Thus a second exit choice adds information about the path without doubling that moment's weight. A session with 100 decision times carries twice the total weight of a session with 25. These counts are known only after each training session ends.
- Fit all families and exits together. The features distinguish the trade idea, side, plan and geometry, market context, and earlier visits. Each fit uses only the training window for feature statistics. The model receives no post-entry excursion, realized holding period or outcome as an input.

## Linear and nonlinear estimates

Standardize each feature using its weighted mean and population standard deviation. Replace a deviation below 10⁻⁹ by one. Clip standardized values at ±4. Fit two weighted ridge regressions with unpenalized intercepts, each minimizing mean squared error plus 0.2 times the squared length of the slope vector.

1. The first estimates gross return in units of R.
2. The second estimates whether the order fills, using a binary outcome. Clip its forecast to [0, 1]. Call this estimate p. Its only purpose is to approximate expected cost per attempt. The ledger charges the full round trip on every completed trade.

The nonlinear model also fits a histogram gradient booster to the first regression's residuals. Shallow trees can learn conditions such as a fast approach behaving differently after several failed tests. Use the original finite feature values and the same training weights rescaled to mean one. Add the booster prediction to the first regression's output to obtain raw gross forecast f.

| Fixed setting | Value |
| --- | --- |
| Loss, iterations and learning rate | Squared error, 32 trees, 0.075 |
| Tree limits | Depth 3, at most 7 leaves, 32 bins per predictor |
| Minimum observations per leaf | Larger of 64 and the number of training rows divided by 200, rounded down |
| L2 regularization and seed | 128 and 3107, early stopping off |

All variants use the same candidate stream and refit their own forecasts and calibration.

| Variant | Predictors and estimator |
| --- | --- |
| `full` | All inputs, ridge plus residual trees |
| `linear` | All inputs, ridge alone |
| `no_memory` | Drop all `mem_` features, retain residual trees |
| `count_only` | Keep `mem_count` as the only `mem_` feature, retain residual trees |
| `no_context` | Drop `vol_`, `opt_`, `mem_vol_` and `mem_opt_` features, retain residual trees |
| `no_walls` | Drop `opt_` and `mem_opt_` features, retain residual trees |

The exclusions test the incremental predictive value of those inputs on a shared set of opportunities. Information used to construct zones, triggers or exits can still affect every variant. Comparisons cannot isolate the effect of removing such information from the whole system.

## Which forecasts count for calibration?

Start with January through June 2020 as the initial training window. At the beginning of each calendar quarter, train on all resolved actions from **strictly earlier session dates**. Score the next quarter with those parameters fixed. Begin the portfolio comparisons in January 2021 after two quarters of earlier forecasts. The dates follow the futures session ending date, including for evening signals.

At each earlier timestamp, select one action by maximum estimated net return per R using that quarter's existing calibration. Break ties in input order. For the first calibration quarter use raw f with intercept zero and slope one. Keep the selected observation even if its forecast is negative or a portfolio rule would have blocked the trade. Its simulated outcome can enter calibration only after the quarter ends. This trains on the results of choosing between simultaneous plans without letting an observed payoff choose its own plan.

For the next quarter, combine all earlier selected forecasts f and their actual gross returns y in R. Use the decision-time weights above, rescaled to average one. Let F and Y be the weighted means. Fit a slope b and intercept a as follows.

```text
b = clip(Σ w(f − F)(y − Y) / (25 + Σ w(f − F)²), 0, 1)
a = Y − bF
```

The extra 25 in the denominator shrinks the slope toward zero. If past forecasts did not order outcomes usefully, the calibrated gross ratio can become a constant. In that case the net ranking can still favor larger exposures because a fixed dollar charge consumes less of their risk budget. A high rank alone says little about profitability.

## What qualifies for entry?

Estimated gross dollars are R × (a + bf). Estimated cost is $3.72 × p. Subtract cost and divide by R to get the rank. The primary rule requires a rank at or above the historical cutoff **and strictly positive estimated net dollars**. The separate activity comparison drops the profitability check. In either case order timing, open positions and daily controls still apply.

To estimate the cutoff, express all earlier out-of-quarter raw forecasts on the new calibration scale and retain the highest rank at each timestamp. Search observed ranks for a cutoff yielding close to 2.25 signals per scheduled calibration day, including idle days. For this estimate alone accept the first qualifying signal, require at least 300 seconds between accepted signals and cap them at three per day. Include ties at the cutoff. This proxy uses signal times. Actual cooldown starts after exit. Delays, time in the market, portfolio limits and distribution changes can all shift the realized pace. The decision at any instant never ranks against later signals that day.

## Check one forecast

The portable model contains numeric parameters and tree nodes in plain JSON. The single-action functions use the Python standard library. The example assumes a decoded model and a candidate from the corresponding quarter.

```python
from quant import m3_fit

decision = m3_fit.score(model, row["x"], row["risk"])
why = m3_fit.explain(model, row["x"], row["risk"])
estimated_net = why["baseline"] + sum(why["contributions"].values()) - why["cost"]
assert abs(estimated_net - decision["net"]) < 1e-8
```

The gross baseline includes the fitted intercepts and each tree's mean prediction using training counts. Each split attributes the change in that mean along the chosen branch to the split feature. Add these changes to the corresponding ridge terms, apply calibration and convert to dollars. The decomposition explains the calculation. It depends on the learned split order and cannot identify the cause of a market move.

Run `python -m unittest tests.test_m3_fit` with the research dependencies. The [synthetic checks](../tests/test_m3_fit.py) exercise chronological isolation, simultaneous alternatives, cancellations, spacing, feature exclusions, JSON prediction parity and the exported trees against scikit-learn.
