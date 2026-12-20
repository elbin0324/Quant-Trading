# V18 · What is paying for the trade?

**One attractive result disappeared on two different sets of dates.** The discovery sample favored holding through the first adverse move. Both follow-up samples favored exiting earlier. Even the preferred early exit lost money on each repeat. Our decision is to keep the first move out of the new position and test for a recovery before entry.

[Research protocols](m18-plan.md) · [Interactive evidence](../artifacts/model19/report.html#pilot) · [Mathematical argument](m18-principles.md) · [Independent checks](m18-verify.md)

## Challenge the apparent success

Start with each eligible one-second ES approach to an already confirmed swing. Use the first available ten-minute observation window and reserve its full length before observing the outcome. Follow the approach on one MES-equivalent contract. Compare leaving on the first observed boundary plus delay, subject to the ten-minute deadline, with holding to that deadline regardless of the path. Both pay $3.72 at six seconds or $6.22 at twelve. All figures below are net US dollars. These are opportunity sums marked on ES, with no funded-account filter. They cannot establish a return on the $30,000 account.

| Sample | Dates | Nonoverlapping entries | Base early | Base hold | Stress early | Stress hold |
|---|---:|---:|---:|---:|---:|---:|
| March–April 2026 pilot | 20 | 72 | +117.16 | +789.66 | +123.41 | +770.91 |
| December 2023 repeat | 4 | 20 | −160.65 | −228.15 | −198.15 | −254.40 |
| July 2026 repeat | 12 | 111 | −717.92 | −1,084.17 | −937.92 | −1,287.92 |

The pilot gained even after removing the two strongest dates. A [second price source](m18-source.md) supported the sign of the result on the same 83 original opportunities, including overlapping visits. But [interim risk](m18-risk.md) rose from a worst observed $119.97 to $223.72 on the 72 nonoverlapping trades. The 95% date-resampling interval for the ordinary ten-minute daily mean was −$1.59 to +$83.23. Sixty-nine of 72 holds had at least one second with no observation. Market risk can be larger than the marks reveal.

On all 83 [pilot contacts](m18-hold.md), holding past the adverse boundary improved net by $741.25 and holding past favorable crossings gave back $83.75. This explains the result after the fact. We could not have selected only the recoveries when the orders went in. On July's 111 nonoverlapping visits the corresponding effects were +$21.25 and −$387.50. The [new detector runs](m18-repeat.md) and [source checks](m18-ticks.md) use disjoint dates from the pilot. Earlier versions had examined those periods for other questions.

## Could execution alone explain a trading edge?

* **Posting instead of crossing.** In [259 dated MES sessions](m18-passive.md), 2,179 supported orders met the posting conditions. Assume strict trade-through forces a fill at our limit, while exact touches may go either way. The 752 mandatory fills improved their entry by $8,315 compared with immediate orders. The same paths would have lost $8,302.50 gross entering immediately. Only $12.50 gross remained, before $1,857.44 of costs. Even keeping only profitable uncertain fills left **−$333.97** at $2.47 per trade. Fees alone allow up to +$698.53. The primary bound describes these observations and these assumptions. Its [whole-date uncertainty](m18-attribution.md) includes gains on other samples. Neighboring prices did not establish a unique edge at the chosen level.
* **Faster price discovery in ES.** In [380,406 paired seconds](m18-persistence.md) there were 120,278 uninterrupted nonzero same-sign ES–MES price differences. Only 31 lasted to age six seconds, and nine of those could have paid $3.72 by reverting exactly to parity, even granting the best entry in each run. None lasted twelve seconds. Gaps in observation break these runs. Allowing resets gives 188 potentially profitable six-second cases and tests a different premise.
* **Common market movement.** On [74 contacts with exact paired endpoints](m18-basis.md) at the ordinary delay, MES gross was $712.50. The ES component accounted for $688.75, with $23.75 from movement in the difference. Costs were $275.28. Nine other contacts had an unknown endpoint. Two dates generated $411.40 of the $437.22 net. No hedge, queue position or simultaneous executable price was observed.

**Decision.** Keep the distinction between directional movement, a price concession and the cost of immediate execution. The [protected V19 proposal](m19-plan.md) is a prospective hypothesis. These results justify no automatic trading, unprotected holding period or size increase.
