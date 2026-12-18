# Model 8 · Why did the trades lose?

**Keep trading disabled.** One simulated Micro E-mini S&P 500 contract lost **$3,373.63** on $30,000 from January 2025 through December 11, 2026. The forecast expected +$934.63 after expenses. The actual trades lost $568.75 even before costs. Paying $3.72 per round trip added $2,804.88, or 83% of the final deficit. This is an error in how much profitable movement the model expected to capture. Cheaper execution alone would have been insufficient.

[Trade explorer](../artifacts/model8/report.html) · [Why it traded against a rejection](m8-direction.md) · [Debate](m8-debate.md) · [Predeclared plan](m8-plan.md) · [Reproduction](m8-run.md)

## The clearest failure

A trader might short after a failed push through resistance. Our model could instead buy if it estimated that the price would rebound. In the 2025 and 2026 fits a sharp move away from resistance, a longer hold below it and choppy price action could all **increase** the forecast for a long. The fitted terms for those moves outweighed the weak weight on the rejection itself. Clock, broader market and volatility terms often reinforced that decision. The [audit of the 90 predictors](m8-direction.md) shows exactly where the sign came from.

| Recent trades | Count | Net | Same entries and exits, conventional side |
| --- | ---: | ---: | ---: |
| Model agreed with setup | 224 | +$281.72 | +$281.72 |
| Model opposed setup | 530 | −$3,655.35 | −$287.85 |
| Of those conflicts, rejections alone | 217 | −$2,327.24 | +$712.76 |
| Of those rejections, buys at resistance | 121 | −$2,033.87 | +$1,133.63 |

The last two rows are subsets. Swapping just the direction of the 217 disputed rejections improves historical net by $3,040 at fixed fills. The same comparison favored the model by $1,715 in development. The relationship changed, so a blanket reversal rule would be hard to defend.

**Example from the explorer.** On December 9, 2026 ES approached the prior hour's high at 7,255.50 from below and entered the 7,255–7,256 band at 13:32:37 Eastern. By 13:35:10 it had reentered three times, spent 47.1% of the observed interval inside and finished the partial candle at its low. The model bought at 7,253 six seconds later for just $0.29 of projected net. Its stop at 7,241.25 triggered at 14:00:05. The delayed fill at 7,227.75 left a **$129.97 loss against $62.47 planned**. That day lacked the separate minute cross-check. This example was selected after the loss. It illustrates both a direction conflict and the risk of crossing a stop between observations.

## What happened to the losing trades?

Of 385 losses, **271 reached the stop**, 113 reached the time limit and one exited on a data gap. Only four became losses because of costs. A stop describes how a position ended. To assess whether the stop was premature, we followed every stopped path to its original deadline.

* The median stop came 28 minutes 15 seconds after entry. Only 14 stopped within five minutes. The median stopped position gained just 0.24 times initial stop distance at its best.
* 79 revisited the entry after the stop. Only 45 would have finished profitable at the deadline. Waiting exposed 155 to at least 1.5 times the original loss distance, including 92 at twice that distance. These counts can overlap.
* Holding all stopped positions to the deadline added $482.50 on fixed entries, with a worst loss of $536.22. Cutting losing positions after one minute instead reduced net by $1,063.75 across all outcomes because it also closed future winners.

The [path audit](../artifacts/model8/current-losses.json) and [prior-model diagnosis](m8-losses.md) show similar problems. Model 7 stopped out on 294 of 421 losses, and only 45 of those would have recovered by the deadline.

## Where did the money go?

| Reaction | Fills | Losses | Net after winners and costs |
| --- | ---: | ---: | ---: |
| Rejection | 238 | 125 | −$2,365.36 |
| Sweep | 188 | 97 | −$1,364.36 |
| Accepted break | 280 | 141 | +$142.15 |
| Retest | 48 | 22 | +$213.94 |

The [time breakdown](m8-clock.md) shows the last entry window, beginning 12:30 Eastern, lost money in every year. It lost $3,522.32 in the recent period. Trades with projected net of $1 or less lost $3,026.78. These classifications overlap with each other and with the direction and setup groups. They cannot be added together.

## Would different decisions have helped?

All rows below except the first are exploratory. Each reruns account limits independently. The stress column doubles entry and barrier delays and raises round-trip costs to $6.22 per contract.

| Recent account | Net | Stress net | What changed |
| --- | ---: | ---: | --- |
| Primary | −$3,373.63 | −$3,864.85 | Symmetric target and stop |
| [Wider stop](m8-risk.md) | −$2,232.80 | −$2,630.33 | 1.5× original risk distance |
| Two contracts | −$5,683.32 | −$6,743.56 | Original stop, same session budget |
| Wider stop and two contracts | −$3,914.74 | −$5,700.76 | Both changes |
| [Remove profit target](m8-targets.md) | −$1,253.84 | −$1,713.87 | Original stop and deadline |
| [Require setup agreement](m8-veto-plan.md) | −$548.51 | −$1,612.23 | Skip conflicts and allow a later signal |
| Avoid opposing broad trend | −$3,492.93 | −$4,111.68 | ES, NQ and Russell aligned against trade |
| Apply both filters | +$67.14 | −$900.33 | 0.75 trades per day |
| [Skip afternoon](m8-clock.md) | +$148.69 | −$452.56 | 1.03 trades per day |

Both filters together blocked trades worth −$4,043.65 net, then replacements cost $602.88. The account traded on only 256 of 484 dates, lost $296.06 in development and lost $1,138.37 in validation. Removing its two best recent dates leaves −$401.76. Simply following the setup on all original fills yielded −$6.13. Following the setup with independent daily limits yielded −$391.07. None of these comparisons qualifies an alternative.

## What we took from X

The [posts](m7-hiesinger.md) supplied hypotheses about expiry, whether a reaction holds and when to decline a trade. No post became a training label. The [rebuilt detector](m8-panel.md) has no option levels. This keeps the opportunity set identical for all forecast comparisons. The primary model estimates move size separately from the fraction of absolute movement favoring a long. It uses approach and reaction data, earlier visits, competing levels, moving averages, activity, related markets and volatility context. Its combined reaction and volatility inputs actually increased movement-weighted direction error versus the trend model on 35,735 recent resolved signals. The increase was 0.000172 with a 95% whole-month interval of 0.000014 to 0.000328.

* **Longer history.** [Repricing prior SPY books](m8-options.md) by spot and time, adding signed exposure and then changes reduced the ordinary loss to $2,430.50. Stress worsened to a $4,019.31 loss. No addition passed the [fixed requirements](m8-plan.md). Only 17 dates in 2026 had usable reactions with these maps.
* **Actual intraday snapshots.** The [source audit](m8-gex-research.md) found 68 cash-session dates. The early feed was about 15 minutes stale. Reported open interest did not change in 2,151,854 adjacent comparisons. The archive can show estimates changing as price, time and volatility change. It cannot identify new dealer positions. In [31 matched pairs](m8-snapshots.md), near a large same-day concentration versus farther away, the difference was −$0.08 per opportunity, with a 95% interval of −$15.63 to +$18.70. The test is inconclusive. Leave these additions out.
* **Expiry matters for interpretation.** Before the December 15 morning [SPY post](https://x.com/AndrewHiesinger/status/2132851121639321910), our largest absolute call-minus-put proxy was at 700 for December 18 expiry and 699 for same-day expiry. We could not verify the proprietary SPX-to-ES conversion. A handful of examples do not estimate accuracy.

## How much evidence is there?

| Period | Trades | Active / scheduled | Gross | Costs | Net | Net under stress |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 development | 1,307 | 616 / 749 | +$1,918.75 | $4,862.04 | −$2,943.29 | −$6,619.63 |
| 2024 validation | 425 | 212 / 249 | −$513.75 | $1,581.00 | −$2,094.75 | −$2,786.00 |
| 2025–26 through Dec 11 | 754 | 386 / 484 | −$568.75 | $2,804.88 | −$3,373.63 | −$3,864.85 |

The recent sample averaged 1.56 trades per scheduled date, with 98 idle days, 128 one-trade days, 148 two-trade days and 110 three-trade days. Median hold was 44 minutes 28 seconds. The account ended at $26,626.37. Realized drawdown reached $4,227.69. The 95% interval for mean daily net ran from −$14.02 to +$0.24. Only the resolved-order requirement passed out of nine. Annual participation fell short in 2023 and 2026.

The [ES tape](m2-tape.md) consists of irregular snapshots, usually three seconds apart. Fills use these prices at the MES multiplier. The system observes available updates between minute closes, with no evidence of executable quotes at every second. The separate [one-second check](m8-seconds.md) contains just 12 trades. The worst loss lacks both matching MES observations. Scheduled dates exclude shortened sessions and include days without usable signals. Training starts in 2020. Every annual fit ends the previous September, leaving the fourth quarter for thresholds. Earlier studies have used the same dates. The latest period is historical evidence, and no fresh forward test has been conducted.

**Next research priority.** Estimate whether a rejection will hold or fail using only evidence observed up to that moment. Require a fresh acceptance through the band for a continuation entry, then compare the extra information against simply waiting. Keep the ordinary setup as a control and measure any benefit on new dates. Increasing position size would magnify an unresolved forecast error.
