# V15 · A useful level can still be a bad trade

**Keep orders disabled.** The primary forecast never covered the modeled round trip. The secondary strategy earned $840.63 on a simulated $30,000 account over nearly six years. It lost $523.30 with higher costs and delay, lost $202.43 from 2025 onward even in the base case, and traded on 203 of 1,482 dates. Neither passed.

[Interactive report](../artifacts/model15/report.html) · [Protocol](m15-plan.md) · [Forecast design](m15-learn-plan.md) · [Reproduce](m15-run.md) · [Independent checks](m15-verify.md)

## The structural mistake

The previous engine sought confirmation that a move had happened. Its entry then needed another move in the same direction. The team considered whether waiting was simply too slow, whether the levels were special, whether the prediction target matched the trade and whether the way we observed or selected trades could explain the result. We compared these explanations on one shared set of visits.

* **Timing.** On 32,888 completed waiting entries the confirmed direction had already moved $14.43 on average before confirmation. It gave up $0.21 on the way to the fill and $0.38 between fill and deadline, before fees. Backdating that direction would leak the outcome. Across 40,854 comparable visits following the incoming move immediately earned $0.10 gross, fading it lost $0.10. Giving the confirmed trade a separate two-hour horizon also left negative average gross. [Timing study](m15-timing.md)
* **Location.** We shifted each swing toward and away from the arriving price. The directional advantage of watching the real pivot relative to the two alternatives was −$0.24 per matched pivot, with a 95% interval of −$0.82 to +$0.33. The controls change timing too. This does not settle the separate hypothesis about option concentrations. [Level controls](m15-levels.md)
* **Forecast target.** Among 24,228 observed crossings, picking the more likely boundary scored 65.82%. The nearer boundary scored 65.77% without learning. Right calls earned $10.79 gross on average and errors cost $18.58. Following those probabilities on every visit including timeouts lost $3.85 net per visit. Accuracy hides payoff asymmetry. [Label comparison](m15-learn.md)
* **Noise and selection.** Randomly swapping the direction of historical outcomes by date and refitting V14 produced approvals in all 999 draws. Of these, 484 matched or beat its realized average per approval. Removing financial limits still left a $6,506.63 simulated loss on settled V14 orders. One unpriced V14 exit makes that historical account provisional. [Refits](m15-stats.md) · [Selection](m15-selection.md)
* **Observations.** Repricing V14 at comparable later timestamps with an alternate feed recovered only $0.27 per matched order. For V15 an alternate one-minute archive showed an earlier touch in 4,211 of 20,468 testable windows. Most were on the same side. The comparison favors slower setups. On a small March–April 2026 sample, retaining only exact three-second observations cut visits from 83 to 38. Extra gaps also reduced usable time from 91.36 to 67.10 hours. Only two secondary approvals per feed limit any financial conclusion. [Feed audit](m15-feed.md) · [Same-source pilot](m15-cadence.md)

## What the account actually traded

The [ES history](m2-tape.md) starts January 27, 2020. We use 2020 for initial training and fit separately each January from 2021 through 2026 on earlier years only. December 11, 2026 is the final session. The inputs are roughly three-second ES marks, with [quality checks](m5-quality.md), priced at $5 a point for one MES. The archive lacks dated bid/ask fills. The shorter 2019 material lacks comparable intraday timing. No claims cover 2018–19. These dates have been used repeatedly in earlier versions. None is a fresh holdout.

At first contact with a prior swing, freeze two barriers at half the swing reversal distance, rounded outward to a tick. We keep 30,188 initial visits still between the barriers. Model A predicts the delayed gross payoff with ridge regression. Model B adjusts a distance-based first-crossing probability with fractional logistic regression and converts the difference into an idealized dollar advantage. Both use price position, width, volatility change, age, return dynamics and time. No post, option exposure, VIX or volume series enters these forecasts. Both models trade only if their absolute forecast exceeds $3.72. The primary maximum was **$3.71084**. We left the threshold unchanged.

For the base case place an irrevocable order at contact and enter at the first observed price at least six seconds later. The first price to reach either barrier starts the exit delay. Exit six seconds later or at the ten-minute deadline from contact, whichever comes first, using the next recorded mark. An immediate round trip pays both costs. Stress uses 12 seconds per leg and $6.22 instead of $3.72, without changing forecast approvals. The runner permits one position. It ranks simultaneous orders by absolute forecast then approach sign. Risk uses the distance to the adverse boundary at commitment plus costs. The planned maximum is $120 per trade, subject to a $20,000 account floor and $300 plus realized session P&L remaining in the daily budget. No entry quota or trade-count ceiling.

| Strategy | Settled | Gross | Cost | Net | Net per date, 95% interval | Net since 2025 |
|---|---:|---:|---:|---:|---:|---:|
| Primary, either cost | 0 | $0 | $0 | $0 | No evidence | $0 |
| Secondary, base | 521 | $2,778.75 | $1,938.12 | +$840.63 | +$0.57 [−$0.69, +$1.91] | −$202.43 |
| Secondary, stress | 515 | $2,680.00 | $3,203.30 | −$523.30 | −$0.35 [−$1.93, +$1.09] | −$1,038.86 |
| Secondary, instant cancellation | 519 | $2,717.50 | $1,930.68 | +$786.82 | +$0.53 [−$0.74, +$1.88] | −$256.24 |

The secondary model always followed the incoming move on its 529 approvals. Eight ordinary orders were blocked by the risk budget. All eight were on April 7 or 9, 2025. Under stress seven were budget-blocked and seven were blocked by a session halt after an interrupted trade. The base result remained +$350.30 excluding its two strongest dates. Median holding time was 346 seconds, 49.1% were profitable, and the largest drawdown using settled trades was $809.46. The stressed drawdown was $1,409.35. Intratrade drawdown may be larger. Intervals use 5,000 whole-month resamples with the fitted decisions held fixed. They do not account for prior model searches.

| Year | Base trades | Active dates | Base net | Stress net |
|---|---:|---:|---:|---:|
| 2021 | 9 | 7 | −$25.98 | +$10.27 |
| 2022 | 186 | 67 | +$636.83 | +$170.58 |
| 2023 | 4 | 3 | +$316.37 | +$281.37 |
| 2024 | 28 | 16 | +$115.84 | +$53.34 |
| 2025 | 157 | 47 | +$213.46 | −$369.22 |
| 2026 through Dec 11 | 137 | 63 | −$415.89 | −$669.64 |

**Activity was erratic.** One to three trades occurred on just 161 dates (10.9%). There were 1,279 inactive dates, 42 with four or more and a maximum of 19. Only 87 of 484 recent dates had one to three. Averaging 2.57 on active days alone would conceal that inactivity. The full average was 0.35 per scheduled session. Daily participation was measured after replay.

## Why did the trades lose?

| Later outcome of the incoming move | Trades | Losing trades | Net |
|---|---:|---:|---:|
| Continued to the far boundary | 150 | 0 | +$9,675.75 |
| Rejected to the opposite boundary | 199 | 198 | −$10,374.03 |
| Neither by deadline | 172 | 67 | +$1,538.91 |

Of $11,615.80 lost on the 265 losing trades, **$10,411.56 (89.6%)** came from rejections. This describes the path after trading. It cannot serve as an entry filter. Across the 521 trades, 107 lost more than the amount budgeted at contact. On the 105 such rejections, the $1,502.50 excess consisted of $278.75 from worse entry prices, $472.50 from observing a price already through the barrier and $751.25 from movement between trigger and simulated exit. This split conditions on overruns. Across all rejections the same components were −$260, +$758.75 and +$160.

On April 7, 2025, a short near 5,000.50 illustrates the exposure. At 5,005.50 the adverse barrier was 5,023.25. Planned risk was $92.47. The simulated short filled at 5,003.75. After observing 5,023.25, the next eligible exit six seconds later was 5,053.50. **The trade lost $252.47.** With stress it lost $316.22. The archive cannot establish a broker stop fill at either price. [Loss decomposition](../artifacts/model15/loss.json)

## What did the additional inputs contribute?

After seeing the uniformly incoming approvals, we [specified a reduced comparison](m15-ablation-plan.md) with position, width and volatility change alone, plus the intercept. It retained 454 of 529 approvals and added 37. Removing the other inputs produced 484 base trades for +$358.27 and 483 stressed trades for −$471.76. The full model improved base net by $482.36, but lowered stress net by $51.54. The differences per session had paired intervals of [−$0.15, +$0.84] and [−$0.59, +$0.49]. Participation also changed. The evidence is too weak to prefer the more complex model.

## The design decision

Two rounds of joint review led to two working groups. The architecture group proposed moving the level choice before the event and pricing each rejection or defended retest against its next target and invalidation. The measurement group challenged whether the same opportunity survives a change of sampling, latency and executable contract. Both concerns matter. A better forecast of a label we cannot reliably observe may not improve the account.

The [Andrew Hiesinger case review](m15-andrew.md) informed the scenarios. We kept his calls outside the training data. The [new map experiment](m15-challenger.md) registers competing price-only and independently sourced exposure levels ahead of time. Both use the same instrument, decision rules, budget and delayed bid/ask execution. It supports separately registered windows, including overnight. Its one-point zone and two-point reaction are transparent test assumptions. They have no demonstrated optimality. A fixture exercises the code only.

Before ranking new designs, measure synchronized coverage and compare full observations with deterministic thinning of that same feed. Keep missing windows visible, compare decisions on shared watches and then compare the opportunity sets they generate. Only a reliable incremental improvement on fresh sessions, positive absolute stressed net and adequate natural participation would justify advancing a map. No account access, paid data, orders or unattended trading were used.
