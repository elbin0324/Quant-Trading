# Model 7 · What did the forecasts get right?

Larger dollar forecasts coincided with larger price moves, but the model struggled to predict their direction. **The linear model forecast $4,085.96 gross and lost $580 before costs** on 819 final trades. After $3,046.68 in round-trip costs, the projected $1,039.28 gain became a $3,626.68 loss.

The [frozen study](m7-plan.md) uses one simulated MES on a $30,000 account, priced from delayed ES marks. Each period starts afresh. All results below use the ordinary execution clock. The final period runs from January 2025 through December 11, 2026. These years have been studied before.

## Completed trades

The model forecasts long gross in dollars. Its sign chooses the side and its absolute value gives that side's forecast. Projected and realized net both deduct $3.72 per fill. Error equals realized minus projected dollars per fill.

| Period | Fills | Projected net | Realized net | Mean error and 95% interval | Correct movement | Needed to break even |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,308 | +$4,254.19 | −$3,427.01 | −$5.87 [−$8.58, −$3.06] | 51.12% | 53.78% |
| 2024 | 417 | +$800.67 | +$202.51 | −$1.43 [−$7.57, +$5.36] | 54.05% | 53.59% |
| 2025–26 | 819 | +$1,039.28 | −$3,626.68 | −$5.70 [−$9.75, −$1.66] | 49.45% | 52.87% |

**Correct movement** counts a $60 favorable move twice as heavily as a $30 move. Divide the sum of favorable gross dollars by the sum of absolute gross dollars to get this share q. With average absolute movement M, gross per trade equals M × (2q − 1). Break-even requires q = ½ + $3.72 / (2M). The final M was $64.81.

Could the model time its long and short choices better than random assignment with the same exposure? Keep each entry and exit, then average over all reassignments of the observed sides within each calendar month and trading window. The [symmetric exits](m7-exits.md) make the calculation exact. Multiply the long outcome by the group's average side, counting long as +1 and short as −1. The model earned −$0.71 gross per final fill against −$1.53 for the reassignment. The gain of **$0.82 [−$2.74, +$3.92]** remains uncertain. This comparison uses realized side counts and holds order times fixed.

## Were the highest forecasts more informative?

Each [model](m7-ml.md) predicts a fraction of planned risk R, the barrier in points times $5. Multiplying that fraction by R gives a larger dollar forecast whenever the barrier widens, even if the predicted fraction stays constant. The table groups every final reaction with a known outcome by the linear model's absolute forecast. Each row reports averages per trigger. Overlapping alternatives share price paths and cannot be summed into account profit.

| Forecast gross | Triggers | Forecast | R | Absolute move | Mean absolute move / R¹ | Gross on predicted side and 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| At most $3.72 | 31,351 | $1.34 | $52.84 | $43.72 | 0.825 | −$1.07 [−$2.03, −$0.18] |
| Over $3.72 through $6.22 | 3,443 | $4.70 | $78.11 | $64.89 | 0.828 | −$1.44 [−$5.18, +$1.98] |
| Over $6.22 | 1,220 | $7.92 | $90.62 | $74.14 | 0.812 | −$3.78 [−$13.55, +$5.48] |

¹ Divide each move by its own R before averaging. The three averages then fall between 0.81 and 0.83. The highest group earned +$0.27 gross in development and +$4.66 in validation. Its final estimate is too uncertain to support a reversal rule.

Across **all** known triggers, compare each signed long forecast with a constant forecast of zero. Divide both forecast and long outcome by R, then subtract the zero forecast's mean squared error from the model's. Positive values mean larger errors. Six unresolved triggers in each period drop out of this calculation. None was a selected linear order.

| Period | Known outcomes | Linear and 95% interval | Blend | Trees |
| --- | ---: | ---: | ---: | ---: |
| 2021–23 | 46,255 | +0.00491 [+0.00221, +0.00790] | +0.00110 | +0.00004 |
| 2024 | 14,578 | +0.00469 [+0.00149, +0.00775] | +0.00163 | −0.00004 |
| 2025–26 | 36,014 | +0.00322 [+0.00147, +0.00496] | +0.00133 | +0.00021 |

Linear estimates increased squared error in each period, including the profitable validation year. The trees stayed closer to zero. Their largest absolute forecast across six years was $3.21, so they never entered. The blend had just 238 distinct final date–window pairs above cost, limiting it to at most 0.49 trades per scheduled day.

## Where did participation fall short?

For the selected linear model, count dates with at least one reaction, then dates with at least one forecast above cost, then dates clearing the rolling limit. Every scheduled full day stays in the denominator. The two targets require at least one trade per scheduled day on average and activity on at least 80% of dates each year.

| Year | Scheduled | Required active | Reaction dates | Above $3.72 | Above rolling limit | Fills / active dates | Fee boundary |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 251 | 201 | 222 | 221 | 207 | 478 / 207 | $7.690 |
| 2022 | 250 | 200 | 230 | 227 | 213 | 498 / 213 | $6.060 |
| 2023 | 248 | 199 | 221 | 195 | 190 | 332 / 190 | $3.571 |
| 2024 | 249 | 200 | 230 | 217 | 207 | 417 / 207 | $4.531 |
| 2025 | 247 | 198 | 222 | 201 | 193 | 400 / 193 | $3.881 |
| 2026 | 237 | 190 | 210 | 193 | 193 | 419 / 193 | $3.841 |

**The binding step changed.** In 2023 the cost test alone left four too few dates. In 2025 it left three to spare, then the rolling filter removed eight. The two final years had 52 dates without a reaction, comprising 37 roll exclusions, 14 missing sessions and one other date. Across 484 dates, 856 windows had a forecast above cost, 831 cleared the limit and 819 produced fills. The remaining execution constraints reduced fills by 12 without removing any further active dates.

**Fee boundary** gives an optimistic limit before the rolling filter, timing, interruptions and risk checks. For N scheduled days, rank daily maximum absolute forecasts and take the value at rank ⌈0.8N⌉ from the top. Also rank the maxima for distinct dates and windows, taking rank N because the account permits one fill per window. A charge must be strictly below both values to leave enough dates and windows. The table shows the smaller value rounded to a tenth of a cent. The date requirement binds in every year. These are limits on forecast availability, with no assurance of realized profit. Requiring forecasts to exceed $6.22 would leave just 125 dates in 2025 and 105 in 2026. The actual fee stress keeps ordinary signal thresholds.

## A test for the next study

Before collecting new dates, freeze a baseline that uses only the clock and planned risk. Score it and the full directional model on identical future reactions, grouping results by window and the barrier width fixed at contact. Compare paired normalized squared errors on all resolved triggers and directional gains on the same fills, then require the full account to pass the existing annual participation and cost tests. This would test whether the additional features improve direction after accounting for the size of available moves. No model or trade was changed for this audit.

## Reproduce

The [audit tool](../tools/m7_calibration.py) checks ordinary account summaries against the recorded study. From the matching checkout with research and archive dependencies, restore the release's `summary.json`, `ledger.csv.gz` and `offers.csv.gz` under `artifacts/model7`. Run `python -m tools.m7_calibration --published` to reproduce filled-trade results and annual participation bounds.

For the additional all-trigger analysis run `python -m tools.m7_calibration` with the annual fits, private annual panels, calibration and forecast files, and the three private study summaries. Use `--development` for 2021–23 alone. The tool prints aggregate JSON. Interval arrays contain the estimate followed by the 2.5th and 97.5th percentiles of 5,000 whole-calendar-month resamples with replacement, seed 4017. Each draw divides totals by sampled observation counts. The intervals preserve within-month overlap and omit dependence across months, uncertainty from refitting and repeated research on these years.
