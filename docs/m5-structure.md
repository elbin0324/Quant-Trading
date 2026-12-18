# Model 5 · When should the trade follow a level reaction?

The [level learner](../quant/m5_structure.py) compares the two [simulated trades](m5-exits.md) available at the same confirmed interaction. It asks how much gross value one side has over the other and how much the two sides tend to lose in common. The [decision rule](m5-plan.md) can decline both after costs.

Suppose three comparable upward reactions each have a $20 stop distance. In two cases the long earns $2 and the short loses $2. In one case the long loses $12 and the short earns $12. Following wins twice but accounts for only $4 of the $16 in absolute moves. In this synthetic example the mean long payoff is **−$2.67 gross**. Counting how often a side wins misses the economic difference.

## Separate direction from size

Write L and S for the paired gross dollars of a long and short. Define D = (L − S) / 2 and C = (L + S) / 2. Let R equal the planned stop distance in points times $5 and let u be +1 for an upward confirmation or −1 for a downward confirmation. The response Y = uD / R is positive when following the reaction beats fading it. Equal payoffs give Y = 0.

At signal state X, learn two quantities under the historical weights below.

```text
p = E[max(Y, 0) | X] / E[|Y| | X]
m = E[|Y| | X]
E[Y | X] = m × (2p − 1)
```

The share p measures how much of the absolute movement favors continuation. For the example above p = 0.25 and m = 16 / 60 before shrinkage. Fitting a logistic regression to the sign of Y with each row weighted by |Y| targets this share. A tie has zero weight in the sign fit. Every tie still enters the magnitude fit. If all observations tie, the fitted directional forecast is zero.

The magnitude regression uses a log link and quasi-Poisson loss for the continuous, nonnegative |Y|. Its predictors are the ratio of a volatility scale to the stop, five-minute realized volatility, recent volatility acceleration, the last five completed minutes’ range relative to the same clock period on earlier dates, cash session and first and last cash hour indicators, and a 30-minute indicator. The volatility scale is A × √(πM / 8) for the frozen minute range A and planned minutes M. These scale inputs can change how much a direction is worth.

## Information at confirmation

The [detector](m4-touch.md) supplies the [observed path and peer context](m4-context.md). Align prices to the confirmed side so a support break downward and a resistance break upward can share evidence. Acceptance is +1 for a break or retest and −1 for a rejection.

* **The level.** Use reaction type, sweep and failed break flags, level strength, and membership of a prior, opening, value-area or options reference. Crowding measures overlap with another zone or exponential proximity to the next major obstacle in units of the planned stop.
* **Earlier visits.** Count probes, measure the fraction returning through the incoming edge and rotate the last probe’s two-bar outcome from its original approach direction into the current confirmed direction. Those earlier visits concern the same prices. A moving reference could have been elsewhere.
* **The approach and response.** Compare speed, path efficiency, band dwell fraction, extension and compression. Measure disagreement between signed sampled activity and price efficiency on each leg. Compare activity per second before and after contact. Sampled activity cannot establish which traders initiated orders.
* **The prior trend.** Start with the trade-aligned 15-minute move in A. Subtract the approach from the initial mark to the near edge and the move from that edge to confirmation. This leaves the trend up to the start of the approach. Divide by the square root of the remaining minutes and apply a hyperbolic tangent. Use zero if fewer than 60 seconds remain.
* **The market.** Include the quality-screened opening half-hour move relative to its range, one-minute ES residuals against NQ and RTY, lagged five-minute NQ signed volume share and cash-session timing. The [panel](../quant/m5_panel.py) removes both returns anchored to the first overnight print.

Ten fixed products allow nonlinear effects. Acceptance interacts separately with the reference group, prior defense rate, incoming efficiency, incoming activity disagreement, compression, prior trend and opening move. Response efficiency interacts with crowding and with the earlier probe’s outcome. Response activity disagreement interacts with the change in activity rate. No feature search uses test outcomes.

## Fitting and replay

Use only training dates provided by the chronological caller. Require a filled, resolved gross payoff on both sides, with the same row index as the inputs. For the original fit each occupied half-hour starts with one vote divided equally over distinct decision times and then over available horizons at each time. Apply a 365-calendar-day half-life relative to the latest training date. The count of decisions in the full half-hour can depend on later price moves. Overlapping paths can still be dependent.

`fit(x, y, weights=...)` accepts a one-dimensional NumPy array of finite, strictly positive weights in training row order. These replace the entire base weighting scheme, including calendar decay, for preprocessing, both regressions and the common allowance. The sign regression still multiplies each supplied weight by |Y|. Omitting the argument reproduces the original fit.

Center each transformed predictor on its weighted training mean, divide by its weighted standard deviation floored at 0.2 and clip to ±3. When both horizons are available the directional fit has one shared block including an intercept. A second copy multiplied by −0.5 for 10 minutes or +0.5 for 30 minutes permits smaller horizon differences. With one training horizon use only the shared block.

For log odds z, minimize the sum of weighted logistic losses plus 400 × ‖β‖² / 2. For magnitude use μ = 0.75 × exp(z) with a separate coefficient vector. Minimize the weighted sum of μ − |Y| log μ plus 64 × ‖β‖² / 2. Both penalties include the intercept. These fixed choices shrink predictions toward equal directional shares and movement of 0.75 stop units. The model retains the full size of training gains and losses.

Without a stop the two sides exit together and C is zero. Different stop times can leave both sides losing or one side winning more than the other loses. Estimate a common allowance separately for each horizon using base weights w before sign weighting.

```text
Ĉ = min(0, Σ wC / (2500 + Σ w))
D̂ = u × R × m̂ × (2p̂ − 1)
```

The 2,500 additional half-hours at zero shrink the common estimate. Ĉ can reduce the forecast for both directions. A positive shared estimate cannot trigger an entry. The output columns are D̂ then Ĉ in gross USD, with positive D̂ favoring the **market long**. A long scores Ĉ + D̂ and a short Ĉ − D̂ before external calibration and round-trip expenses.

Run `python -m unittest tests.test_m5_structure` with the research dependencies. The [tests](../tests/test_m5_structure.py) cover payoff weighting, direction reversal, horizon pooling, common losses, calendar weights, prior trend reconstruction and single-row scoring after a JSON round trip.
