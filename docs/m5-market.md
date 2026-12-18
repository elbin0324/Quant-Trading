# Model 5 · Does market direction transfer to a level contact?

The [market learner](../quant/m5_market.py) trains at regular intervals throughout the ES session, including times when price is far from a level. It estimates whether a long or a short has the higher expected gross payoff. At trading time it scores **only confirmed reactions**, alongside the [level learner](m5-structure.md). This lets the [study](m5-plan.md) test whether evidence from the broader market transfers to the much smaller set of possible entries.

## One observation, two sides

Take the first ES observation within ten seconds at or after each five-minute boundary during 09:30–16:00 Eastern and each 15-minute boundary outside that interval. Use the **observed** time and mark throughout. The [panel builder](../quant/m5_panel.py) applies the calendar, roll and [feed checks](../quant/m5_quality.py) to this grid and the trading events.

For each available 10- or 30-minute horizon, [replay both directions](m5-exits.md) with the same delayed entry and stop distance. Keep a training pair only when both sides filled and resolved. Include forced gap exits. This estimates a payoff conditional on a resolved fill. The portfolio simulation accounts separately for cancellations and unresolved attempts.

Let L and S be gross dollars on the long and short and R be the initial stop distance in points multiplied by $5. The regression target is

```text
y = (L − S) / (2R)
```

For example, a hypothetical long earning $35 and short losing $25 on a five-point stop give R = $25 and y = 1.2. The pair's directional difference divided by two is $30, and the average of the two payoffs is $5. Stops can change the exit time on one side. The standalone market model fixes this common component at zero so a forecast of high volatility alone cannot trigger either side. It returns D = R × predicted y and C = 0. Calibration, combination and costs enter later.

## Information available at the decision

Ignore the first minute after 18:00 because an early mark can carry the previous close. Restart history on a scheduled pause, more than ten seconds between observations, a price jump over 0.5% or 180 seconds without a price change. Require 20 completed minute bars since the reset and an ES move in the last 30 seconds. A stale row gets no training weight and zero gross forecasts.

Use sampled ES true ranges over the latest 20 completed minutes. Discard the largest and smallest, average the other 18 and floor the result at 0.5 points. Call this A. On the training grid A determines stop width. At a confirmed reaction, the actual stop width still uses the detector's estimate frozen at contact. The decision-time A here is a separate normalization for market predictors.

The model uses 15 directional inputs. Each looks back from the decision, with positive ES returns indicating upward moves regardless of the reaction type.

| Input | Measurement |
| --- | --- |
| Five ES moves | Changes over 15, 60, 300, 900 and 3,600 seconds, divided by A times the square root of minutes elapsed on the chosen clock. |
| Four peer divergences | NQ and RTY percentage changes over 60 and 300 seconds minus the ES percentage change. Convert to points using the earlier ES mark and scale like an ES move. |
| Two activity measures | Volume increment times the sign of the ES change, summed and divided by total volume over 60 and 300 seconds. Multiply the shares by 4 and 6. These are sampled proxies for pressure. |
| One range position | ES location in its last 15 minutes, from −1 at the sampled low to +1 at the high. |
| Three longer moves | Change since 18:01, change since 09:30 and the completed 09:30–10:00 move. Scale by A times the square root of elapsed minutes with a one-minute floor. |

A lookback uses the latest sample at or before its reference time. Session and opening anchors use the first sample at or after the boundary, at most ten seconds late. A missing anchor, reset during a longer lookback, inactive peer, invalid volume or zero volume gives zero for the affected measurement. Clip the 15 directional inputs at ±2. The volatility input uses the square root of summed squared ES changes on a trailing five-second clock over five minutes, divided by A√5. Its base-two logarithm clipped at ±1 measures acceleration.

## Two regressions on earlier dates

The pilot uses `fit(x, y, weights=None)`. Each occupied half-hour gets one vote split equally across its resolved grid rows, including both horizons. Multiply by 2 raised to −age in days / 365, measured from the latest training date.

The revision supplies `weights=` as a vector with one positive finite value per row. It replaces the entire pilot weight, including age decay, in both regressions. This lets the caller allocate weight using the sampling interval and horizons available at that instant. Counting all later arrivals in a half-hour can distort the relationship between the forecast and the subsequent move. The [development diagnostic](../tools/m5_density.py) compares weights on fixed pilot event forecasts. Run `python -m tools.m5_density` with the research and archive dependencies and the 2021–23 pilot predictions. Overlapping paths can still be dependent.

1. **Estimate noise.** For a hold of M minutes and stop width P points, start with B = A²πM / (8P²), a diffusion approximation to the squared move in stop units. Regress min(y², 9) − B on clock indicators, log₂ A, acceleration and √B. Add the estimate to B and clip between 0.25 and 4. This second-moment estimate only sets regression weights. It gives no bound on possible losses.
2. **Estimate direction.** Divide the half-hour weights by the estimated noise. Regress the full y, preserving the size of gaps and tail outcomes. Include an intercept, the clock indicators, the 15 directional inputs and their products with both acceleration and a cash-hours indicator coded +1 during cash hours and −1 otherwise. Add a copy of all these columns multiplied by −⅓ for ten minutes or +⅓ for thirty minutes. The shared fit allows differences between horizons while shrinking those differences more strongly.

Clock indicators split at 02:00, 08:30, 09:30, 10:30, 15:00 and 16:00 Eastern. Both regressions minimize the weighted **sum** of squared errors plus a fixed penalty on the sum of squared coefficients. The penalties are 256 for noise and 1,024 for direction, including the intercept where present.

The clock sample differs from the trading sample. Contact with a level selects unusual price paths, the detector can use a different range estimate, and a sparse snapshot can miss a breach or obscure which index moved first. A transfer forecast may have little directional value. Earlier out-of-sample event forecasts determine how much weight the strategy retains.

Run `python -m unittest tests.test_m5_market` with the research dependencies for [synthetic checks](../tests/test_m5_market.py) of clock alignment, prefix-only features, historical pauses, flat feeds, paired fills, date weights, sign symmetry and scoring after JSON serialization.
