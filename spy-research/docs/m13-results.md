# Model 13 · How often did it trade, and why did it lose?

**Keep live orders disabled.** The main simulation completed 2,670 trades, with one to three on 72.0% of scheduled days. It lost **$5,113.65** on a continuous $30,000 account. The model frequently found a side it preferred even when it expected both sides to lose after costs. The version that required positive expected profit also lost money and averaged only 0.74 trades per day in 2025–26.

[Open the offline dashboard](../artifacts/model13/report.html) · [Reproduce the results](m13-run.md) · [Original design](m13-plan.md) · [Independent checks](m13-verify.md)

## Why participation changed

[V12](m12-results.md) had no daily cap. Its boosted version approved just 84 orders because very few of its ten-minute predictions cleared expenses. V13 rebuilt the decision around a larger swing, an observed reaction and a longer opportunity to cover costs. It allows breakouts, rejections, failed sweeps, and returns to a broken level that either hold or fail. Price can trigger a decision between minute closes. The median wait after contact was 201 seconds.

The [detector](m13-signal.md) freezes a volatility-adjusted band at the swing and watches the path back to it. The [learner](m13-learn.md) estimates which side is better, how much the side matters and the payoff shared by both sides. Its 94 inputs include approach speed, time spent near the price, earlier tests, nearby levels, trend, completed candle and volume information and NQ, RTY and VIX observations when available. Relative volume was available on 89.6% of decisions and VIX on 24.0%. There was no historical intraday dealer positioning or GEX input.

For each year we trained through the previous September and calibrated the strength threshold on the following quarter. The main experiment explicitly favored approximately 1.8 trades per day and one to three on most dates in that prior quarter. It refreshed the threshold from up to 63 previous sessions. The live count never enters the decision. There is no quota, daily count cap, cooldown or reserved trading window. A separate account ignores the activity target entirely and requires a positive net forecast.

| Ordinary execution | Scheduled dates | Trades | Trades/day | Zero | One | Two | Three | Four or more | Net |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Main, 2021–26 | 1,482 | 2,670 | 1.80 | 275 | 343 | 443 | 281 | 140 | −$5,113.65 |
| Main, 2025–26 | 484 | 916 | 1.89 | 92 | 96 | 141 | 98 | 57 | −$2,438.77 |
| Positive forecast, 2021–26 | 1,482 | 2,002 | 1.35 | 519 | 403 | 286 | 135 | 139 | −$4,807.44 |
| Positive forecast, 2025–26 | 484 | 358 | 0.74 | 240 | 159 | 63 | 17 | 5 | −$1,581.76 |

All periods end December 11, 2026. Recent rows are slices of the original accounts. The main account's median was two trades and its maximum was seven. Of 275 quiet dates, 116 were excluded rolls, 26 lacked tapes and five more had no qualifying price reactions. These dates count toward the averages. Among 40,618 opportunities, 4,047 passed the activity screen. An occupied account blocked 1,291, earlier data interruptions blocked 51 and the loss budget blocked 32. Three of 2,673 submitted orders were canceled.

## Where the money went

Gross profit averaged **$1.80 per trade** against $3.72 of costs. The account earned $4,818.75 gross, paid $9,932.40 and finished at $24,886.35. Its largest drawdown including open trades was $7,216.33. The average daily loss of $3.45 had a 95% whole-month bootstrap interval from −$7.89 to +$0.93. Removing the best two dates left a $6,322.61 loss. Only 2021 was profitable.

| Year | Trades | Days with 1–3 | Scheduled days | Net |
|---|---:|---:|---:|---:|
| 2021 | 414 | 182 | 251 | +$882.42 |
| 2022 | 518 | 182 | 250 | −$1,568.21 |
| 2023 | 337 | 181 | 248 | −$147.39 |
| 2024 | 485 | 187 | 249 | −$1,841.70 |
| 2025 | 475 | 170 | 247 | −$1,593.25 |
| 2026 through Dec 11 | 441 | 165 | 237 | −$845.52 |

**Direction was the central weakness.** Forecasting the magnitude of the payoff difference improved squared error by 3.9% over the historical mean. The signed prediction barely differed in accuracy from predicting zero. On the same entries the model earned just $0.02 more per trade than always buying. Weighting each decision by how much getting the side right mattered, it captured 51.80% of that value against 53.71% needed to break even. This differs from the 43.82% share of trades that closed profitably.

Only 1,248 of the 2,670 trades had a positive net forecast. They lost $2,176.31. The remaining 1,422 lost $2,937.34. In 2025–26 the model found only 479 positive forecasts in 484 sessions even before accounting for overlapping trades. [Selection and counterfactual tests](m13-challenge.md) show why adjusting trade frequency alone cannot solve this.

## Which price reactions cost the most?

| Setup | Trades | Stops | Net | Net in 2025–26 |
|---|---:|---:|---:|---:|
| Breakout | 1,253 | 462 | −$49.91 | −$873.36 |
| Rejection | 743 | 265 | −$1,760.21 | +$68.02 |
| Failed sweep | 278 | 103 | −$1,784.16 | −$1,155.89 |
| Retest held | 328 | 129 | −$1,682.66 | −$888.02 |
| Retest failed | 68 | 18 | +$163.29 | +$410.48 |

The failed sweeps illustrate the problem. After price ran through a boundary and reversed, the model followed the reversal 226 times and lost $2,813.22. On 52 other occasions it chose the opposite side and earned $1,029.06. The two groups had different market conditions. To compare the same 278 entries, we also simulated taking the opposite side of every reversal. That averaged +$3.68 per trade with a 95% interval of −$6.80 to +$15.10. The [matched results](../artifacts/model13/challenge.json) leave considerable uncertainty. Choosing a direction or dropping a setup after inspecting these results would require a fresh test.

## Can exits or another model fix this?

The main rule enters one simulated MES after six seconds and uses a stop of eight typical minute ranges bounded to 8–20 points. Stops execute with at least three seconds of delay. Median hold was 119 minutes 54 seconds. The 977 stops lost $65,113.19, the 1,666 timed exits gained $59,373.73 and 27 gap exits gained $625.81. A stop records an adverse move. It does not establish that removing protection would have saved that loss.

* [Exit comparisons](m13-exits.md) held entries fixed. A ten-minute deadline lost $8,173.65, taking profit at one initial risk lost $5,971.15 and trailing after one risk lost $6,106.15. Even removing stops lost $4,671.15 and would create overlapping positions. All estimated differences from the main rule had intervals spanning zero.
* [The second direction model](m13-prior-study.md) blended the main forecast with a [regularized estimate](m13-prior.md) learned on a [half-hour sample](m13-grid.md). The team specified this [exploratory comparison](m13-prior-plan.md) after seeing the primary results. Only five executed trades changed direction. The blend lost $4,603.65.
* Stress doubled entry and stop delays and raised costs to $6.22. The main account lost $9,992.21 on 1,968 trades before it could no longer finance new risk. On the original entries, changing prices from slower execution cost $45 while the additional charge cost $6,675. Dollar controls limit planned losses to $120 per position, the unused $300 daily loss budget and equity above $20,000. Actual losses can exceed plans.

## Evidence limits and decision

The archive starts in 2020 for this clock. The main feed samples ES roughly every three seconds. It approximates one MES at $5 per point. The [one-second check](m13-seconds.md) covered only parts of March and April 2026. The nine completed trades lost $305.98. Only four trades aligned across feeds in 91.32 common hours. Neither source establishes real bid and ask fills. The previous minute-only history cannot resolve these triggers.

These years have been studied repeatedly. The annual forecasts use earlier data, but the development process has already seen this history. The intervals hold fitted forecasts fixed. **Reject V13 for deployment.** Retain the event detector and trade audit as research tools. The next evidence worth collecting is synchronized MES quotes and transactions around level tests, with timestamps for available volume and order flow. Compare a predeclared direction model against always buying and against the reaction on unseen sessions before increasing size or adding scale-outs.
