# V24 · Did a one-minute management review change the result?

The [plan](m24-plan.md) moves entry to the outward sweep. Every sweep stays in the study, including a later reversal, a neutral response, an early stop or an unavailable review. Only a still-live, uncommitted trailing leg can be closed at the review. A close incurs the full delay. The [analysis](../quant/m24_stats.py) separates the forecast, all sweeps, identical funded entries and independently funded accounts.

## What did the model learn?

The target is dollars from holding the trailing position minus dollars from submitting an exit at the review. Both alternatives pay one round trip, so their gross and net differences coincide. Hold if the predicted gain is positive or the fit is missing. Each January the fit uses earlier six-second reviews. The twelve-second path uses the same fit on its own observations.

`forecast` uses eligible reviews with both outcomes and a forecast. Mean squared errors are in dollars squared. The references are the prior training mean and zero incremental value. Normalized errors divide each squared difference by (1.25 × r)², with r the initial stop distance in ticks. A profitable management decision would tend to have negative `realized_on_flatten` and positive `realized_on_hold`.

The evaluation had 3,307 eligible ordinary reviews and 3,385 delayed reviews. The model's errors exceeded both references at each delay. At twelve seconds every eligible position had a shorter time from fill to review than the minimum in its training set. Consequently, the delayed result combines market timing with model extrapolation. In 2021 it held every eligible delayed position. In 2023 it closed all 590.

## What changed on the same opportunities?

`sweeps` uses every jointly priced pair before checking overlap or capital. The two alternatives coincide on ineligible sweeps. `versus_hold` and `versus_flat` divide the learned policy's gain over each alternative by the number of priced sweeps. The `review_versus_` fields instead divide by the number of eligible, priced reviews. `saved_by_flattening` and `foregone_by_flattening` are total dollars across all proposed early exits.

| Per sweep, one contract | 6 seconds | 12 seconds |
|---|---:|---:|
| Learned gross | +$0.33 | +$0.27 |
| Assumed round trip | $3.72 | $6.22 |
| Learned net | −$3.39 | −$5.95 |
| Gain over continuing | +$0.07 | +$0.16 |
| Gain over exiting when eligible | +$0.04 | −$0.04 |

On the 3,745 priced six-second sweeps, closing early saved $14,122.50 in some states and gave up $13,871.25 in others. Dividing the $251.25 difference by all sweeps yields the seven-cent improvement over holding. These overlapping opportunities can exceed capital or occur after the account has stopped trading.

## What changed under continuous funding?

The primary `full_dynamic` account uses the learned manager. It competes against cash, unconditional continuation (`hold_dynamic`), closing whenever eligible (`flat_dynamic`) and the earlier V23 response account (`v23_dynamic`). The last comparison changes entry time, direction, eligible population and management together. The first two active controls isolate the management policy on the new sweeps while allowing it to affect later admissions. Each account starts with $30,000 once.

`frozen_hold` reprices every funded hold entry and quantity at the learned exit. Its `net` is the change from this substitution. Its `rerouting_net` is the remaining change when funding and occupancy are replayed for the learned policy. A frozen list can create overlaps. Unknown required outcomes withhold the affected total.

| Learned minus hold | 6 seconds | 12 seconds |
|---|---:|---:|
| Same funded hold entries | +$1,367.50 | +$232.50 |
| Changed admissions | −$1,371.74 | −$227.91 |
| Combined | −$4.24 | +$4.59 |

`pre_floor` uses the same scheduled dates for the four funded strategies at each delay. The interval ends **before** the first date on which any one of those accounts blocks an entry for insufficient capital above the $20,000 floor. This differs from an actual breach of that balance. The cutoff depends on realized performance, so the comparison is descriptive. Delays have different intervals.

| Shared interval | 6 seconds | 12 seconds |
|---|---:|---:|
| First excluded date | 2025-08-20 | 2023-11-08 |
| Included dates | 1,154 | 714 |
| Learned net | −$8,805.93 | −$9,901.50 |
| Learned minus hold | +$1,130.61 | −$125.20 |
| Learned minus V23 | −$1,822.16 | −$3,309.19 |

The primary evaluation retains all 1,482 dates including idle dates and dates after capital constraints bind. In the delayed learned book no trades occurred from 2024 onward. A zero result there means no participation.

The [whole-month method](m21-stats.md) uses 20,000 draws and seed 24024 for the eight primary comparisons at both delays. Any unknown primary exposure withholds the whole family's lower limits. All eight observed lower limits were negative. Separate `matched` comparisons reprice the original fixed and scaled entries without new funding decisions. They cannot qualify the primary strategy. These estimates condition on realized routes and fitted models. They omit earlier strategy searches and cross-month dependence. Sampled ES marks give no assurance of executable MES fills.

Run `python -m unittest tests.test_m24_stats` with the research dependencies.
