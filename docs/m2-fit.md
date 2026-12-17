# How Model 2 decides whether a setup is worth trading

Each forecast estimates the dollar payoff of one simulated attempt, including the chance that the entry is canceled. A [confirmed level interaction](m2-price.md) supplies the time, direction and chart inputs. The model can decline every setup on a day. The [research protocol](m2-protocol.md) describes the session limits and how to compare strategies.

## Which observations enter a fit

For forecast year Y, use resolved attempts from 2020 through December of Y−1. The date is the futures session date. Every setup is priced separately under the delayed execution rules, even when another simulated trade would have occupied that time. A cancellation contributes zero gross and zero cost. Unresolved paths cannot supply training labels. The portfolio replay separately accounts for gaps and unresolved positions.

One unit of risk, R, equals the dollar distance from the signal price to the planned stop, using USD 5 per point. Actual risk can exceed R through entry delay, gaps, stop latency or costs. For training, divide each simulated gross payoff by its own R. Weight each event by the reciprocal square root of its session's resolved event count. A day with 36 events therefore has twice the total weight of a day with nine. These counts are used only after sessions are complete.

Standardize each feature with the training sample's weighted mean and standard deviation. Use one in place of a standard deviation below 10⁻⁹. Clip the standardized value z to ±4. Ridge fits minimize weighted mean squared error plus a penalty on the sum of squared slopes. The intercept is unpenalized. All label clipping below applies only to estimation and calibration. The ledger retains actual simulated outcomes.

## Three fitted policies

| Policy | Forecast | Exit design |
| --- | --- | --- |
| Linear | Ridge regression on z, penalty 0.10 | Original structural stop, target and volatility-dependent time limit |
| Nonlinear blend | Linear forecast plus half a fitted correction for its residual | Same as linear |
| Follow or fade | Compare two independently priced directions at the same signal time | Wider stop, no target, up to 45 minutes |

The [first two policies](../quant/m2_fit.py) use the direction indicated by the formation and clip gross labels to ±4R. The nonlinear correction uses ridge with penalty 0.25 on absolute z and the product of z with each centered setup flag. These flags distinguish rejection, failed break and retest. The fit allows the slope of a feature to change at its historical mean and to vary by formation. For example, the effect of a strong candle body can differ between a rejection and a breakout retest.

### Why add the second direction

In 2022–23 development, neither initial model found an opportunity clearing the estimated cost hurdle. The rank-only comparisons lost money, with larger losses outside US cash hours. An adverse exit in one direction does not establish a profitable trade in the other direction. A shorter hold, a missed target or two stop-outs could produce very different returns.

The [paired replay](m2-pair.md) therefore simulates following and fading the original setup independently. Both retain the original feature orientation. Use the widened stop risk for both normalized outcomes. Exclude a pair from training if either path is unresolved. Clip each normalized label to ±8R for the longer uncapped horizon.

The [paired estimator](../quant/m2_twoside.py) splits the two payoffs F and B into a directional component D = (F − B) / 2 and a component common to both paths M = (F + B) / 2. Regress D on z and the product of z with the centered US cash-hours indicator, using penalty 0.10. Cash hours run from 09:30 through 15:59 Eastern. Estimate M separately for cash hours and the rest of the session, shrinking each mean toward the pooled mean with 100 events of prior weight. Weights are scaled to average one.

Follow if predicted D is nonnegative and fade otherwise. The raw selected forecast is the corresponding estimate of M plus the absolute value of predicted D. Calibrate against the realized payoff of the direction chosen **before** observing either outcome. The two simulated paths can exit at different times and both can lose money.

## What makes a forecast eligible

1. **Generate historical predictions.** Fit on 2020 for the 2021 calibration sample. For each subsequent completed calendar year, refit on all earlier years and score each event once. Recompute all training moments and any pattern or session averages within each fit. The annual model for Y uses these earlier predictions for calibration, then uses all years before Y for its final coefficients.
2. **Calibrate the payoff.** Let f and y be the raw historical forecast and realized normalized gross payoff. Center each on its weighted mean. With weights scaled to average one, the slope equals the weighted sum of products of the centered values plus 12.5, divided by the weighted sum of squared centered forecasts plus 25. Restrict the slope to [0, 1]. This shrinks the slope toward 0.5. Set the intercept so the calibrated mean matches the realized mean. The calibration sample helps estimate parameters and provides no independent performance test.
3. **Estimate net dollars.** Multiply calibrated gross R by the current planned risk in dollars. Subtract the weighted historical mean cost per attempt, including zero-cost cancellations. A realized filled trade pays the full modeled cost once. The model's cost estimate is used only for deciding whether to enter.
4. **Apply both gates.** The score called `rank` is expected net dollars divided by planned risk in dollars. Compute this score for earlier out-of-year forecasts using the year's frozen calibration and cost estimate. With N scheduled days from 2021 through Y−1, use the cutoff at the nearest integer to 2.5 × N highest scores, capped by the available count. Include ties. Days with no observations count in N. An event passes `ranked` if it reaches this threshold. It passes `eligible` only if it also has strictly positive expected net dollars. The prior cutoff sets no daily quota. Events arrive sequentially and never compete with future signals on the same day.

For example, an estimated gross of 0.10R at a USD 25 stop is USD 2.50. With USD 3.72 expected costs, the estimate is −USD 1.22 or −0.0488R. Even if that score clears the historical cutoff, the positive-net gate declines the trade.

### Activity comparisons

The rank-only control keeps the historical cutoff and removes the positive-net gate. Its activity can concentrate in volatile years because fixed costs consume a smaller share of wider risk budgets.

A separate paired-model diagnostic takes the absolute predicted D divided by its training root-mean-square prediction, floored at 0.02R. Estimate a historical cutoff for that strength within each of six groups. Cross cash and other hours with widened dollar risks of at most 15, over 15 through 30, and over 30. Apply the same desired selection fraction, 2.5 times scheduled calibration days divided by the number of prior calibration events, in each group. Fall back to pooled scores below 100 events. Require nonzero strength and include ties at the cutoff. This comparison omits the positive-net gate and helps measure the cost of more regular trading.

Select an activity comparison separately in 2024. Consider the three rank-only alternatives and the grouped activity diagnostic. Require both mean and median activity of at least one fill per scheduled day and no unresolved trades. Rank qualifying alternatives by the same equally weighted ordinary and stressed mean daily net used for the primary selection. If none qualifies, retain the grouped diagnostic and disclose the frequency shortfall. All comparisons retain the session controls. A selected activity comparison can still take trades with negative projected value. Its results cannot replace the primary policy after evaluation.

## Inspect an individual forecast

Both modules support plain JSON. Use `m2_fit` for linear and blend models or `m2_twoside` for the paired model. The individual score and explanation functions use only the Python standard library. The paired model expects the original chart features and widened risk. A negative directional forecast sets `fade` to true.

```python
from quant import m2_fit, m2_twoside


def inspect_event(model, features, risk):
    module = m2_twoside if model["variant"] == "two" else m2_fit
    return module.score(model, features, risk), module.explain(model, features, risk)
```

The baseline plus all feature contributions equals estimated gross dollars within floating-point precision. Subtract `cost` once to recover expected net. Each interaction is attributed to its input feature, conditional on the setup or session. For the paired model the baseline also contains the shared path estimate and directional intercept for the selected side. These are algebraic contributions to a forecast. They cannot establish which market participants caused a price move.

Run the numerical, chronology and portability checks from the project root after installing the research dependencies.

```sh
python -m unittest tests.test_m2_fit tests.test_m2_twoside
```
