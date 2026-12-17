# Model 4 · Can an S&P 500 level reaction pay for entry and exit?

**Keep this prototype offline.** The simulated USD 30,000 account finished at $30,612.45 after 415 trades in its final test. One extra tick on each fill would have left $29,574.95. No candidate cleared the earlier validation criteria. The default blend remained in the study to measure how it behaved.

[Review trades](../artifacts/model4/report.html) · [Trade ledger](../artifacts/model4/final.csv) · [Original plan](m4-plan.md) · [Frozen decision](m4-selection.json) · [Reproduce](m4-run.md)

## What it actually traded

The system watches ES for contact with a known support or resistance zone and simulates **one Micro E-mini S&P 500 contract (MES)**. The map draws on session extremes, swings, previous days, prior volume concentrations, VWAP, opening ranges, round prices, simple and exponential moving averages, and available SPY options concentrations. A stronger reference owns an overlapping price. Several nearby averages can add only one vote. The detector freezes the band on contact and records competing references.

There is no trade for approaching a level. The [detector](m4-touch.md) requires five or more consecutive observations over at least 18 seconds beyond one edge, sufficient extension and a prior separated approach. It distinguishes rejection, sweep, failed break, sustained break and a break followed by an observed return and fresh confirmation. It measures the forming candle without waiting for it to close. Up to 90 completed minutes describe previous probes at the same prices. Their direction, wick, body, close, penetration, retreat, dwell, pace, volume and follow-through enter the evidence. The model sees summary features of that history. The dashboard shows the individual visits.

The [full predictor](m4-learner.md) uses 199 features, including cross-market moves, volatility, lagged Nasdaq futures flow, VIX, the previous volatility curve, options availability and post-release clocks. It estimates the net dollars for each feasible [exit plan](m4-exits.md) with regularized regression and boosted trees. Calibration shrinks the raw forecast toward the historical mean when earlier predictions have been unreliable. A [second model](m4-challenge.md) estimates gain and loss probabilities and sizes for related past situations. Their mean must be positive after costs. The highest eligible estimate wins. The system can skip the whole day.

**The two predictors disagreed on all 415 entries.** Similar past situations suggested +$4.12 per trade on average, the calibrated predictor suggested −$2.39 and their average was +$0.87. Calibration retained only 17–22% of the timed plan's raw changes during the final years. The historical comparisons drove the positive estimates. Every final entry was a breakout using a protective stop and a time exit. This version did not demonstrate a viable rejection, retest or scalp strategy.

| Final behavior | Result |
| --- | ---: |
| Observed dates / scheduled full sessions | 470 / 484 |
| Sessions with zero, one, two or three trades | 243, 117, 74, 50 |
| Average per scheduled session / active session | 0.86 / 1.72 |
| During US cash hours / outside | 412 / 3 |
| Median holding time | 62 min 2 sec |
| Winners after costs | 44.8% |
| Gross / modeled round trips / net | $2,156.25 / $1,543.80 / +$612.45 |
| Net per trade / per scheduled session | +$1.48 / +$1.27 |
| Worst session / maximum closed-equity decline | −$268.66 / −$1,862.75 |
| 95% interval for mean daily net including idle dates | −$8.18 to +$12.50 |

The confidence interval resamples 24 calendar months 5,000 times. It holds the fitted rules fixed and cannot account for repeated research on these dates. Drawdown is 6.21% of starting capital and excludes intratrade losses. Unobserved scheduled dates count as zero. The simulator caps activity at three entries per day with a five-minute cooldown and no concurrent positions. A loss can exceed the risk estimate, including the planned daily limit. Margin, financing, tax, currency conversion and broker liquidation are outside the experiment.

## Where the apparent gain came from

| Period or stress | Trades | Net USD |
| --- | ---: | ---: |
| 2025 | 278 | +1,088.34 |
| 2026 through December 11 | 137 | −475.89 |
| Combined, standard delay and $3.72 per round trip | 415 | +612.45 |
| Double entry and stop delay | 414 | +558.67 |
| $6.22 per round trip | 415 | −425.05 |
| Higher cost and double delay | 414 | −476.33 |

April 2025 contributed $1,861.08. All other months together lost $1,248.63. Removing the best day leaves just $108.64. Three trades outside cash hours contributed $328.84, too few to estimate an overnight advantage. The margin over baseline costs is **0.59 MES ticks per fill**. The strategy passed the sample size, resolved orders and drawdown checks. It failed annual consistency, stress and statistical precision.

### Does a previous visit matter?

After seeing the results, we split the executed trades by whether a qualifying probe of the same prices had been recorded in the available 90-minute window. The dashboard's **Earlier tests** breakdown reproduces this split. No prior probe means none observed under the rule, even when the historical window is short.

| Session year | No prior test, trades | Net USD | Earlier test, trades | Net USD |
| --- | ---: | ---: | ---: | ---: |
| 2021 | 0 | 0.00 | 0 | 0.00 |
| 2022 | 94 | +945.32 | 88 | −1,779.86 |
| 2023 | 16 | −243.27 | 8 | −378.51 |
| 2024 | 54 | −995.88 | 65 | −171.80 |
| 2025 | 89 | +1,407.67 | 189 | −319.33 |
| 2026 through December 11 | 38 | +936.14 | 99 | −1,412.03 |

The last two years show +$2,343.81 on 127 entries with no prior test against −$1,731.36 on 288 with a prior test. In 2024 the first group lost more, even with fewer trades. This retrospective split cannot establish that removing repeat tests would work. Changing the rule would free later signals, and time of day, volatility and prior data gaps can all affect the observed history. Leave this question for a new sample.

### What if the exit had changed?

| Exit substituted | Same eligible entries | Timed net | Alternative net | Difference |
| --- | ---: | ---: | ---: | ---: |
| Scalp target | 249 | −$593.78 | −$638.78 | −$45.00 |
| Structure target | 179 | −$970.88 | −$785.88 | +$185.00 |
| Trailing protection | 415 | +$612.45 | +$202.45 | −$410.00 |

Every row fixes the original entries, including delayed price. A nearby obstacle or risk cap can eliminate a bracket. Comparing different rows directly confounds exits with entry selection. This exercise ignores changes in subsequent eligibility. With the original exit, 187 stops lost $15,010.64 while 228 time exits netted $15,623.09. In 110 trades the realized loss exceeded the stop-based estimate. One exceeded the $120 planning limit.

### Two trades worth replaying

These are deliberately the largest gain and loss. The observations describe what the models saw and cannot establish what caused the move. Times are Eastern.

* [November 20, 2025, 11:15:13](../artifacts/model4/report.html#trade=2025-11-20/62113/clock&policy=blend). Lagged SPY call and put concentration projections overlapped at 6,735.25. They shared a vote. ES touched the band at 11:14:28 and held below it for 21 seconds before confirmation. Sampled travel after contact was entirely downward. Activity increased to 1.64 times its approach rate. The signal was 6,730.50 and the simulated short filled six seconds later at 6,729. The time exit at 6,610 earned $591.28 net. The 18 trades with an options wall in their zone earned $593.04 combined. This one move explains almost all of that amount.
* [March 11, 2026, 09:48:23](../artifacts/model4/report.html#trade=2026-03-11/56903/clock&policy=blend). Prior cash volume peaked near 6,786.50 with a five-minute swing and several moving averages nearby. An earlier probe from below at 09:23:53 spent 39 sampled seconds in the zone. Its minute had 1.48 times normal volume and closed 0.25 points below the level. Two bars later price was 2.50 points above it. This time the downward break had only 41% path efficiency and 0.98 times the approach activity. The simulated short filled at 6,783. The protective stop at 6,799.75 triggered at 10:00:37. The next eligible mark at 10:00:40 was 6,807.25. Planned risk was $88.72 and the loss reached $124.97.

## What the other rules showed

Each cell gives **closed trades / net USD**. Development, validation and the final comparison start with separate simulated $30,000 accounts. The clock benchmark reached its balance floor in the development run. The dashboard's 2024 slice instead follows the continuous 2021–24 account, so that benchmark has already stopped there.

| Rule | 2021–23 development | 2024 validation | 2025–26 final |
| --- | ---: | ---: | ---: |
| Equal blend | 206 / −1,456.32 | 119 / −1,167.68 | 415 / +612.45 |
| Calibrated full predictor | 6 / +45.18 | 3 / −69.91 | 5 / −39.85 |
| Historical comparisons | 843 / −3,795.96 | 350 / −375.75 | 964 / −2,932.33 |
| Both positive | 0 / 0 | 3 / −69.91 | 1 / −108.72 |
| Opening pullback | 486 / −2,379.17 | 133 / −1,792.26 | 340 / −911.05 |
| Uncalibrated above $6 | 243 / +489.79 | 149 / +431.97 | 178 / −458.41 |
| Chart refit | 0 / 0 | 0 / 0 | 0 / 0 |
| Every eligible timed setup | 1,639 / −10,012.08 | 700 / −2,491.50 | 1,386 / −7,083.42 |
| Cash breakout or retest revision | 356 / +979.43 | 234 / −276.73 | 325 / −169.00 |

The [design debate](m4-revision.md) produced one revision before validation. Its development gain did not persist. Even the raw diagnostic that gained in both earlier periods lost $58.24 across 2021–24 at the higher cost. No rule earned promotion. The [paired forecast analysis](m4-forecasts.md) found no reliable improvement from adding wider context to the chart model across 102,908 possible exits. A separate [five-minute diagnostic](m4-followthrough.md) on 33,810 complete reactions improved estimates of whether price would travel another typical minute's range. It did not reliably predict which side would get there first.

## What this history can establish

The [main source](m2-tape.md) contains 45,774,763 irregular ES observations across 1,668 available sessions. Most arrive about three seconds apart. The engine can process fresh observations every second. It never inserts prices to fill the gaps. The [2019 minutes](m3-sources.md) supply prior context. An [earlier minute study](m3-minute.md) starts May 6, 2019. The Model 4 subminute study uses 2020 for initial training and calibration, then forecasts every half-year from 2021 using only earlier data. Earlier projects already used these years. The final period is a chronological simulation, with no independent forward record.

ES drives signals and supplies the main fill proxy. The simulator waits at least six seconds for entry and three after a stop trigger. A target needs a sampled trade one tick through the limit. The [expense assumptions](m4-data.md) include $1.22 fees plus $2.50 modeled friction. A separate one-second check covered 425,244 ES observations across 22 partial dates, with 371,498 matching MES marks. Only four default entries closed on both series. Both totaled +$265.12. That small match says little about execution quality. No multi-year MES bid/ask history was available. VIX, options projections and flow classifications also have [coverage and timing limits](m4-run.md#market-inputs-and-their-limitations). The options inputs cannot identify dealer positioning or live gamma exposure.

The [parity check](../tools/m4_parity.py) used cached decisions, reconstructed plan choices including abstentions and replayed the ES path. All 8,384 selected attempts across nine rules matched the two ledgers. The [offline verifier](../quant/m4_verify.py) checks release hashes, fit cutoffs, constraints and ledger arithmetic. Neither establishes real-world fill quality.

**Next evidence needed.** Preserve this result and collect synchronized, dated ES trades and MES bid/ask updates with sizes and receipt times. The optional [paper recorder](m4-capture.md) and [quote check](m4-run.md#optional-measurement-of-new-quotes) support this step. Assess execution at order arrival, report stale or missing quotes, then use future sessions for a new test. Repeatedly changing the rules on this archive would erode the value of the comparison. No orders, paid subscriptions or broker connections were made for this study.
