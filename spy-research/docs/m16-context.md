# V16 · Which markets agreed before contact?

The full model adds ten measurements to the ES history. Every measurement uses data available by the first visit. The [plan](m16-plan.md) compares forecasts on exactly the same visits. Missing measurements enter as zero. Availability flags stay outside the fit, though a tree can still learn that a cluster of zeros marks a particular period.

[Coverage](../artifacts/model16/context.json) · [Model inputs](../artifacts/model16/context.csv.gz) · [Timing and availability](../artifacts/model16/context-audit.csv.gz) · [Calculation](../quant/m16_context.py)

## What could the model observe?

At session second s, d is +1 approaching a high and −1 approaching a low. A is the trailing ES minute range used at the visit. Clip all ten inputs to [−4, 4].

* **NQ and RTY relative strength, six fields.** Stop at the last [snapshot](m2-tape.md) at or before s − 6. Compare that price with the last observation at or before s − 66, s − 306 or the original pivot observation. For peer Q and ES price P, compute d × [P₀ × (Q₁/Q₀ − 1) − (P₁ − P₀)] divided by A√minutes. Use one and five minutes for the fixed windows. For the pivot use elapsed minutes floored at one and require the pivot to precede the endpoint. A positive value means the peer outperformed ES in the approach direction.
* **VIX easing, one field.** Use 100d × log(VIX₀/VIX₁) over the same five-minute window. The starting observation must be at or after 09:30 Eastern and the visit before 16:00. The index first appears on July 24, 2023.
* **ES volume, three fields.** Count a [minute bar](m3-volume.md) only two seconds after it ends. Its close must agree within 1.5 points with the last ES snapshot strictly before the boundary, no more than six seconds earlier. Require five consecutive matched bars and ten matched minutes among the preceding 15 before the latest bar. Volume surge is log₂ of latest volume divided by the mean of those valid preceding minutes. Pressure is d times the five-bar volume-weighted mean of (close − open) divided by the bar range, with a one-tick minimum denominator. Volume change subtracts the surge observable at the pivot from the current surge and requires both windows. The minute archive ends July 31, 2026.

Each peer endpoint must lie within ten seconds before the requested clock and have a price change less than 30 seconds old, or 90 seconds for VIX. A missing quote, peer jump over 0.5% (5% for VIX), prolonged flat run or ES interruption resets continuity. A new change must follow the reset. The ES path and volume windows must remain in one uninterrupted segment. The six-second peer lag reduces exposure to timing differences. Recorded prices cannot establish exchange order, trade initiation or precise publication latency.

## Coverage

| Sample | Visits | Both five-minute peers | VIX easing | Volume surge and pressure | Volume change |
|---|---:|---:|---:|---:|---:|
| 2020 training | 4,140 | 3,608 | 0 | 4,015 | 3,928 |
| 2021 through December 11, 2026 | 30,188 | 26,613 | 5,332 | 27,163 | 26,623 |
| 2025 onward | 11,068 | 9,643 | 3,057 | 8,468 | 8,234 |
| August 2026 onward | 2,181 | 1,918 | 544 | 0 | 0 |
| Previous V15 barrier approvals | 529 | 526 | 264 | 313 | 217 |

The 529 approvals include 468 cash-session visits. Only 10,983 of all 30,188 evaluations occurred in those hours. Comparing results on these groups also changes the distribution of available observations. A later performance change cannot isolate the effect of losing volume data. The full model adds peers and volume together, so a change against the ES-only model cannot establish the value of an individual series.

## Checks

Join by date, s and d. The audit records the peer observation seconds, the ages of last changed prices in seconds at the sampled endpoint, the latest permitted minute labels at contact and pivot, and ten availability indicators. Age −1 denotes unavailable and 180 caps longer flat runs.

The private build repeated **379** observations across **18** dates, including each year's first and last represented dates and the VIX and volume transitions. For each visit we truncated ES at arrival, removed peer prices after s − 6 and restricted bars to those whose two-second delay had elapsed. All values and audit fields matched exactly.

With research dependencies, run `python -m unittest tests.test_m16_context` and `python -m tools.m16_context`. The latter checks the published keys, bounds, clocks and coverage against the V15 timing and decision files. To reconstruct prices and rerun the truncation checks, use `python -m tools.m16_context --rebuild` with the private data/m2 and data/m3bars directories. It replaces the three derived outputs.
