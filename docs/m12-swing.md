# Model 10 · Does the second attack look stronger?

The [swing detector](../quant/m12_swing.py) recorded **223,677 first returns** across 1,335 dates from 2021 through December 11, 2026. A return means the first observed approach back to the price area of a previously confirmed high or low after moving away. In 3,188 cases the very first returning mark was already through the opposite edge. All of them enter the comparison.

The question at that instant is whether to follow the approach, trade a reversal or stand aside. A second top or bottom would only be apparent later. Waiting for one before creating the example would omit the breakouts that immediately ran away.

## Reconstruct a first return

1. Use sampled ES marks through the decision. Begin after the first evening minute and at least 20 uninterrupted minutes of observations. Calculate A from the preceding 20 whole minutes of sampled true ranges, including the preceding close where available. Drop one highest and one lowest range, average the remaining 18 and apply a 0.50 point floor. Time buckets use the observed timestamps. No high or low from the current minute enters A.
2. Follow alternating extrema. A move of at least the larger of one point and 1.5 A away from the running low starts an upward leg. Reverse the signs for a downward leg. A new high during an upward leg replaces the candidate high. An equal price keeps the first timestamp. Freeze A at each candidate extreme. Confirm a high when price retreats at least the same prescribed distance using that high's frozen A. That mark also starts tracking the next low. Mirror these rules for lows. The first leg's origin seeds the detector and has no prior attack to compare.
3. Keep only the latest confirmed high and latest confirmed low. Give each a band of radius 0.25 A rounded **up** to a quarter point with a one-tick minimum. On a return from below, use the first mark at or above the high's near edge. On a return from above, use the first mark at or below the low's near edge. Consume the level once and allow at most 1,800 seconds from the original extreme, including the confirmation time. Later oscillations need a new confirmed extreme to qualify.
4. Assign direction `d = +1` for an approach to the high and `d = −1` for an approach to the low. The first return at second `s` is stage 0. The prior attack runs from the preceding opposite extreme to the confirmed pivot. The pullback runs from the pivot to the furthest intervening mark away from it, taking the first occurrence on a tie. The current attack runs from that mark to `s`. Its starting mark can still be an unconfirmed turn.

Session seconds start at 18:00 Eastern on the previous day. Reset on a gap over ten seconds, a price jump exceeding 0.5%, at least 180 seconds without a change or a scheduled break. Through June 25, 2021 the schedule has a 16:15–16:30 pause. Require at least 645 seconds left in the open segment at first return. The [panel builder](../tools/m12_build.py) uses full scheduled dates, skips rollover dates and applies the [ES quality checks](m5-quality.md) as of each decision. An invalid first return removes its entire episode. An invalid later check removes only that check.

## Two mechanical entry rules

**Compare the attacks at first return.** Divide each leg's net progress by A times the square root of elapsed minutes to measure speed. Efficiency is net progress divided by the sum of absolute changes. Follow `d` if both measures improve over the first attack. Take `−d` if both decline. Pass on conflicting readings or ties. For speed ties compare squared tick distances times the other leg's duration exactly. The public `g_speed_change` is the speed difference divided by the sum of the speeds. The `g_eff_change` field is the difference in efficiency. From 2021 onward this rule proposed **80,079 follows, 73,530 reversals and 70,068 passes**.

**Wait for confirmation.** In a separate control, act on the first run of at least five consecutive marks spanning at least 18 seconds strictly beyond the same edge. A mark on either edge resets the run. A straight-through contact can start it. Holding beyond the far edge is a break in direction `d`. Holding back outside the near edge is a rejection in direction `−d`. A rejection can occur before a second test of the exact pivot price. These labels describe the observed path through the decision and say nothing about its subsequent profitability.

A confirmation at exactly `s + 120` qualifies. Otherwise the first observation at or after that time is a timeout. This control passes on timeouts. An interruption, a missing endpoint, 30 unchanged seconds at the check or a failed quality screen can leave no later decision. The original opportunity stays in the sample. Both clocks share the deadline `s + 600`. A later decision uses up part of the available holding time.

| Sample | First returns | Break | Rejection | Timeout | No check |
|---|---:|---:|---:|---:|---:|
| 2020 training | 32,040 | 7,578 | 18,599 | 5,588 | 275 |
| 2021 | 36,028 | 6,892 | 21,551 | 7,185 | 400 |
| 2022 | 40,314 | 9,876 | 23,294 | 6,948 | 196 |
| 2023 | 34,920 | 6,304 | 20,796 | 7,337 | 483 |
| 2024 | 36,808 | 6,960 | 21,902 | 7,484 | 462 |
| 2025 | 38,599 | 8,792 | 22,691 | 6,792 | 324 |
| 2026 through Dec 11 | 37,008 | 9,293 | 21,265 | 6,313 | 137 |
| **2021–26** | **223,677** | **48,117** | **131,499** | **42,059** | **2,002** |
| Separate one-second sample | 651 | 154 | 393 | 104 | 0 |

The near edge takes much less movement to cross back through than the far edge takes to clear. The larger number of rejections by itself provides no estimate of direction after delayed entry. Overlapping opportunities can compete for the same trading capital. See the [shared test plan](m12-plan.md) and [one-second sensitivity check](m12-seconds.md).

## Did the rule pick the better side?

**Fading weaker attacks earned about eight cents gross per proposal against a $3.72 round trip.** That was the only positive gross average among the directional groups below. Following a stronger attack and trading in the direction of a confirmed break both lost money even before expenses.

The [additional comparison](../tools/m12_swing_check.py) keeps the entire 2021–26 population regardless of whether earlier losses would have exhausted the account's risk budget. It prices both sides of each protected position from the correct delayed entry, including the delay **after** a later confirmation. A fair coin earns the midpoint of the long and short gross dollars because each side can stop at a different time. The advantage over the coin is the proposed side's gross minus that midpoint. All amounts are mean USD for one MES. Brackets show 95% whole-month intervals for that advantage.

| Decision and side tested | Count | Gross | Advantage over coin | Net | Stressed net |
|---|---:|---:|---:|---:|---:|
| Follow a stronger return | 80,079 | −0.185 | −0.104 [−0.222, +0.014] | −3.905 | −6.341 |
| Fade a weaker return | 73,530 | +0.078 | +0.134 [+0.008, +0.256] | −3.642 | −6.158 |
| Follow a split or tie, diagnostic only | 70,068 | −0.219 | −0.079 [−0.205, +0.045] | −3.939 | −6.399 |
| Follow a confirmed break | 48,117 | −0.283 | −0.215 [−0.416, −0.018] | −4.003 | −6.449 |
| Trade against the attack after rejection | 131,499 | −0.180 | −0.071 [−0.152, +0.012] | −3.900 | −6.360 |
| Follow the attack on timeout, diagnostic only | 42,059 | −0.120 | −0.106 [−0.243, +0.026] | −3.840 | −6.341 |
| **Attack comparison, passes included** | **223,677** | **−0.041** | **+0.007 [−0.055, +0.065]** | **−2.595** | **−4.294** |
| **Confirmation rule, passes included** | **223,677** | **−0.167** | **−0.088 [−0.155, −0.020]** | **−3.154** | **−5.126** |

Passes earn zero on both sides of the comparison, including all 2,002 missing checks in the confirmation rule. Three initial proposals and one confirmation were canceled at ordinary delays and also earned zero. All other proposed pairs resolved. The two diagnostic groups describe the price of following on opportunities the mechanical rules skip. They never change the rules. Avoid adding dollars across opportunities because many share a future price path.

For weaker attacks the 2025–26 advantage was +$0.103 with an interval of −$0.183 to +$0.370. Under stressed execution across all years it was +$0.112 with an interval of −$0.007 to +$0.229. A small directional difference in the full sample does not establish a tradeable result. The ordinary chronological account took 2,812 attack-rule trades across 50 dates, earned $475.00 gross, paid $10,460.64 and ended at $20,014.36. It could no longer fund even the smallest new stop above the $20,000 reserve.

Run `python -m tools.m12_swing_check` against the [published opportunities](../artifacts/model12/offers.csv.gz) to print all estimates. This descriptive breakdown was added after seeing the primary results. It uses 5,000 resamples of whole months, seed 12026, with each mean's denominator recomputed per draw. The intervals omit model selection, comparisons across groups and possible dependence between months.

## What the learner can see

Each of the three legs supplies elapsed seconds, net distance in A, speed, efficiency, greatest giveback from prior progress in A and the share of net progress made after the temporal midpoint. The pullback uses the opposite orientation. Also record the two attack differences, their initial mechanical vote, signed contact distance from the pivot in A and whether contact was already beyond the far edge.

The eight response fields are zero at first return. At the recheck they describe the observed break, rejection or timeout, elapsed seconds, signed net progress from contact in A, directional efficiency, greatest and least signed distances from the pivot in A, the time share inside the band and the difference between far-side and near-side time shares. Credit an interval only when both sampled endpoints are in the same region. All 31 geometry fields can enter the [annual forecasts](m12-learn.md) alongside [market context](m12-context.md).

## Checks

Run `python -m unittest tests.test_m12_swing` with the research dependencies. The [controlled tests](../tests/test_m12_swing.py) include reflection of prices, equal speeds, straight-through crossings, a return before confirmation of the turn, replacement of old levels, scheduled close boundaries, stale observations, interrupted watches and exact replay through each decision on a randomized path.

We also checked the raw detector before calendar and minute-file screening on January 28 and March 4, 2020, June 25 and June 28, 2021, July 12, 2022, February 10, 2023 and the March 30, 2026 one-second file. Starting at the first row, select every floor(row count / 8) rows plus the final row, retaining distinct trigger times. Truncate the input at each selected trigger and compare every row whose decision had occurred by then. All 8,329 row comparisons across 68 cutoffs matched exactly. This verifies the sampled inputs at those cutoffs. It cannot recover unobserved prices between marks.
