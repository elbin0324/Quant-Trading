# V20 · Should we rebuild the strategy?

**Replace the way the system measures a level and its response before fitting a new trading rule.** Preserve the historical ledgers, the order simulator and the existing strategy as controls. Keep the USD 30,000 account simulated. A small positive backtest can disappear inside one tick of execution error.

[Interactive report](../artifacts/model20/report.html) · [Review plan](m20-plan.md) · [Reproduction](m20-run.md) · [Source periods](m19-data.md)

## What we got wrong

V19 retired each pending level on the first return into or through its zone, before quality and eligibility checks. The system could describe nearby price history, but it could never observe a completed second approach to that same confirmed level before its first visit. Of 29 observed recovery opportunities, four had a visible prior response and **all four included the original pivot**. A feature called prior response could end up measuring formation. This is a poor design for learning repeated rejections, exhausted support and a breakout that holds on a retest.

The new [episode tracker](m20-levels.md) keeps the original pivot, confirmation time, test zone and level identity. It requires departure before counting another visit. It records approach side, volume, prints, wicks, close, penetration, time and any simultaneous contacts at other registered levels. It does not rank nearby references. It distinguishes an actual visit from a jump through the zone. The demonstration includes two overlapping levels, two rejections with different wicks and volume, a break and a return from above. Completed responses are available only to later decisions. Concurrent levels share transactions. Counting those as two independent signals would overstate the evidence.

These mechanics have been tested on invented paths only. The nine level records share five arrival times. All seven completed responses ended after 1.42 seconds, well before even the six-second simulated entry delay. The tracker does not select the most profitable level, alter the frozen strategy or place orders. Moving averages, previous highs and lows, volume and order book context remain candidate explanations. Choosing a level after seeing which one worked would corrupt the test.

## Where activity disappeared

There are two separate problems. The [2021–26 study](m16-learn.md) produced 30,188 first visits on 1,335 of 1,482 scheduled dates. The full ten-minute **dollar** model cleared its $3.72 cost on just 27 visits over 20 dates. Its funded account made 23 trades and lost $270.56. All approvals in the six learned variations followed the incoming move. Those approvals used dollar regressions. The separate rejection classifier vetoed 272 of 529 V15 proposals. Rejections occurred on 38.2% of skipped proposals and 38.9% of retained proposals.

In the [shorter ES samples](m20-eligibility.md), the later recovery rule found 221 contacts. Reserving non-overlapping time left 203. It lost 147 to missing seconds, 24 to a move through the favorable boundary first and three to timeouts. Only **29 recoveries on 16 of 36 partial dates** remained before checking MES or money. Even allowing overlapping contacts would give 35 inspections on 18 dates. One hundred and thirty-four interruptions lasted only one second. The detector tolerates short gaps during formation, then requires an uninterrupted sequence during recovery. Only three recoveries had a complete 15-minute average.

These are different samples, different observation clocks and different rules. The 29 opportunities are not trades. The clock exercise cannot estimate full-day activity or profit. One-second monitoring can run between transactions. It needs separate evidence of whether the feed is healthy and quiet, stale or unavailable.

## What the machine learning actually ranked

We reused the earlier-year V16 fits and paired positive and negative examples within each evaluation year. The AUC is the probability the positive example ranks higher, counting ties as half. Each column uses the same published rejection score. Only the first task was its training label. Ten of 30,188 contacts have unknown classification outcomes.

| Inputs | Rejection vs rest | Rejection vs break | Either hit vs expiry | Brier loss on original task |
|---|---:|---:|---:|---:|
| Geometry | .5843 | .5521 | .6137 | .24528 |
| Add ES structure | .5846 | .5515 | .6157 | .24528 |
| Add volume and peers | .5848 | .5513 | .6165 | .24531 |

The full model’s original ranking pairs split into 22,655,689 rejection–break pairs and 15,749,634 rejection–expiry pairs. In follow-up arithmetic, comparisons with expiry contributed **64.3% of the excess correct rankings above chance**. These pairs reuse observations. AUC against breaks is conditional on a future crossing and cannot itself select a trade. The highest versus lowest score fifths had 61.2% versus 40.6% rejections, but expiry fell from 32.2% to 12.5%. Average gross following the move ranged from −$0.39 to +$0.89 across all five groups. None covered $3.72 on average in either direction. The groups are retrospective and can contain overlapping visits.

This explains how an informative chart score can coexist with a weak dollar model. It does not rule out a better payoff forecast. A future model should estimate the chances and timing of a rejection, break or unresolved test separately, then value the two sides against actual available prices. Keep the option to stay flat. Compare against the existing geometry alone, with the same exit, costs and observation coverage. [Forecast data](../artifacts/model20/forecasts.json) · [Calculation](../quant/m20_forecasts.py)

## What survived the portfolio comparison?

We reconstructed 8,178 priced rows across 15 policies and two execution assumptions. The same market visits recur across policies. The [paired whole-month experiment](m20-plan.md) used 72 months and 20,000 shared draws, including idle dates, with a one-sided simultaneous multiplier of 2.5714. Of the 28 series with variation, zero had a positive lower bound. One inactive policy contributed two zero series. This exploratory calculation misses earlier strategy searches and any dependence across months. It does not prove that an edge is impossible.

| Wider target with V15 approvals | Base | Stress |
|---|---:|---:|
| Fills | 510 | 509 |
| Total net | $1,714.05 | $406.52 |
| Net without 2022, decisions fixed | −$67.75 | −$711.53 |
| Net since 2025 | −$553.98 | −$1,162.76 |
| Net per scheduled date | $1.16 | $0.27 |
| Simultaneous 95% lower limit per date | −$1.44 | −$2.08 |

This policy had the best minimum total across both scenarios. Its roughly three-second historical marks were ES proxies with MES dollar value. Its base book made one to three trades on **161 of 1,482 dates**. No historical V16–17 scenario exceeded 250 dates in that range. The three positive stress totals averaged 0.775, 0.639 and 0.021 MES ticks per trade. At fixed orders an extra tick of friction per round trip exceeds each entire profit. This sensitivity assumes unchanged routing. [Full comparison](../artifacts/model20/selection.json)

Raising frequency or leverage alone has already failed as an explanation. [V14](m14-results.md) averaged 1.27 fills per date and lost $8,356.22 on its priced positions, with one unknown exit. [V9](m9-results.md) tested three contracts and dynamic management. Its two best trades earned $4,927.68 against a five-year net of $3,183.96. An adaptive exit can make sense once the entry and its economic payoff are observable.

## Why the timing and risk checks matter

- A settlement tag in the old shared dashboard hid the cause of an exit. Of 521 original V15 base trades, 196 were stop-triggered, 148 target-triggered and 177 deadline-driven. Their respective net totals were −$10,276.62, +$9,545.69 and +$1,571.56. Two triggers occurred before the delayed entry. These labels explain a trade’s history. They cannot establish what removing the stop would have done. The original cash of +$840.63 is unchanged. A gap can override the scheduled deadline. The historical simulator uses a recovery mark for liquidation when available, which cannot establish the price of an actual fill.
- A [second price source](m20-context.md) disagreed with sampled barrier timing on 57 of 226 checkable V16 full wider-target fills, and 86 of 384 checkable wider-target fills using V15 entries. Alternate minute extremes cannot supply the missing order of events or fill prices.
- [Adverse marks](m20-risk.md) matter between cash settlements. V17 breadth under stress crossed the $300 daily loss budget twice intraday and never on settled balances. An order submitted with $120 planned risk can lose more.
- [Receipt audit](m20-execution.md) and [adversarial examples](m20-adversarial.md) show that even a one-second close can miss a stop. Receipt, decoded availability, simulated arrival and exchange time answer different questions. A quiet second is ambiguous without evidence of stream health. A stop seen in a packet does not establish a fill.
- A challenger can skip a losing order because it lacks capital **and** because the quote did not confirm. The account now records both causes. [Economics](m20-economics.md) separately reconciles midpoint movement, spread, fees and stress adjustments. Skipping spread alone can improve a comparison with zero directional value.

## Next experiment and disagreement

The strongest case for an immediate new strategy is the disappearing retests. The strongest objection is that retention creates more observations on a feed that already erases short-lived moves. Optimizing the entry and changing the clock at once would obscure which change helped. The group kept the historical rule and added separately testable measurement, episode and risk components.

1. Predeclare a collection pilot with matched expiries, ES trades, ES quotes and MES quotes, sequence and health evidence, clock error, actual batch availability and a log of each decision. The two existing recorder modes cannot capture all three together. Check [data options](m19-data.md) and rights first. No purchase, new subscription or brokerage action was made.
2. Advance health checks and deadlines every second. Let actual released trades update structure and fresh quotes monitor protective levels between boundaries. Reproduce each live observation from just the information released by then. Preserve unknown intervals and flag ambiguous ordering. Withhold a full account result when plausible paths disagree. Require as-of replay parity and assess usable independent dates before choosing sample size.
3. Compare MES confirmation with using the ES book at the identical recovery. On 20 of 29 recorded ES recoveries, the last trade landed exactly on the threshold. If both markets share the same one-tick book, the side of the last ES trade can determine confirmation at that threshold. Count disagreements. On the same eligible windows inspect signed MES midpoint movement at fixed future clocks separately from fees, funded cash and variable holding times.
4. Freeze the setup, forecast transformations, competing-level attribution, stop, holding rule and stress costs before a later untouched evaluation. Compare models with and without prior completed responses on the same deduplicated opportunities. Treat the first-visit policy and cash as separate benchmarks. Record whether prices had already departed before order arrival. Never select an entry based on future survival. Include zero-trade dates and show missing dates separately. Require support for a positive absolute and incremental delayed payoff and report how often one to three entries occur naturally. Keep any trial of partial exits or trailing stops on matched entries with a separate funded replay. No daily quota.
5. V16 already used lagged VIX and peers where available. [Prior SPY level examples](m15-andrew.md) suggest testable ideas. Intraday option walls require time-stamped, as-of inputs, an explicit dealer-position assumption, expiry and strike mapping and a defensible SPY or SPX to futures conversion. The current inputs do not establish those facts. No social call, inferred gamma sign or magnet assumption drives this prototype.

That future test remains open. No existing result qualifies for a real-money order.
