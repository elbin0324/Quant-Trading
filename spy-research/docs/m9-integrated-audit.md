# Model 9 · Independent check of the integrated replay

I found no timing, forecast or dollar discrepancy in the [integrated experiment](m9-integrated.md). The recent gain depends heavily on two sessions. The managed exits reduced returns relative to unchanged runners on the same entry screen.

## What I checked

- **Eligibility and order.** I reconstructed 14,450 offers from the Model 8 forecast magnitude above $3.72, sorted by date, trigger, descending excess forecast, contact and plan. The forecast sets direction even when the observed setup points the other way. The entry refit passed 0, 31, 75, 16, 34 and 93 offers respectively in 2021 through 2026. Both scenarios used the same screen.
- **Execution.** A separate replay of the sampled ES tape reconstructed stop widths, deadline and interruption handling, delays, half-stop and profit ordering, pending stops and both leg clocks. All 215,117 priced rows in `dynamic.csv.gz` and `integrated.csv.gz` matched. I repriced each MES leg at $5 per signed point less $3.72 ordinary or $6.22 stressed. No selected trade was unresolved. The exported `runner_barrier_s` records the original runner's hypothetical stop and can fall after an amended exit. It never entered the predictors.
- **Forecasts.** I truncated the tape at each decision and used the shared 66-feature function. I independently rebuilt the action payoffs and annual ridge and forest fits, using scikit-learn for tree splits. Only complete ordinary outcomes from earlier years entered each fit. The 2021 default was to hold and the refit placed no trades. The two unresolved ordinary integrated offers were omitted from later entry training. I recovered 19,750 early checks, 12,840 profit touches and 12,840 eligible partial fills across both scenarios, including hypothetical alternatives. All choices and entry screens matched `early.csv.gz`, `actions.csv.gz` and the ledger. Refit scores differed by less than $0.00000001.
- **Accounts.** A separate integer-cent simulation checked all 60 stage, scenario and policy combinations across the two reports. Starting each period at $30,000, I matched selected rows, risk limits, release clocks, gross, costs, net, daily curves and settlement drawdowns. The 215,140 ledger rows include repeated offers under different rules.

## What the result supports

In 2025–26, the ordinary refit earned $3,199.51 on 96 trades. Using its screen with two unchanged runners earned $3,980.70 on 95. Management cost $991.25 at the runners' entries and freed time for one more trade worth $210.06. Under joint stress the corresponding effects were −$1,230.00 and −$52.44. The control shares the integrated forecast, so this isolates the exit change conditional on that screen.

Excluding June 9 and November 5, 2026 from the daily totals leaves **+$294.27 ordinary and −$864.54 stressed**. This is a concentration check chosen after inspection. The study reuses previously examined periods and the agreement filter was also chosen after inspection. I accepted the upstream Model 8 forecasts, contact metadata and tape as given. The checks cannot establish executable MES prices, independent predictive value or live profitability.
