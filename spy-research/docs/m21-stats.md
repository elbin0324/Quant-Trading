# V21 · Did memory and exit decisions add value?

The [protocol](m21-plan.md) specifies one primary account and four comparisons. The [analysis](../quant/m21_stats.py) answers three separate questions using the same earlier-year forecasts. All returns are hypothetical at sampled ES prices with the MES multiplier. These familiar years cannot establish future performance or executable fills.

## Did the predictions improve?

The `entry` section uses every evaluation decision before the funding test. At a fixed exit and six seconds of delay, let L and S be gross one-contract dollars for going long and short. With approach sign d, the two targets are C = (L + S) / 2 and D = d × (L − S) / 2. Both sides must have a value. Every usable pair contributes once, irrespective of which order would have been selected. Calls on missing outcomes still count toward approvals.

* `mse` is the average of the two side-specific squared prediction errors, in dollars squared. It equals the sum of common and directional mean squared errors. The `zero` forecast estimates zero gross on both sides. A negative `full_minus_base_mse` favors memory. Check `first` and `repeat` separately. Adding memory can change the fitted trees even on initial visits.
* `normalized_mse` divides each squared error by that decision's squared stop dollars before averaging. A stop of r ticks represents 1.25 × r dollars. The learner fits in these units. The dollar error places more weight on large movements.
* `direction_regret` is the mean dollar shortfall against the better of the two realized sides if compelled to choose, |D| − sign(predicted D) × D. A tie assigns equal weight to each side. This measures side ranking, with neither transaction costs nor an abstention option. An oracle cannot be used for trading.
* `approvals` and `approval_dates` count recommendations even if a later account rejects the order. `predicted_gross` and `realized_gross` compare mean dollars on approved, jointly priced rows only. The BASE and FULL approval sets can differ. Their shared opportunities are compared in the all-pair losses above.

The `management` section counts both directions at the first actionable +1R mark, including states that the entry model would decline. Its target is one-unit trailing net minus fixed net from the identical entry. A positive forecast selects trailing. A missing prior fit leaves the fixed exit in force. A missing label or forecast has no paired loss. `without_forecast` and `missing_pairs` can overlap. The 12-second path reuses the ordinary fit at its own actionable state.

`mse` and `zero_mse` compare the forecast and a zero-change reference against that incremental outcome. `predicted_on_trail` and `realized_on_trail` use only paired states on which the model selects trailing. `realized_all_trail` averages the same outcome across all paired states. These exploratory summaries include overlapping opportunities and do not measure funded returns.

## What changed in the account?

The one-contract `full_dynamic` book uses episode history at entry and a learned choice of exit. The positive direction in each comparison means more net dollars for that book.

| Reference | What changes |
|---|---|
| Cash | Simulated strategy versus staying flat at zero earnings |
| `base_dynamic` | Add prior-episode features to the entry model while keeping the same manager |
| `full_static` | Keep the entry model and replace fixed management with the learned decision |
| `full_trail` | Keep the entry model and replace automatic trailing with the learned decision |

A funded difference includes changed occupancy and later funding. For an exit comparison, the separate `matched` section freezes the original funded position IDs and quantities. It reports the replacement rule's net minus the original net. Fixed lists can overlap under a changed exit. They do not form another feasible one-position account. This section includes BASE and FULL fixed versus learned exits and the split exit versus fixed or learned exits at each larger position budget. Increasing the risk allowance is a separate sensitivity.

## How uncertain is a gain?

The unit is dollars per **scheduled date**. The analysis requires one record per policy and delay for each declared date. It keeps roll abstentions and simulated idle days, including abstentions when data are unavailable. Only coverage records distinguish a missing session from a recorded session with no opportunities. An unpriced commitment locks that book and leaves its full totals unknown.

For each contrast, sum daily differences by calendar month. Divide total dollars by total scheduled dates. For month m, the centered total is the month's sum minus the overall daily mean times its scheduled count. The cluster standard error is the square root of the sum of squared centered totals, multiplied by √(M/(M−1)) and divided by total dates, where M counts months.

Draw M whole months with replacement 20,000 times using seed 21021. Each draw uses the same months for every contrast and delay. Divide each resampled centered sum by its resampled date count and original standard error. Use the 95th percentile of the largest standardized difference per draw as the common one-sided multiplier. Each lower limit subtracts this multiplier times the original standard error from the observed daily mean.

There are eight primary comparisons across both delays. Each must have a strictly positive lower limit to claim simultaneous support. A constant series cannot pass. An unidentified primary path withholds every primary lower limit. The twelve fixed-list comparisons use a separate exploratory family. They cannot rescue the primary result. These calculations hold the trained models and observed routes fixed. They omit earlier strategy selection, refitting uncertainty and dependence between months. Sparse differences across a few months deserve particular caution.

`without_best_year` and `without_best_two_dates` remove the strongest contributions to that series without rerouting. `recent` starts in 2025. Cadence requires one through three positions per date on average and one through three on a strict majority of dates, counting a multi-contract entry once. These are diagnostics with no quota.

Run `python -m unittest tests.test_m21_stats` with the research dependencies. The synthetic tests independently index monthly draws and check unequal month lengths, unknown exposure, missing dates, constant contrasts, paired score losses and side orientation.

## Could the recorded forecasts ever support the target frequency?

After inspecting V21, we added a separate diagnostic to explain the sparse approvals. No forecasts, thresholds, trades or cash totals changed. For each year find the largest recorded preferred gross estimate divided by that decision's stop dollars. Call the resulting fraction f. Pretend every candidate that year could reach f. Then even without funding checks or overlap, a stop width r in ticks needs

    1.25 × r × f > 3.72 + 0.000000000001

If f is nonpositive no width can pass. Otherwise count every date containing at least one qualifying width. The hypothetical fraction uses future scores from the same year and can never be a live input.

| Year | Minimum ticks under this optimistic assignment | Dates reaching the width | Actual approval dates |
|---|---:|---:|---:|
| 2021 | 25 | 31 | 0 |
| 2022 | 31 | 87 | 20 |
| 2023 | 19 | 107 | 0 |
| 2024 | 15 | 181 | 3 |
| 2025 | 23 | 129 | 17 |
| 2026 | 25 | 140 | 0 |
| Total | | 675 | 40 |

A strict majority of 1,482 dates requires 742. The 675-date ceiling applies only to this recorded set and its realized annual forecast ranges. Of 102,015 decisions, 73,690 had the minimum 12-tick stop. Its $15 risk required a gross forecast over 24.8% of risk. The largest forecast in that group was $2.93, or about 19.5%. The 84 actual approvals all followed the incoming approach. Fourteen exceeded the one-contract $120 admission limit even before considering earlier losses. More contracts multiply both projected profit and per-contract friction.
