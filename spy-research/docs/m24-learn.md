# V24 · Keep the runner or close at the one-minute review?

The [registered experiment](m24-plan.md) commits outward on the first qualifying sweep. A later response cannot cancel the entry. The [path engine](../quant/m24_paths.py) identifies the first eligible review from 60 through 69 seconds after the sweep. It requires an existing position, continuous observations and no binding runner exit through that mark. If no review occurs, the original instructions stand.

## Review decision

The [learner](../quant/m24_learn.py) estimates the dollar advantage of keeping the runner over sending a delayed closing instruction at that review. Both alternatives use the actual entry. Keeping the runner preserves its original stop, peak, target and time limit. Sending the closing instruction pays the full exit delay. The paths incur the same round-trip charge, so the difference in gross also equals the difference in net. Each simulated position still pays its fees.

The annual ridge fit uses earlier ordinary six-second reviews with both outcomes priced. The [same standardization and penalty as V23](m23-learn.md) apply to 14 fields. These describe the range, signed sweep and review locations, time since the actual fill, entry slippage, favorable and adverse moves, giveback, stop activation, efficiency and recent movement. The features stop at the review. An unresolved side removes the pair from training. The forecast remains available on later reviews regardless of their eventual settlement.

Each delay gets its own observed prefix and the same earlier-year coefficients. A forecast at or below zero sends a closing instruction. A positive forecast retains exposure. A missing forecast leaves existing instructions in force. The multiple-contract simulation applies that instruction only to units still available for management.

## Elapsed time requires special care

Moving the fill later shortens the interval from fill to a review scheduled from the original sweep. Across all six annual fits that interval ranged from **51 to 56 seconds** in the training observations. All 3,385 eligible stress reviews fell below the corresponding training minimum. Their average interval was 48.09 seconds, or 19.66 training standard deviations below the annual mean on average. The six-second simulation averaged 54.09 seconds and had no observations outside the training range for this input.

The standardized time contribution alone added an average $9.44 to the stress continuation forecasts in 2021 and subtracted $5.05 in 2023. The model retained all 567 eligible stress positions in the first year and called for closing all 590 in the latter. This stress result combines slower execution and extrapolation beyond the data used to fit the model.

## Sensitivity after observing the results

The [support check](../quant/m24_learn.py) measures each feature against its annual training minimum and maximum. It then **refits all annual coefficients after removing only time since fill**. The same 3,745 decision clocks are evaluated at each delay. These potential positions can overlap. They include positions that never reached the review, for which the unchanged outcome counts. The check leaves the registered orders and funded accounts untouched.

| Delay | Actionable reviews | Changed decisions after refitting | Registered net per opportunity | Net without time since fill |
|---|---:|---:|---:|---:|
| 6 seconds | 3,307 | 61 | −$3.390 | −$3.397 |
| 12 seconds | 3,385 | 1,020 | −$5.954 | −$5.774 |

At 12 seconds the refit reduced mean squared forecast error from 923.46 to 894.91 dollars squared. A zero-gain forecast had error 885.67. Despite changing roughly 30% of the eligible stress decisions, the refit left a substantial loss per opportunity. This exploratory change cannot validate an execution policy on familiar data.

`support(reviews, actions, fits)` uses the complete review table including the seed, evaluation actions and annual parameters. It returns both per-year and overall comparisons. `age_sign_changes` holds other coefficients fixed and subtracts only the centered elapsed-time contribution. The separate `without_age.changed` count uses the full refit described above. `net_per_opportunity` and `gain_vs_hold` are withheld if any required outcome is missing. Dollars refer to one MES equivalent.

`predict(reviews, fits)` and `verify(reviews, actions, fits)` replay the registered choices using only the review prefixes. `python -m unittest tests.test_m24_learn` checks this replay, forecast signs, the zero threshold, chronology, support, refitting and missing observations.
