# Model 13 · What makes a level reaction a decision?

**The detector found 40,618 eligible reactions on 1,335 of 1,482 scheduled dates.** A typical scheduled date had 30 candidates before forecasting or checking whether the account was free. The [simulation](m13-results.md) counts a trade only after an order actually enters and exits.

## A break and a retest

Suppose ES rises from 5,000 to 5,006 when its typical minute range A is one point. The move back down to 5,002 confirms 5,006 as a swing high. Freeze the price band at 5,005.50–5,006.50. The next approach to 5,005.50 starts a watch.

* If ES reaches 5,004 before 5,008, record a **rejection**. Call it a **failed sweep** if the price first went strictly above 5,006.50.
* If ES reaches 5,008 first, record a **break**. This decision stands even if the price never returns.
* After that break, a fresh return to or below 5,006.50 starts a **retest**. Record a hold if ES reaches 5,008 first, or a failure if ES reaches 5,004 first.

The clock records the first observed crossing, including a jump beyond an entire band. A fast move can complete a visit on its first mark. A later order still pays the [entry delay](m13-exits.md). The [direction model](m13-learn.md) can choose either side. A break alone does not compel a purchase.

## Detecting a boundary

The [detector](../quant/m13_signal.py) uses sampled ES prices. Mirror the high example for a low. Set the original attack direction `d` to +1 toward a high and −1 toward a low. This sign stays fixed even when price returns to the broken level from the opposite side.

1. Calculate A from sampled true ranges over the preceding 20 complete minutes in the current uninterrupted segment. Drop the largest and smallest, average the other 18 and floor at 0.50 points. The [earlier swing notes](m12-swing.md) describe the history checks. Skip the first evening minute. Restart after a scheduled pause, an observation gap over ten seconds, an ES jump over 0.5% or 180 seconds without a change.
2. Follow alternating highs and lows. Replace a running extreme on a strict improvement and retain the first timestamp on ties. Confirm a reversal only after price moves away from that extreme by the larger of four A and four ordinary round trips in ES points, rounded up to a quarter point. Four times $3.72 divided by $5 per point rounds up to three points. Call the resulting distance H. Freeze H and the half-A band radius, also rounded up to a tick, at the extreme. The first leg supplies an origin. It cannot provide a test by itself.
3. Keep the latest confirmed boundary on each side until replaced or approached. Consume it on the first observed return to the near edge, including a jump through. An armed watch survives a new pivot. Resolve the watch at the first observed distance of at least H/2 from the level in either direction. Only a break arms the opposite-side test, using the same frozen prices. Each break permits one such test. The passage of time never creates a signal.
4. Stop watching at a tape interruption or segment end. For each decision require at least 1,845 seconds remaining in the scheduled segment. Require [quality checks](m5-quality.md) at every visit and confirmation already observed in that sequence. A later problem cannot invalidate an earlier decision. Exclude quarterly rollover windows and dates without a tape.

For each [published candidate](../artifacts/model13/offers.csv.gz), `s` is the first return and `base_trigger` is the initial confirmation. In stage 1, `visit_s` equals `s` and `trigger` equals `base_trigger`. In stage 2, `visit_s` is the later retest and `trigger` its resolution. Times are Eastern session seconds from 18:00 on the preceding date. The combination `date, s, d, stage` identifies a row. Multiple watches can resolve together. There were 67 additional candidates at already occupied decision timestamps.

## How many opportunities survived?

The [builder](../tools/m13_build.py) counts each stage before any position or account limits. The 2020 pilot examined opportunity counts before the 2021–26 scores. The overlapping one-second sample remains separate.

| Period | Dates with candidates | Break | Reject | Failed sweep | Hold | Failed retest | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2020 training | 192 | 1,674 | 1,824 | 624 | 940 | 572 | 5,634 |
| 2021 | 222 | 1,620 | 2,110 | 631 | 933 | 549 | 5,843 |
| 2022 | 230 | 2,339 | 2,497 | 943 | 1,378 | 769 | 7,926 |
| 2023 | 221 | 1,612 | 2,087 | 616 | 907 | 555 | 5,777 |
| 2024 | 230 | 1,700 | 2,252 | 702 | 950 | 571 | 6,175 |
| 2025 | 222 | 2,078 | 2,525 | 872 | 1,190 | 724 | 7,389 |
| 2026 through Dec 11 | 210 | 2,093 | 2,611 | 905 | 1,171 | 728 | 7,508 |
| **2021–26** | **1,335** | **11,442** | **14,082** | **4,669** | **6,529** | **3,896** | **40,618** |
| One-second check | 18 | 36 | 26 | 21 | 16 | 10 | 109 |

From 2021 onward, 116 dates fell in rollover windows, 26 lacked a tape and five had observations but no qualifying reaction. Of 30,593 initial contacts, 164 never reached either confirmation price before the tape stopped or broke and 226 resolved too late. That left 30,203 initial decisions before quality checks. Of the breaks, 904 never returned. A further 10,542 retest visits included 57 unresolved and 55 late, leaving 10,430 retest decisions. Quality checks removed 15 rows across both stages.

Median time from the relevant visit to the decision was 201 seconds. The 228 decisions on the visit mark were 176 breaks and 52 failed retests. In 13,776 of the 30,193 eligible stage 1 decisions, the first return came more than 30 minutes after the pivot. The median gap from break to retest visit was 307 seconds. The longest was 67,918 seconds, almost 19 hours. A watch can therefore refer to much older market conditions. The detector makes no assumption that resting orders survived that long.

## What the model sees

* **Fifty geometry inputs.** Direction, stage, pivot A and current A join the 31 [swing fields](m12-swing.md). The original attack, pullback and return end at the first visit. Response fields run from the current visit to its confirmation. `g_decision` is +1 for a break or hold and −1 otherwise. The mechanical comparison follows `rule = d × g_decision`. A same-mark response has zero elapsed time, movement, efficiency and dwell shares. Its high and low both equal the observed offset.
* **Fifteen of those fifty inputs are new.** Four fields describe the fraction of the two-hour horizon available before the planned close, whether the visit reached the exact level or crossed it, whether a sweep failed and whether confirmation was immediate. Five measure the seconds from a break to its retest, largest extension from the level in pivot A, speed and efficiency from that extreme back to the band, and a jump through the opposite edge on return. They are zero in stage 1. Six describe 15-, 30- and 90-minute trends and availability. Compare the current price with the exponentially weighted mean of the last marks at or before each whole minute lag. Give weights a half-life of half the lookback. Orient by `d` and divide by current A times the square root of lookback minutes. Require uninterrupted history for the full lookback.
* **Forty-three [context measurements](m12-context.md)** add earlier tests, price, nearby references, clock, published volume bars and peers. Relative volume was available at 36,378 decisions, NQ at 40,568, RTY at 36,712 and VIX at 9,766. The shifted reference map stays out of the model. Including the current stop distance brings the total to 94.

## Causality checks

Run `python -m unittest tests.test_m13_signal` with the research dependencies. The [controlled tests](../tests/test_m13_signal.py) cover mirrored paths, fractional thresholds, exact jumps, long waits, simultaneous resolutions, missing confirmations, interruptions, timing, quality and replay through each decision.

On the private archive we also selected the first and last date with candidates in each year from 2020 through 2026 and every one-second date with candidates. At each unique trigger we cut the raw tape through that mark, kept minute bars ending at least two seconds earlier and recomputed the detector, quality checks and full context. All earlier rows matched exactly across 395 cutoffs on 14 main dates and 109 on 18 one-second dates. These checks cover 7,105 and 482 row comparisons respectively, including repeated earlier decisions. They cannot establish original data publication times or recover prices between samples.
