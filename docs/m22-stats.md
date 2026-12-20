# V22 · Which change explains the result?

The [V22 plan](m22-plan.md) fixes one primary account. The [analysis](../quant/m22_stats.py) reports positive differences when the 30-minute Market model with deterministic trailing outperforms the reference. All positions are historical ES price simulations valued at the MES multiplier. The same dates informed earlier designs.

| Primary comparison | Interpretation |
|---|---|
| Cash | Absolute net against holding cash at zero |
| 30-minute Core | Increment from changing both the feature set and the prediction coordinates |
| 10-minute Market | Change in the deadline and the model independently refitted to that deadline |
| 30-minute fixed exit | Same initial recommendations, followed by fixed exits instead of trailing |

The 10-minute comparison includes changes in entry selection and occupancy. It cannot isolate a pure change in holding time. A funded exit comparison also includes any later positions displaced by an earlier trade. The separate matched analysis freezes the reference account's funded signals and quantities before changing management. Those hypothetical positions can overlap. Multi-contract and $240 risk cases remain secondary.

## Reading the estimates

The first pair of columns in the accounting tables uses the historical code names. `base_dynamic` is Core and `full_dynamic` is Market, each with a 30-minute deadline. Management always follows the deterministic rule after an actionable +1R mark. The analysis checks that `full_trail` has identical position counts and daily net, then suppresses that duplicate. `short_dynamic` denotes the separate 10-minute Market account.

The `entry` table compares both predictions with zero gross on the identical jointly priced, six-second **trailing** outcomes before account checks. Gross values use one contract. Each pair contributes the average of the long and short squared errors. The normalized error divides each contribution by squared stop dollars. `delayed_entry` applies the same six-second forecasts to the 12-second outcomes. It measures sensitivity to slower execution. It does not fit another estimator. The two entry panels count missing labels, approvals and disagreements separately. See the [earlier definitions](m21-stats.md) for the signed coordinate convention and regret.

## Uncertainty and participation

The four primary differences at two delays form one family. The [paired month calculation](m21-stats.md) uses 20,000 shared draws, seed 21021, and a common one-sided 95% multiplier. All eight lower limits must exceed zero to support the joint claim. Unknown exposure on a required book blocks joint inference. A zero-variation contrast cannot support a strict gain. Matched comparisons have their own exploratory family.

Keep every scheduled date, including simulated abstentions. A date with missing market data represents unverified coverage. The account treats it as no simulated orders. Frequency requires one through three positions on a strict majority of scheduled dates and a mean between one and three, without forcing any trade. Removing the two strongest dates or the best year holds all decisions and quantities fixed. These sensitivities cannot account for repeated use of the archive, model search or dependence across months.

Run `python -m unittest tests.test_m22_stats tests.test_m21_stats` with the research dependencies for manufactured examples of alignment, timing, trailing payouts, missing exposure and simultaneous inference.
