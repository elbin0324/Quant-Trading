# Model 9 · How the position manager chooses an action

**Hold unless both estimators favor a change and their average projected improvement exceeds $1.25 per contract.** One MES tick is 0.25 point at $5 a point. The margin is a fixed allowance for noisy estimates. It does not add a trading fee to the ledger.

The [dynamic study](m9-dynamic.md) applies the same [learning procedure](../quant/m9_adapt.py) twice. These are separate fits on different observations. Both start with Model 8's actual entry direction. Neither changes the entry or chooses a new side.

| Action key | When the price first touches the partial target | When the first sale actually fills |
| --- | --- | --- |
| `hold` | Keep both runners | Leave the second leg's original stop in place |
| `lock` | Take one off and keep the original stop on the second | Raise protection to cover round-trip costs |
| `close` | Take both off | Send a market order to exit the remaining leg |
| `trail` | Take one off and consult the fill model if eligible | Trail the favorable extreme from the fill with a floor for costs |

The [execution code](../quant/m9_runner.py) honors the original stop, outstanding orders, session deadlines and delayed fills. An instruction can fill at a loss even after the target was observed. The [state](../quant/m9_state.py) uses only the observed prefix through the respective decision. It includes the setup, forecast side and strength, time in the position, path extremes, recent price changes and peer movements. The pressure measure uses signs of price changes. The tape lacks validated traded volume.

## What is the model learning?

For the fill decision, compare gross dollars on the remaining MES. The first contract has already exited on the same terms under all four alternatives. For the earlier touch decision, compare total gross on both MES divided by two. Form each training response by subtracting the gross of `hold` from the gross of one alternative on **that same observation**. Fees cancel in these paired differences because all actions close the same number of contracts. The [account](m9-dynamic.md) still charges each round trip.

The economic starting point is zero expected advantage for every change. If prices had no predictable drift and execution costs were the same, changing a bounded exit time alone would provide no expected gain. Both models pull estimates toward zero. All known outcomes retain their full size, including losses beyond the stop. These comparisons estimate differences between simulated actions under the same tape and execution assumptions. They cannot measure market impact or the value of another entry freed up by an earlier exit.

## How a training year is built

1. Fit the fill decisions first. For each year use complete ordinary observations from 2021 through the previous December. Start 2021 with `hold`. Also hold whenever fewer than six distinct prior months have complete observations. Keep the fit fixed for the year.
2. For each historical touch, construct the adaptive split payoff using the fill choice made with that fill year's earlier history. Never relabel an earlier adaptive split using a model fitted on its own year. The touch model then follows the same expanding annual schedule.
3. If any action is unresolved, exclude that observation from every training response. Still forecast it when it occurs. Mark **all four** payoffs missing for stress observations. Stress states receive the same fitted models as ordinary states, even when the execution delay changes the observed path.
4. Include all eligible hypothetical decisions in training. If a session has n complete observations at that decision stage, give each weight 1/n. This gives each session one unit of weight and reduces the influence of days with many overlapping paths. The number of observations on a test day has no effect on its forecasts.

## Two estimates of the same dollar advantage

**Ridge regression** fits the three differences jointly. Use the training weights to standardize each predictor, substitute divisor one for a standard deviation below 10⁻⁸, clip to ±4 and center again. Solve weighted least squares with a penalty on each slope equal to half the total session weight. Add a prior of 30 sessions with zero average advantage to the intercept.

**Regression trees** let the advantage depend on combinations of observations. For each annual fit reset the random seed to 9049. Build 96 trees on the original predictors. For each tree randomly assign half the distinct months, rounded down, to finding splits. Keep whole months together. Use squared error across the three responses, at most three levels of splits, up to eight randomly considered predictors per split and at least 20 observations and 5% of the discovery weight in each leaf.

Discard the tree's fitted means. Use only the remaining months to estimate the three advantages in each leaf. Divide each weighted sum by the leaf's estimation weight plus ten session units. An empty estimation leaf contributes zero. Average over all trees. Months can serve different roles across trees.

## Decision and verification

`fit_predict(X, Y, dates)` preserves row order and index. Supply finite decision-time features in X and four gross payoffs per contract in Y. The dates are session strings in `YYYY-MM-DD` format. A caller can append stress rows without reordering the panel. Calendar years determine eligibility for training.

* `train_n` counts complete earlier observations. `score_hold` is zero. Each other score is the arithmetic mean of the two estimates, in dollars per contract relative to holding.
* `choice` is the highest scoring alternative with both estimates positive and a mean **strictly above** one tick. Break eligible ties in the order `lock`, `close`, `trail`. If none qualify, hold. A large score alone can fail the agreement check.
* The two estimators share an observation set. Agreement is a safeguard against model sensitivity and gives no formal confidence guarantee. The study reuses historical dates and remains exploratory.

Run `python -m unittest tests.test_m9_adapt` with the research dependencies. The synthetic checks exercise the training clock, missing outcomes, stress isolation, day weights, separate split and estimation samples, and the agreement rule.
