# Model 5 · One revision before validation

## The failed pilot

The 2021–23 development simulation took 371 trades and lost $691.37. The predicted gross benefit of choosing a direction averaged $4.64, while the realized directional component averaged $2.20. On the same entries the total directional benefit was $814.375, the common path component was −$125.625, and modeled costs were $1,380.12. Fractional cents occur in the paired decomposition only. Actual simulated cash uses whole cents. The first year had no trades. The second gained $293.96 and the third lost $985.33.

Two reviewers initially discussed separate cash and overnight calibrations. They reached opposing conclusions about which signals were stronger in cash hours. This exposed a population mismatch. In the original rule the weight of each training observation decreased with the total number of events in its half-hour. A breakout that continues smoothly may leave no further signals in that half-hour. Price that oscillates can generate many more. The later event count can tell us something about the return we are trying to predict.

On the earlier development rows the slope of actual versus predicted directional payoff, both expressed in units of stop risk, was about 1.35 with completed half-hour weighting and −0.11 when each resolved pair got one vote. The [diagnostic](../tools/m5_density.py) also separates earlier and later counts. Fitting used only already completed half-years, and no future counts were fed into the trade rule. The problem was which outcomes the fitted relationship represented. These were training and diagnostic weights. The cash losses remain valid simulations.

## The single change

Replace realized local event density throughout the three fits and forecast combination. Give each eligible confirmation half a unit of weight, split equally between its **eligible** time horizons even if a payoff later goes missing. On the regular grid give each cash timestamp one sixth of a unit and each other timestamp one half unit, also split by available horizons. This reflects 5- and 15-minute sampling. The weights preserve approximate penalty scales. Retain the same calendar-age discount, measured relative to the latest feature date in each training window. Keep the original signed payoff targets, exposure limits, threshold, fits, refit cadence, detector and exit rules. No time filters or cash-only version.

The revised combination is the single additional candidate. Evaluate it alongside the original rule. The prior decision record still determines the reference if no candidate qualifies. The original training weights cannot support any inference of live trading skill. Use unweighted outcomes and monthly resampling to assess portfolios.
