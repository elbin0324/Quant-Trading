# Model 12 · What did waiting buy?

**Keep this prototype in simulation.** The original V12 took no trades. An exploratory version with boosted trees earned $346.18 after modeled costs on a $30,000 account over almost six years. Slower execution alone erased the gain. Removing the two best dates left a $122.69 loss. Neither policy passed the [historical screen](m12-plan.md).

[Open the interactive dashboard](../artifacts/model12/report.html) · [Run or verify the research](m12-run.md) · [Exploratory protocol](m12-extension.md)

## The accounts

Every row uses one simulated Micro E-mini S&P 500 futures contract, priced from ES observations at $5 per point. USD equity carries through the 1,482 scheduled dates from January 2021 through December 11, 2026. The training history begins in 2020. The slower scenarios double the six-second entry and three-second stop delays and increase the $3.72 round-trip expense to $6.22 per contract. Each account routes its own orders and can run out of planned risk capacity.

| Entry policy | Base trades | Base net | Stress trades | Stress net |
|---|---:|---:|---:|---:|
| V10 compare approach speed and efficiency | 2,812 | −$9,985.64 | 1,715 | −$9,988.55 |
| V10 trade confirmed directions | 3,046 | −$10,001.12 | 1,658 | −$9,984.01 |
| V11 forced predicted side | 2,528 | −$9,986.66 | 1,497 | −$9,996.34 |
| V11 immediate after costs | 0 | $0 | 0 | $0 |
| **V12 primary** | **0** | **$0** | **0** | **$0** |
| Boosted immediate | 43 | −$91.21 | 44 | −$398.68 |
| Boosted recheck only | 100 | +$30.50 | 100 | −$508.25 |
| **V12 boosted, exploratory** | **81** | **+$346.18** | **82** | **−$318.79** |

The large losses in the first three rows are similar because new orders stop when planned risk would breach a $20,000 equity floor. Slippage can take the account below it. There is no daily quota, minimum count or cooldown. A single position can be active at a time. The boosted version traded on 70 dates, averaged 0.055 trades per scheduled day, took at most three in a day and held for a median 9 minutes 27 seconds. The first experiment and follow-up both fell far short of the originally envisioned activity level.

## What the model sees

The detector records the first return to a recent confirmed swing high or low. It freezes the level, local volatility and test band before observing the reaction. A fast cross counts even when no reversal occurs. The model can buy, sell, pass or observe the level once more for up to roughly two minutes. Every branch shares an exit deadline ten minutes after first contact. Waiting leaves less time to profit.

The 76 inputs include [swing shape and comparisons of successive attacks](m12-swing.md), earlier tests, volume relative to the prior 15 minutes, volume-weighted candle pressure, price location, room to the next obstacle, neighboring reference families, averages, time, volatility and available peers. The [context notes](m12-context.md) explain freshness, grouping and missing values. Signals and stops operate on observed marks. Only completed volume bars with a publication delay enter the features. No signed intraday dealer gamma was available. The [prior options investigation](m8-gex-research.md) explains why open interest cannot establish dealer positions.

V11 blends ridge regression with trees grown and estimated on separate historical months. V12 adds a model for the value of a later decision. Only realized results from previously fitted recheck policies enter its training targets. The [seed audit](../artifacts/model12/seed.json) found one trade in 17,881 initial rechecks. It lost $43.72. No other trade supplied a nonzero training response. The 71,986 positive wait choices all had forecasts below one cent. The original model had no usable evidence for timing.

We then recorded a [separate follow-up](m12-extension.md). Gradient-boosted trees estimate the common payoff of the two sides and the advantage of one over the other. The training responses retain extreme outcomes. This changes the learning method while preserving the same features, positive-net requirement, dates, costs, account and exit clocks. Only 150 nonzero historical waiting outcomes entered the 2026 fit out of 204,720 opportunities. See the [learning notes](m12-learn.md).

## What helped and what failed

- **Waiting changed which trades qualified.** The boosted policy added 40 recheck trades worth $457.45 to 41 immediate trades worth −$111.27. None of those 40 represented a postponed trade previously approved for immediate entry. It omitted two profitable immediate trades. The mean incremental account result versus boosted immediate entry was consistent with noise. Its paired 95% interval was −$0.15 to +$0.79 per scheduled day. [Matched comparisons and shuffled actions](m12-challenge.md)
- **Direction remained weak.** On all 223,677 opportunities the primary preferred side averaged $0.032 gross versus $3.72 in costs, before capacity constraints. Forced choices can overlap. A separate [magnitude classifier](m12-magnitude.md) ranked large differences between long and short outcomes with ROC AUC 0.710. In its top fifth the boosted direction model captured 50.5% of the absolute differences on the right side. Covering costs required 59.9%. Predicting the size of the payoff difference does not tell us which side to take.
- **Execution mattered more than commissions.** The 81 ordinary trades earned $647.50 gross and paid $301.32 in modeled costs. Repricing those decisions at double the delays cost $405.00, including $276.25 from entry price changes. Higher fees cost $202.50 more. One additional trade lost $57.47 under stress. [Execution analysis](m12-execution.md)
- **Stops accounted for most losses.** Twenty-nine protective stops lost $1,376.63. The 52 time exits earned $1,722.81 in total, including 14 losers. Six of the stopped positions would have finished positive at the deadline without protection. That retrospective comparison ignores additional exposure and account availability. Staged sales and tightened stops on three MES failed the stress test as well.
- **One-second evidence is limited.** The separate tape covered parts of 19 eligible dates with returns. The boosted model traded twice, losing $54.94 at the ES proxy and $53.69 at matched MES transaction prices. This is a sensitivity check on overlapping dates. There are no guaranteed fills or queue estimates. [Seconds comparison](m12-seconds.md)

## One continuous boosted account

| Year | Base trades | Base net | Stress net |
|---|---:|---:|---:|
| 2021 | 7 | −$48.54 | −$48.54 |
| 2022 | 34 | +$279.77 | −$2.73 |
| 2023 | 5 | +$66.40 | +$67.65 |
| 2024 | 5 | −$6.10 | −$28.60 |
| 2025 | 14 | +$111.67 | −$190.80 |
| 2026 through Dec 11 | 16 | −$57.02 | −$115.77 |

The base account won 46.9% of trades and reached a marked drawdown of $468.15. Its 95% month-resampled interval for mean profit per scheduled day was −$0.33 to +$0.83. The corresponding stressed interval was −$0.74 to +$0.33. The account finished at $30,346.18 under base execution and $29,681.21 under stress.

These years have been examined repeatedly while developing earlier systems. Annual fitting prevents using later observations to fit earlier predictions. It cannot undo the effect of having seen the evaluation history when designing new experiments. The boosted result is exploratory. Any continuation should test directional information and execution on fresh, timestamped MES quotes before considering real capital.
