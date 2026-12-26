# Model 9 and 9B · Did the five setups pay for a trade?

**The original one-contract strategy failed its test.** It lost $874.57 in development and $161.07 in validation. Its entire gain of $85.03 from January 2025 through December 11, 2026 came from one long breakout. No trade qualified in 2026. Model 9B's tree forecasts never covered expenses in any year.

**The original trading limits have since changed.** These results preserve the [original plan](m9-plan.md) for comparison. The later [two-contract](m9-partial.md#no-frequency-limits) and [three-contract](m9-ladder.md) studies dropped the activity requirement, daily count limit, trading windows, rolling threshold, cooldown and fresh-contact requirement. They still allow only one position at a time and enforce capital and loss limits. The [separate two-contract test using Model 9 entries](m9-open.md) shows why removing frequency controls alone made little difference to those entries.

## The original account

Each [setup](m9-events.md) determined the permitted side. A rejection at resistance allowed a short. A trader who passed could later buy a failed rejection only after a sustained move through the band. The [model](m9-learning.md) estimated the probability of a gross gain, average gain and average loss for each of [eight exits](m9-exits.md). It could pass on a setup. To change exits it needed both a better forecast on that signal and evidence of improvement on earlier examples of the same setup.

The [simulation](../artifacts/model9/summary.json) restarted at $30,000 for each period, with one Micro E-mini S&P 500 contract at $5 per point. Entry waited at least six seconds and a triggered exit at least three. Ordinary round-trip expenses were $3.72. Combined stress doubled both delays and charged $6.22. An active date had at least one completed trade. Scheduled dates include idle days.

The original account took at most one trade in each of three windows starting at 18:00 the previous evening, 09:30 and 12:30 Eastern. A new trade required a fresh contact after a five-minute cooldown. Its forecast net had to exceed both zero and the 25th percentile of peak net forecasts in that window on up to 63 earlier dates.

| Period | Trades | Active / scheduled | Gross | Costs | Net | Stress net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 development | 306 | 210 / 749 | +$263.75 | $1,138.32 | −$874.57 | −$1,775.82 |
| 2024 validation | 6 | 6 / 249 | −$138.75 | $22.32 | −$161.07 | −$152.32 |
| 2025–26 through Dec 11 | 1 | 1 / 484 | +$88.75 | $3.72 | +$85.03 | +$82.53 |

None of the **210 comparisons** across seven alternative exits, five setups and six annual fits cleared the uncertainty adjustment. All 115,629 evaluation decisions kept the symmetric stop and target, with a maximum of 90 minutes. The account therefore matched the baseline exactly. A simpler model took no recent trades.

Four of eleven [original requirements](m9-plan.md#decision) passed. The account resolved every order, stayed profitable in recent stress tests, kept recent realized drawdown below $3,000 and beat the control that took the first feasible setup in each window. That control lost $6,364.10 on 1,280 recent trades. Staying idle would also have beaten it. The 95% interval for the main account's recent mean daily net was **$0.00 to +$0.53** across 5,000 resamples of whole calendar months. Removing the best two dates left $0. The account showed no improvement over the baseline exit.

## Why did so few trades qualify?

The [forecast audit](m9-sparsity.md) found 43,282 recent signals. Of these, 13,205 had a positive gross forecast and just one exceeded $3.72. The rolling threshold was zero throughout. Forecast win probabilities clustered near 49%, while the average probability needed to cover costs was about 55%. Signals with higher estimated win rates often had smaller gains relative to losses. Dropping the ridge penalty in a diagnostic refit raised the count above costs to 350, without establishing that those extra trades would make money.

The following averages use the 43,270 recent opportunities with resolved ordinary fills for **every** exit. They apply each setup's permitted side and the symmetric baseline exit, before any account screen. Multiple signals can share the same price path.

| Setup | Matched signals | Forecast gross per signal | Observed gross per signal | After $3.72 |
| --- | ---: | ---: | ---: | ---: |
| Rejection including sweep | 18,978 | −$0.53 | −$0.46 | −$4.18 |
| Failed rejection | 4,855 | −$0.22 | +$0.54 | −$3.18 |
| Breakout continuation | 11,712 | −$0.03 | +$0.05 | −$3.67 |
| Failed breakout | 4,201 | −$0.80 | −$0.02 | −$3.74 |
| Successful retest | 3,524 | −$0.22 | −$1.10 | −$4.82 |

Even the largest observed average gross among all 40 setup and exit combinations was only $0.89 per signal. Both the full and simpler models had a root mean squared error of $55.97 for baseline gross payoffs. The full model's mean squared probability error was 0.250106, slightly worse than the 0.25 from predicting a 50% chance on every signal.

## Were stops too close or targets too early?

The [exit audit](m9-attribution.md) followed the development trades beyond the original exit. Of 94 stops, 93 had continuous observations through the scheduled deadline. Eleven would have finished profitable without either barrier. Waiting added $203.75 on those fixed entries but exposed 42 trades to at least 1.5 times the planned adverse distance. Removing only the profit target added $12.50 across 96 target exits and turned 20 winners into losses.

Using a structure-based stop and no fixed target left a $183.32 loss on the same 306 entries. Replaying that account independently changed which later signals it could take and left a $147.10 loss. All eight fixed exits lost money on the development entries. Recent evidence was much thinner. On December 18, 2025 the sole trade earned $85.03 with its target, $12.53 without it, and lost $34.97 with the structural stop and no target. The [Model 8 exit comparison](m9-bridge.md) used different entries and directions.

## What happened when the screen admitted expected losses?

The [participation diagnostic](m9-participation.md) let the rolling net threshold fall below zero while preserving the original window and account limits. The account still paid the full costs. Earlier qualifying signals could occupy the account and displace later ones.

| Period | Completed trades | Forecast at or below cost | Gross | Net | Stress net |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,457 | 1,266 | +$1,680.00 | −$3,740.04 | −$8,243.91 |
| 2024 | 515 | 515 | +$1,637.50 | −$278.30 | −$1,620.80 |
| 2025–26, completed only | 957 | 957 | +$1,332.50 | −$2,227.54 | −$5,816.35 |

**Two additional recent positions had no resolved exit**, on April 27 and November 11, 2026. Both recent totals cover completed trades only. A full account balance and interval are unavailable. Among the 957 ordinary completions, 932 were long. Expenses reached $3,560.04. Breakouts gained $867.90 net, while rejections and failed rejections lost $1,421.97 and $1,258.51 respectively. The [detailed replay](../artifacts/model9/participation.json) includes all five groups and each forced exit.

## Model 9B · Did a direct payoff forecast help?

[Model 9B](m9-direct.md) followed the original results and reused the same dates. It assigned a ten-minute exit with a smaller target to reversals and a structural stop without a fixed target to continuations. The original three-part model, direct ridge regression and 96 regression trees each forecast that same strategy's payoff. The original frequency controls still applied.

| Estimator | 2021–23 trades / net | 2024 trades / net | 2025–26 trades / net | Recent stress net |
| --- | ---: | ---: | ---: | ---: |
| Original three-part rule | 51 / −$120.97 | 8 / −$91.01 | 33 / −$370.26 | −$610.26 |
| Direct ridge | 233 / +$614.49 | 4 / −$68.63 | 21 / −$81.87 | −$261.87 |
| Direct trees | 0 / $0 | 0 / $0 | 0 / $0 | $0 |

The [tree forecasts](../artifacts/model9/b-offers.csv.gz) peaked at $2.74 gross over all six years. On the same 43,270 recent signals, the trees lowered root mean squared error from the three-part rule's $44.48 to $44.47. That small improvement produced no actionable forecasts. Direct ridge's development gain fell to a $28.10 loss without its two best dates. Among the 29 recent resolved signals where ridge expected gross above cost, it predicted +$0.43 net on average and realized −$10.66 before account constraints. The [account results](../artifacts/model9/b-summary.json) include 21 of those opportunities.

## What could the data verify?

The [main ES snapshot archive](m2-tape.md) begins January 27, 2020 and ends December 11, 2026. Observations usually come about three seconds apart. The separate [2019 archive](m3-sources.md#2019-lead-contract) contains 256 sessions of ES minute bars. Those bars cannot establish the order of prices within a minute, the 18-second confirmation sequence or the delayed entry and exit marks. They supply no MES trades. Training starts in 2020. The first evaluation year is 2021. Each annual fit ends the preceding September and uses the fourth quarter to initialize thresholds.

The [one-second check](../artifacts/model9/seconds.json) used a [partial ES and MES sample](m3-sources.md#2026-paired-prices-and-volumes) from March 9 through April 16, 2026. Of 28 scheduled dates, 22 had ES observations and 18 produced the 301 signals. Thresholds came from earlier dates on the regular tape. The primary account and the trees took no trades. Direct ridge took three, losing $212.41 on ES marks and $209.91 on matched MES marks. Of 27 first-signal control trades, 23 had MES observations at both clocks. Those 23 lost $343.06 using ES and $336.81 using MES. This comparison holds times fixed and cannot establish achievable fills. Earlier research already used these dates. No independent forward test has established a trading advantage.
