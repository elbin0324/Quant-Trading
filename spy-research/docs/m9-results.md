# Model 9 · Three MES contracts and adaptive exits

**Keep this in simulation.** Starting with $30,000 and carrying equity continuously from January 2022 through December 11, 2026, the three-contract adaptive policy earned $3,183.96 after modeled costs. It lost money in four of five years. The two best trades accounted for $4,927.68. Removing them leaves a $1,743.72 loss. The month-resampled 95% interval for mean net per scheduled day runs from −$4.32 to +$12.03. The evidence does not establish a repeatable advantage.

[Open the interactive report](../artifacts/model9/report.html) · [Rebuild and verify](m9-run.md) · [Design debate](m9-debate.md) · [Prior entry and exit models](m9-core-results.md)

## What changed

The original five-family model became too conservative to evaluate its exits on recent trades. Only one of 43,282 forecasts exceeded estimated costs. The [unrestricted replication](m9-open.md) confirms that removing frequency controls did not fix that problem. We retained these results and developed a separate conditional strategy on the larger Model 8 reaction stream. It starts with 14,450 candidate orders meeting the original nominal cost screen. Entry dates, directions and timing come from the historical annual Model 8 forecasts. They can disagree with the conventional sweep, rejection, breakout or retest direction. The three-contract experiment does **not** use the five-family model to enter.

* **Before entry**, estimate gross dollars under the policy that will manage the position. Use only earlier years of its simulated, out-of-sample decisions as training responses. Require gross above $11.16 for three MES. The cold start year 2021 supplies history for the first 2022 forecast. The upstream model used observations starting in 2020.
* **Set the stop** using the relevant price band, excursion from the initial contact through confirmation and pre-entry volatility. All legs share that initial risk. Reject orders that cannot fit the $240 planned risk limit and remaining session budget. The model can also be tested at [one, two or up to three MES](m9-quantity.md).
* **Manage the position** with separate [annual models](m9-adapt.md) for an early adverse move, a first profit opportunity and the last contract after a second sale. Each uses [66 state measurements](m9-state.md) including the path through the level, volatility, pressure from price changes, time in the trade, changes in pace and NQ, RTY and VIX context where available. Learn from paired differences between actions on the same price path. A delayed market order cannot be canceled retroactively. See the [three-contract protocol](m9-ladder.md) and [three-leg settlement](m9-three-exits.md).
* **Compare alternatives** with equal contract count, initial risk and entry model. The ladder sells one at half the volatility distance, one at the full distance and keeps a runner. [Three moving stop rules](m9-ratchet.md) change what happens before and after those sales. Another [four-way comparison](m9-protect.md) removes the profit targets entirely.

The final experiments place no restrictions on daily counts, time windows, cooldowns or participation. One position is open at a time. Scheduled hours, session cutoffs, interruption handling and capital limits still apply. Frequency is an outcome. For the adaptive refit, 268 forecasts cleared costs, 169 positions traded on 149 of 1,231 scheduled dates and the busiest day had five. The median hold was 10 minutes 44 seconds. Trading all passing upstream reactions with the adaptive three-contract policy instead exhausted the equity budget in all three separately tested periods.

## Continuous history

This account did not reset on January 1, 2024 or January 1, 2025. Rerouting confirmed the same positions as the refit accounts with separate starts. Ordinary execution means six seconds to entry, three seconds after a barrier and $3.72 per MES round trip. Stress doubles both delays and charges $6.22 per MES. Positions can differ across settings.

| Year | Trades | Net USD | Stressed net USD |
|---|---:|---:|---:|
| 2022 | 27 | −848.82 | −852.57 |
| 2023 | 42 | −2,092.47 | −2,051.40 |
| 2024 | 10 | −212.85 | −231.60 |
| 2025 | 24 | −387.84 | −292.93 |
| 2026 through Dec 11 | 66 | +6,725.94 | +5,071.83 |
| **Total** | **169** | **+3,183.96** | **+1,643.33** |

Gross was $5,070 and costs were $1,886.04. Peak-to-trough marked drawdown was $4,908.69. Of 169 trades, 119 ending on stops lost $17,636.79 in aggregate, 13 ending on targets earned $1,696.17 and 37 ending at the time limit earned $19,124.58. The strategy was down $1,812.66 before the final partial quarter. It depended on letting rare large moves run. Only seven positions reduced one contract early, all on an adverse move. At the first profit threshold, the policy kept all three 57 times and closed all three 13 times. **The adaptive branch never selected the full three-step ladder on these actual trades.** The separately simulated ladder and moving-stop alternatives do take partial profits.

| Same entry screen, independently routed | Net USD | Stressed net USD | Marked drawdown USD |
|---|---:|---:|---:|
| All three keep initial protection | +2,872.44 | +2,856.90 | 4,788.96 |
| All at first target | −4,288.26 | −6,343.98 | 5,151.39 |
| All at second target | −4,165.23 | −5,035.77 | 5,967.03 |
| One per target and one runner | −2,428.54 | −2,987.74 | 5,060.98 |
| Raise stops after each sale | −2,505.23 | −3,525.95 | 5,098.39 |
| Also trail after the second sale | −2,580.05 | −4,661.93 | 4,406.85 |
| Protect all three earlier | −1,789.42 | −4,159.07 | 3,199.61 |
| Ladder with a learned final exit | −2,915.77 | −3,064.88 | 5,218.30 |
| Adaptive management | +3,183.96 | +1,643.33 | 4,908.69 |

The adaptive account gained $311.52 over unchanged runners under ordinary execution and lost $1,213.57 relative to them under stress. The paired 95% interval on the ordinary improvement runs from −$2.19 to +$2.07 per day. Earlier protection reduced drawdown at the expense of long-running winners.

## Two trades explain the result

Both were short breakouts held to the time limit. These are signed simulated net dollars on the **same** entries. In the dashboard, choose the three-contract refit and adaptive management, then click **Best**. The chart also illustrates how a one-risk-unit trailing stop without targets would have behaved.

| Entry, Eastern time | Adaptive | All at first target | Ladder | Step | Trail after second sale | Early protection |
|---|---:|---:|---:|---:|---:|---:|
| June 9, 2026 at 11:25:11 | +1,518.84 | +146.34 | +648.84 | +648.84 | +253.84 | +253.84 |
| Nov 5, 2026 at 09:35:05 | +3,408.84 | +157.59 | +1,290.09 | +1,290.09 | +327.59 | +180.09 |

The payoff is concentrated enough that acquiring an independent MES quote and trade history for these events and a new forward period would be more informative than selecting another winner on this sample. Sixty trades exceeded their individual planned losses. Two sessions closed below the planned $300 loss threshold. A delayed stop, especially across a disruption, is not a loss guarantee. The worst position in the continuous adaptive replay lost $322.41.

## Scope and evidence

The main archive contains sampled ES marks, typically three seconds apart. Signals and barriers can react inside a one-minute candle. The available 2019 bars do not support this fill simulation. A [partial one-second check](m9-core-results.md) is separate from the three-contract study. Price activity is not validated order flow. There is no live broker connection, depth-sensitive execution, availability-of-margin model or historical intraday signed dealer inventory in this release. The [prior GEX research](m8-gex-research.md) explains the coverage problem.

The sample has been inspected repeatedly. Neither annual refitting nor reporting additional policies turns it into a fresh forward test. Monthly intervals omit uncertainty from trying many policies. Use the [two-contract stability study](m9-stability.md), [timing audit](m9-integrated-audit.md) and [counterfactual stop analysis](m9-protect.md) when interpreting the recent profit. No real trades or purchases were made.
