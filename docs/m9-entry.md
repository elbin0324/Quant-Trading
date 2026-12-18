# Model 9 · Does the forecast cover two contracts and their exits?

**Enter only if expected gross on the pair exceeds $7.44.** The [integrated study](m9-integrated.md) starts with 14,450 unrestricted Model 8 signals whose absolute original forecast exceeded $3.72 for one MES. It preserves their timing and direction. The [entry model](../quant/m9_entry.py) decides whether the planned management of **two** MES is likely to earn enough to pay for both round trips.

## What the entry decision can use

At the trigger, freeze the structural stop distance from the observed tape prefix. Compute the [66 state measurements](m9-state.md) with the trigger as both the reference and decision clock. The actual entry has yet to fill. Holding time, drift since the trigger and excursions since entry are therefore zero. The model can use the approach, reaction, initial forecast, side, level, current clock and prior price and market observations. A target touch or adverse move later in the trade cannot enter the feature vector.

## How earlier decisions become training examples

The [replay](../tools/m9_integrated.py) prices each eligible historical signal with the earlier loss decision and the [two-stage profit policy](m9-dynamic.md). Every learned action on those historical paths uses forecasts trained only through the preceding December. Use the gross of the actions actually chosen by those forecasts. Selecting the most profitable exit afterward would give the entry estimator an advantage unavailable in practice.

Use ordinary **total gross dollars on the pair** for every candidate, including opportunities that account limits or an earlier version of the screen might have missed. Include known interruption fills and the full losses on stop overruns. Cancelled entries count as zero. Exclude unresolved outcomes from future training. A test signal receives a forecast whether or not it will fill or resolve. Training on all candidate paths gives more observations than the account can execute. The chronological account comparison measures participation and portfolio returns.

## Estimation and decision

* Start with zero expected gross in 2021. For each subsequent year use all earlier complete ordinary outcomes from 2021 onward. Keep zero if fewer than six prior months have observations. Never update within the forecast year. Each represented session carries one unit of weight divided equally across its training opportunities.
* Reuse the [ridge and tree estimators](m9-adapt.md) with one response. Ridge standardizes on earlier observations, clips at four standard deviations and shrinks the intercept toward zero with 30 session units. The slope penalty is half the training weight. Each of 96 depth-three trees uses different whole months for split discovery and leaf averages, adding ten session units at zero to each leaf.
* Average their forecasts equally. Require this gross estimate to exceed **2 × $3.72**. For example, $8 expected gross leaves $0.56 after ordinary costs. Exactly $7.44 fails. The entry screen uses neither a vote between models nor the one-tick margin that governs changes to open positions.
* Freeze eligibility for the stressed replay. Greater costs and delayed fills can still affect realized returns and later order availability. The [account rules](m9-integrated.md) determine which passing orders can execute.

This is a historical follow-up on previously studied dates. Using earlier years for training protects the chronology of each forecast. A new sample would be needed to test whether the design generalizes.

## Verification

`entry(X, y, dates)` takes a numeric trigger-feature table, an aligned series of pair payoffs and session dates in `YYYY-MM-DD` format. It returns `gross`, `trade` and `train_n` on the original index. The last field counts complete earlier observations, including cancelled orders with zero gross. The replay exports the forecast as `est_gross` to keep it separate from the realized payoff.

Run `python -m unittest tests.test_m9_entry tests.test_m9_adapt` with the research dependencies. The tests check the annual cutoff, cold start, missing-label isolation, equal session weights, a known constant-payoff forecast, the exact cost boundary and separation of the months used to grow and evaluate each tree.
