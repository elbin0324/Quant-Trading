# Model 3 · Does the shape of an earlier reaction help predict the next one?

**The extra detail slightly worsened the forecast of a rejection offer.** From 2021 through December 11, 2026 the count-only model had a rejection Brier score of 0.229044. With all prior reaction features the score rose to 0.229394. Lower is better. The result also held on the 26,341 approaches where the engine actually had a previous visit to describe.

## What happens after a near approach?

At the first eligible `anticipate` offer, ES is still outside the frozen zone, within the greater of 0.50 points and 0.6 times the typical minute range. Price may never touch the area. Use the [engine's](../quant/m3_engine.py) session date and approach start (`detail.current.s`) to find the first subsequent eligible `reject` or `break` offer from that same approach. Count each approach once, regardless of how many exit plans it allows.

| First eligible offer | Approaches | Share |
| --- | ---: | ---: |
| Reject | 11,836 | 36.58% |
| Break | 5,588 | 17.27% |
| Neither | 14,931 | 46.15% |

The [observation window](m3-protocol.md) permits up to 180 seconds from approach start to contact and up to 240 seconds after contact. Excessive retreat, a gap, a reset or the end of a segment can cut it short. A later rejection after an eligible break leaves the first outcome as break. A retest alone cannot supply a break label. Keeping **neither** avoids using a future touch or a second offer to decide which forecasts to score.

**Eligibility matters.** Across 1,449 cached evaluation sessions the engine recorded 89,757 anticipate triggers after its clock and freshness checks. Only 32,355 qualified for at least one [exit plan](m3-exits.md). Across all approaches, 15,050 of 42,139 rejection triggers and 17,818 of 29,922 break triggers passed the same stage. The room to the next obstacle and stop distance can disqualify a trigger. An unrecorded break can precede an eligible rejection. The “neither” group can include a price reaction with no viable plan. These probabilities describe offers before portfolio checks, fills and costs. They cannot establish the frequency of physical bounces or the profitability of fading them.

## What does history add?

The [study](../tools/m3_reaction.py) uses just the feature vector available at the anticipate offer. Each model keeps the same current market, level and approach features. The following rows add information cumulatively after the reference forecast.

| Inputs | Three-class Brier | Log loss | Rejection Brier |
| --- | ---: | ---: | ---: |
| Historical class frequencies alone | 0.623601 | 1.028463 | 0.232010 |
| Current features, no explicit visit history | 0.603688 | 0.996522 | 0.229047 |
| Add visit count | 0.603493 | 0.996038 | 0.229044 |
| Add age and approach direction history | 0.603654 | 0.996331 | 0.229081 |
| Add prior price path and timing of recovery | 0.604081 | 0.996974 | 0.229314 |
| Add prior volume features and VIX, giving full history | 0.604004 | 0.996802 | 0.229394 |

The count includes completed probes from either side of today's frozen price area, including probes that failed to reverse. The engine looks back up to 90 minutes when the approach starts. A visit needs a prior departure and two completed minutes after the touch candle. The moving references themselves may have been elsewhere then. Direction history records how many probes came from the current side and whether the latest one did. Path features include wick, body, penetration, velocity, dwell, recovery, departure and follow-through. Current candles, occupancy and level selection can still reflect the past even without explicit visit features.

The three-class Brier score sums squared probability errors across the three outcomes, then averages across approaches. Rejection Brier uses just the rejection term, counting both other outcomes as zero. Log loss averages the negative natural log probability assigned to the observed outcome. Each table entry weights offers equally.

### Paired score differences

Positive differences indicate worse forecasts with the added features. Brackets show 95% percentile intervals from 4,000 paired resamples of 72 entire calendar months with replacement, seed 3107. Each resample pools all offers from the drawn months. The models stay fixed.

| Change | Three-class Brier difference [95% interval] | Rejection Brier difference [95% interval] |
| --- | ---: | ---: |
| Add count to current features | −0.000195 [−0.000339, −0.000056] | −0.000003 [−0.000049, +0.000041] |
| Add price path to count, age and direction | +0.000426 [+0.000116, +0.000738] | +0.000233 [+0.000046, +0.000425] |
| Full history minus count alone | +0.000511 [+0.000010, +0.001027] | +0.000349 [+0.000139, +0.000562] |
| Full history minus count alone, previous visit present | +0.000805 [+0.000198, +0.001414] | +0.000422 [+0.000158, +0.000691] |

Count helped the three-way forecast slightly while leaving rejection accuracy almost unchanged. In the primary comparison of full history versus count, log loss changed by +0.000764 [−0.000062, +0.001621]. For the previous-visit subset the corresponding change was +0.001316 [+0.000339, +0.002334]. This subset uses the same fitted models and restricts scoring to offers with `mem_count > 0`.

## Stability and calibration

| Session year | Offers | Reject | Break | Neither | Three-class Brier, count | Three-class Brier, full | Rejection Brier, count | Rejection Brier, full |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 3,716 | 36.49% | 15.07% | 48.44% | 0.597997 | 0.600681 | 0.232503 | 0.233659 |
| 2022 | 7,251 | 36.31% | 17.75% | 45.94% | 0.605748 | 0.607172 | 0.228168 | 0.228836 |
| 2023 | 3,717 | 36.78% | 14.72% | 48.51% | 0.588591 | 0.589504 | 0.228397 | 0.228688 |
| 2024 | 4,160 | 36.71% | 16.49% | 46.80% | 0.603139 | 0.602970 | 0.231397 | 0.231339 |
| 2025 | 6,170 | 36.03% | 17.89% | 46.08% | 0.602124 | 0.601286 | 0.225745 | 0.225680 |
| 2026 to Dec 11 | 7,341 | 37.19% | 19.13% | 43.69% | 0.612945 | 0.612767 | 0.229927 | 0.230161 |

Full history improved the three-way score in the last three years. The rejection score improved only in 2024 and 2025. The full model's mean rejection forecast was 36.17% versus 36.58% observed. Sorting its held-out forecasts into five equal groups of 6,471 reveals overconfidence at both ends.

| Rejection probability group | Lowest | Second | Middle | Fourth | Highest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mean forecast | 24.74% | 33.69% | 37.14% | 40.25% | 45.00% |
| Observed | 27.91% | 35.57% | 37.54% | 40.13% | 41.76% |

## Reproduce the comparison

Run `python -m tools.m3_reaction` from the repository root with the research dependencies and [cached main replay](../quant/m3_replay.py) in `artifacts/m3events/main`. The script prints results without changing the cache or the trading models.

Use 5,186 offers in 2020 for the initial fit. At each January boundary, fit a separate multinomial logistic regression for each feature set on all earlier session years. Standardize with training means and population deviations, clip at ±4 and use L2 regularization with C = 0.01. Freeze coefficients and scaling for the entire year. The reference uses the same training dates. These annual probability forecasts are separate from the [quarterly trade-value forecasts](m3-fit.md).

This is an exploratory comparison on previously studied years. Intervals omit refitting uncertainty, cross-month dependence and adjustment for multiple comparisons. A linear model of log odds can miss interactions, and several reaction measurements are correlated. The results weigh against relying on these extra measurements for this forecast. They leave open whether other definitions of a visit or a different response to a touch would be useful.
