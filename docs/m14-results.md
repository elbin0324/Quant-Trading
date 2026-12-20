# V14 · Why the model lost after requiring positive forecasts

**Reject V14 for deployment.** It expected to earn $1.38 per trade and lost $4.45 on average. The 1,876 settled trades lost $8,356.22 after costs. A gap in the price feed makes one exit unpriceable. A separate replay using an independent minute close for that exit still lost $8,339.94.

[Trade inspector](../artifacts/model14/report.html) · [Original plan](m14-plan.md) · [Reproduction](m14-run.md) · [Independent verification](m14-verify.md)

## What changed from V13?

V13 reached the desired frequency by calibrating for activity. In [that test](m13-results.md), 53.3% of completed trades had nonpositive forecasts. V14 removed the activity objective entirely. It simulated a protected long and short at every confirmed level reaction, then learned to predict the difference from earlier history. The model needed a projected gross advantage above the $3.72 round trip. The threshold is fixed in advance and ignores today’s trade count.

The [24 predictors](m14-features.md) describe time, conditions relative to the prior US range, the gap, developing session drift, market breadth, volatility and the reaction itself. The [ridge model](m14-learn.md) trains on a half-hour sample and actual reactions. Only reactions trigger orders. Each calendar year uses previous years since 2020. The weighting reduces the influence of many overlapping observations from the same half-hour.

The main account starts with USD 30,000 and holds one simulated Micro E-mini S&P 500 contract at a time. Entries use [ES prices](m2-tape.md) sampled roughly every three seconds, with at least six seconds of delay. Volume uses completed minute bars when available. The strategy can act between minute boundaries during eligible futures sessions. There is no daily trade minimum, maximum or cooldown. The stop is bounded to 8–20 points and the normal deadline is two hours. It usually trades like an intraday system, with a median holding time of 119 minutes 54 seconds.

## Did it trade often enough?

| Period | Trades | Average per day | Zero days | One | Two | Three | Four or more | Days with 1–3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2021–Dec 11, 2026 | 1,876 | 1.27 | 655 | 316 | 234 | 140 | 137 | 46.6% |
| 2025–Dec 11, 2026 | 709 | 1.46 | 168 | 120 | 92 | 50 | 54 | 54.1% |

The full sample missed the requirement that most dates have one to three trades. The median was one and the busiest day had nine. The denominator includes 116 roll dates and 26 missing dates among 1,482 scheduled sessions. The [detector](m13-signal.md) supplied 40,618 eligible decisions. Of 4,849 approvals, 2,551 met an occupied account, 384 exceeded the remaining daily loss budget and 36 came after a data interruption. Of 1,878 orders, one canceled and one lacked an exit price.

## The main failure was directional

* **97.0% of trades were long.** The 1,820 longs lost $8,992.90 and 56 shorts gained $636.68. The model projected a $5.10 advantage over randomly choosing direction. It actually earned $1.14 less than a fair coin on the same entries. Signed prediction error was higher than a constant zero forecast. The [forecast study](m14-challenge.md) reports matched comparisons and uncertainty.
* **The level inputs mainly changed timing.** The full and market-only regressions preferred the same side on every event either one completed. Adding the nine level terms shifted the forecast by a median $0.42. That was enough to admit 958 extra proposals, of which 777 were buys after price moved down. Different orders also blocked different subsequent trades. The [account comparison](m14-learn.md) separates the two effects.
* **Fees amplified an existing loss.** Settled gross was −$1,377.50 before $6,978.72 of costs. Of 1,053 losing trades, 25 had a nonnegative gross result. Both protected sides lost on 272 entries. Reversing every side on the same entry list would still have lost $4,062.47. These matched results ignore changes in later availability.
* **Opposite signals never arrived in time.** All 2,544 subsequent approvals observed during ordinary positions agreed with the open side. Closing on a conflicting signal changed zero exits. A ten-minute exit improved the same trades by $2,300, with an interval spanning zero. Targets, trailing protection and removing the stop also lost money. The [execution study](m14-exits.md) shows the matched comparisons.

### Full model by year

| Main year | Trades | Settled net |
|---|---:|---:|
| 2021 | 240 | +$1,007.20 |
| 2022 | 592 | −$2,699.74 |
| 2023 | 134 | −$1,140.98 |
| 2024 | 201 | −$1,286.47 |
| 2025 | 357 | +$253.21 |
| 2026 through Dec 11 | 352 | −$4,489.44 |

### Full model by reaction

| Setup across all years | Trades | Settled net |
|---|---:|---:|
| Breakout | 594 | +$1,740.32 |
| Rejection | 612 | −$4,362.89 |
| Failed sweep | 272 | −$1,210.59 |
| Retest held | 243 | −$1,865.21 |
| Retest failed | 155 | −$2,657.85 |
| All setups | 1,876 | −$8,356.22 |

Selecting only breakouts after viewing these results would require a new test. The average daily settled result was −$5.64 with a 95% interval from −$13.06 to +$1.73 using 5,000 calendar-month resamples. Removing the two best dates leaves −$10,098.99.

## Independent account comparisons

| Decision policy | Base trades | Days with 1–3 | Base net | Stress net |
|---|---:|---:|---:|---:|
| Previous V13 | 2,670 | 72.0% | −$5,113.65 | −$9,992.21 |
| V14 full | 1,876 | 46.6% | −$8,356.22 | −$9,999.83 |
| Market inputs only | 1,562 | 41.2% | −$2,703.14 | −$6,089.78 |
| Clock only | 432 | 17.9% | −$3,805.79 | −$4,754.63 |
| Add lagged volatility indices | 1,743 | 41.7% | −$9,456.46 | −$10,000.34 |
| Follow reaction on V14 approvals | 1,885 | 47.7% | −$3,878.45 | −$10,002.04 |
| Fade reaction on V14 approvals | 1,714 | 44.1% | −$9,989.83 | −$9,958.37 |
| No cash limits, diagnostic | 2,029 | 44.9% | −$6,506.63 | −$10,439.19 |
| Exploratory continuation only | 0 | 0.0% | $0 | $0 |

Stress doubles entry and stop delays and raises costs to $6.22 per trade. Account reserves can prevent further orders. The [options study](m14-options.md) adds six Cboe indices, including live-era one-day implied volatility. It has no dealer gamma data. The team also [specified](m14-reaction-plan.md) a [separate model](m14-reaction.md) after seeing V14's preference for longs. It could follow a move or decline. Its [best gross forecast](m14-reaction-results.md) was $3.39, below the $3.72 charge. The penalty and threshold stayed fixed.

## What the data can establish

On January 19, 2024 the sampled ES feed froze after 15:09:02 Eastern. The primary account had already closed 973 trades and lost $3,220.81. The open trade never had another usable exit mark. [Settled results before the interruption](../artifacts/model14/settled.json) have no ending balance for this account. The full-period tables and dashboard show a hypothetical continuation using only known settlements. This affects the full, market, follow, fade and no-cash-limit policies in both scenarios. The [minute fallback](m14-exits.md) is a separate sensitivity check. A second long freeze in November 2026 led to a $564.97 simulated loss against a $103.72 plan.

The [secondary one-second sample](../artifacts/model14/seconds.json) produced 12 trades and +$527.86 using ES prices. Only ten trades had matching MES trade prices at both ends, giving +$152.80 on those ten. In 91.32 common hours the main tape took 20 trades and only four entries aligned across feeds. Four of the twelve one-second trades exited on gaps. No valid uninterrupted cash-session drift was available after the open in that sample. The evidence is too sparse to infer profitability.

**Keep the system offline.** The annual fits are chronological, but the same archive has informed repeated design choices. A credible next test needs fresh synchronized ES and MES quotes and trades, explicit contract identifiers, exchange timestamps, and a rule for halting on missing prices. Compare the next entry hypothesis against market-only and always-long controls on the same opportunities before considering more contracts.
