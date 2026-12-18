# Model 7 · Would a different exit have rescued the forecast?

This is an exploratory study requested after the failure of Model 7. We have seen the Model 7 results for every year. None of these comparisons can replace the frozen policy. The choices below precede the first run of this follow-up.

Compare the original exits with three practical alternatives.

* Close quickly with a ten-minute deadline and both barriers at half the original width, rounded out to the next tick.
* Keep the original stop and deadline but let profits run without a target.
* Use the fast exit on sweeps and rejections, and the uncapped exit on breaks and retests.

First, reuse the original directions and selection scores to isolate the effect of exit policy, including subsequent changes to account availability. Then refit the annual ridge regression separately to each long and short payoff, preserving the original training and calibration months, features and training weights. Predict the maximum gross payoff. Apply the same cost floor, lagged threshold and account rules. A tie favors long. Include ordinary and combined stress. Keep an identical symmetric reference in the new code path to check agreement with the original.

Measure the trade count, active fraction, net profit, drawdown, uncertainty and paired daily change from the original. Report all policies together. Neither a favorable group nor a positive aggregate qualifies for trading.
