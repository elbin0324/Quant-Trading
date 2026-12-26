# V14 · Exploratory continuation protocol

We wrote this after seeing the [main model](m14-plan.md) lose on settled positions, favor longs heavily and agree with the simpler market model on every executed side. These years have already influenced the design. Retain the original experiment and treat the following as a separate hypothesis.

## Does the confirmed reaction itself justify its cost?

Use **one** new specification. Fix the side to the observed reaction. On a failed sweep this follows the reversal. On a breakout it continues through the level. The model can decline a trade. It cannot choose the opposite side.

* Use only earlier event observations since 2020, updated each January for 2021–26. Omit the regular grid. Use the ordinary protected gross payoff on the reaction side divided by initial dollar stop risk. Exclude unknown payoffs, include known cancellations at zero. Use 1/(4k) weight where k is the number of known reaction outcomes for that session half-hour. Estimate by ridge with penalty 1,600 including the intercept.
* Allow only an intercept, alignment with the developing session return from 18:01 before 09:30 Eastern or the cash return thereafter, alignment with relative NQ/RTY breadth, and pre-visit acceptance. Multiply the stored drift and breadth by reaction sign. Use the absolute value of the V14 acceptance feature. Keep existing missing-value handling. Drop candle pressure because it disappears near the end of this sample. Do not select setups, direction, seasons or thresholds from their results.
* Trade when the predicted gross earns strictly more than $3.72 at one MES. Preserve the V14 clocks, account limits, ordinary and stressed execution assumptions. Prioritize larger predicted gross in stop units at a simultaneous trigger. Report frequency and economics on both accounts and compare with following all available reactions before account constraints. If the model abstains, report it. No search for a more active setting.
