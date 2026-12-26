# Model 12 · What did the decisions add?

**The immediate model chose the better side 50.90% of the time.** Forcing that choice on all 223,677 first returns to a swing earned $0.032 gross per opportunity and lost $3.688 after ordinary costs. A fair coin would have lost $0.091 before costs. Fading the approach would have earned $0.015 before costs.

The [paired study](../tools/m12_challenge.py) covers 2021 through December 11, 2026. It keeps missed rechecks, skips and cancellations at zero. Paths can overlap, so the averages describe one simulated MES before capital and position limits. Dollar differences below use ordinary execution, with 95% intervals in brackets.

| Immediate model advantage per opportunity | All 223,677 | Last 75,607 in 2025–26 |
|---|---:|---:|
| Over a fair coin | +0.123 [+0.048, +0.195] | +0.129 [−0.010, +0.268] |
| Over fading every approach | +0.017 [−0.054, +0.087] | +0.018 [−0.112, +0.151] |
| Over the geometry and clock model | +0.060 [−0.011, +0.140] | +0.139 [−0.030, +0.327] |
| Over shuffling the same long and short counts within matched groups | +0.032 [−0.023, +0.086] | +0.002 [−0.101, +0.103] |

The advantage over a coin largely disappeared against simpler comparisons. The separate test of actual versus shifted levels gave a difference of +$0.109 [−$0.365, +$0.572] across 1,335 matched dates. This test leaves substantial uncertainty about the value of the references.

## What did waiting buy?

Model 11 and Model 12 both declined every trade after costs. Model 12 chose to wait 71,986 times. Of those watches, 856 ended without a valid recheck. The rest all ended in skips. The average predicted value on those waits was $0.00021 and the realized value was zero. The [wait model's training history](../artifacts/model12/seed.json) had just one nonzero outcome, a $43.72 loss. Skipping every trade saved $3.720 in expenses per opportunity while giving up $0.032 gross against the forced immediate choice.

**Exploratory timing check.** After seeing no qualifying trades, we compared forcing the higher forecast at every available recheck with forcing the immediate choice. The same annual forecasts and common ten-minute deadline apply. Waiting improved the average net by $0.015 [−$0.068, +$0.101]. Expenses fell $0.033, and gross results fell $0.018. The delayed rule still lost $3.673 per opportunity, or $6.124 under stress.

Both orders filled on 221,674 ordinary paths. Delaying entry while keeping the original side changed earnings by −$0.071 [−$0.119, −$0.022] per shared fill, including the change in exit price. Revising direction recovered $0.048 [−$0.031, +$0.126] across those fills. The model changed side 67,949 times. These conditional figures exclude missed opportunities, which enter the comparison above.

## Did boosting help by delaying the same trades?

**The [exploratory boosted model](m12-extension.md) added 40 new trades.** The immediate model proposed 46 entries. The sequential model kept 44 at their original times and dropped two. All 40 recheck entries came from other swing returns. On the same 223,677 opportunities, giving the model a second look improved average net by $0.00196 [−$0.00087, +$0.00520].

The [chronological accounts](../artifacts/model12/boost-ledger.csv.gz) took all 40 additions and missed some of the shared proposals. The comparison below uses actual routed trades within each simulation.

| Net USD from the boosted accounts | Ordinary | Stress |
|---|---:|---:|
| Shared immediate entries | −111.27 on 41 | −509.99 on 42 |
| Two entries taken only by the immediate model | +20.06 | +111.31 |
| Forty entries taken only at recheck | +457.45 | +191.20 |
| **Immediate account** | **−91.21** | **−398.68** |
| **Sequential account** | **+346.18** | **−318.79** |

The 40 additions spanned just 17 months. Ordinary net per addition averaged $11.44 [−$5.84, +$28.96]. Shuffling the first decision within matched groups reduced mean net by $0.00105 [−$0.00182, +$0.00407] per original opportunity. The comparisons leave considerable uncertainty about the model's ability to identify profitable waits.

## How the comparisons work

**Direction.** Let L and S be the gross payoffs of the protected long and short. A coin toss earns (L + S) / 2 on average because the two stops can trigger at different times. Choosing a side adds the side sign times D = (L − S) / 2. Compare the immediate forecast with a coin, following, fading and a model using only swing geometry, volatility and the clock. Use half credit for ties when scoring accuracy. For the directional error comparison, divide forecast and observed D by the planned stop in dollars. Negative error differences favor the full model.

**Waiting.** Compare the sequential policy with two immediate alternatives. One always submits on the higher forecast. The second requires a positive forecast after ordinary costs, as in Model 11. Count gross gains missed, losses avoided, gains or losses from new trades and the change in expenses. When both orders fill, delay the original side first. Record the change in entry price and any change in exit price, then the effect of changing side at that delayed entry. Check the sum against net dollars to the cent for each return. Each comparison counts unresolved alternatives separately.

**Random assignments.** Within each session date, approach direction and cash-hours flag, calculate the exact mean over all permutations of the observed actions on fully priced opportunities. For example, if two of ten decisions were waits, give every opportunity a 20% weight on its own previously fitted continuation. An unavailable check or declined order earns zero. The first decision can buy, sell, wait or skip. Separate checks permute the forced immediate sides, terminal decisions among parents that did not wait, and decisions at reached rechecks. Groups with one action contribute zero difference. These controls use realized counts and cannot be traded.

**Reference levels.** Move the reference map by three frozen volatility units, up on even date ordinals and down on odd ones. The shifted map never enters training. Keep first returns close to exactly one map and with uninterrupted prices to the common deadline. Compare the gross move in the approach direction from delayed entry to the deadline, without stops, for actual versus shifted levels. Require both groups in the same date, direction and cash-hours cell. Average cells within each date, then weight dates equally. Remaining differences in time, volatility or market conditions can influence this comparison.

## Reproduction

With the research dependencies and [published opportunities](../artifacts/model12/offers.csv.gz), run `python -m unittest tests.test_m12_challenge` and `python -m tools.m12_challenge`. The [results](../artifacts/model12/challenge.json) cover each year, 2025–26 and the full evaluation period under ordinary and stressed execution. Stress retains the ordinary forecasts and decisions. Run `python -m tools.m12_challenge --boost` for the [exploratory results](../artifacts/model12/boost-challenge.json). This matches [new forecasts](../artifacts/model12/boost.csv.gz) by date, swing return time, approach direction, stage and decision time, preserving the original prices and geometry control.

The 95% intervals resample whole calendar months together 5,000 times with seed 12026. Each draw recomputes its denominator and omits undefined ratios. Intervals require observations in at least two months. They describe these historical forecasts without refitting, correcting for repeated experiments or accounting for dependence across months.
