# V17 · Does a breakout still matter at the next half hour?

**Most decisions had no breakout.** At 9,955 of 14,566 eligible cash clocks, ES was inside or exactly on the prior range five minutes before the decision. Another 993 clocks showed a breakout, a retest and a close back outside the same edge. The [models](m17-plan.md) could use the reaction at every eligible clock. A retest was never required.

[Clock builder](../quant/m17_clock.py) · [Valid clocks](../artifacts/model17/clock.csv.gz) · [All scheduled slots and evidence](../artifacts/model17/clock-audit.csv.gz)

## What the system knew at 10:30

Take the latest ES mark at or before each boundary, including both endpoints of every interval. Suppose the high from 09:45 to 10:15 was 5,000. If the 10:25 mark was 5,003, an upside break was visible then. Preserve 5,000 as the edge for the final five minutes.

* **Hold.** Every mark through 10:30 stayed strictly above 5,000.
* **Defended retest.** The tape reached 5,000 or lower, then finished strictly above 5,000.
* **Failed break.** The final mark was 5,000 or lower. An exact tie counts as failure.

Mirror this for a downside break. The hold and defended retest fields have the sign of the original break. Failure has the opposite sign. If the 10:25 price was within the original range, all three fields are zero, even if a new break occurred later. A prior move between observations can be missed. The detector uses the current price at the stated boundaries and makes no claim to detect the first crossing.

| Period and eligible grid | Slots | No break | Hold | Defended retest | Failed break |
|---|---:|---:|---:|---:|---:|
| 2020 seed, all hours | 7,170 | 5,012 | 1,196 | 447 | 515 |
| 2021–26, all hours | 53,213 | 37,082 | 9,036 | 3,336 | 3,759 |
| 2021–26, cash subset | 14,566 | 9,955 | 2,555 | 993 | 1,063 |
| 2025 onward, cash subset | 4,706 | 3,152 | 867 | 325 | 362 |

Of 463 approvals from the ETF breadth model, 186 had no break, 216 showed a hold, 25 a defended retest and 36 a failure. This describes the model's exposure. It cannot establish the value of changing the admission rule after seeing the outcomes.

## How to reconstruct the inputs

Let t be the fixed anchor time in seconds from 18:00 Eastern on the preceding day. The current price is the latest mark at or before t, with no more than six seconds of age. Compute the range over the final 15 minutes and clip it to 4–20 ES points. The resulting `pts` is the protective distance from the eventual fill. Clip all nine signed predictors to [−4, +4].

1. Divide the 15-minute net change by `pts` for `es_return`. Shift the endpoints back one minute for `es_lag`, keeping the same divisor. This aligns the price-change interval with the ETF measurements. Use the change from minute −15 through −5 for `es_impulse`, again in stop units.
2. For `es_location`, map the current mark to the interval [−1, +1] between the last 15 minutes' low and high. For `es_pressure`, subtract downward from upward changes in the final five minutes and divide by the number of nonzero changes. A flat range and no changes give zero for the respective fields.
3. For `es_extension`, subtract the upper edge from a mark above it or the lower edge from a mark below it at minute −5 and divide by `pts`. Use zero in the range. Compute `es_hold`, `es_retest` and `es_fail` as above. Only the 30 minutes ending at minute −15 define the range being tested.

The 20-point cap applied to 959 of the 14,566 eligible cash clocks and 225 of 463 breadth approvals. The forecast thus concentrated on large recent ranges. The actual loss can exceed the planned stop during a price jump or execution delay.

## Coverage and timing checks

Schedule 43 opportunities per date every half hour from 19:00 through 16:00 Eastern. The cash subset has 11 anchors from 10:30 through 15:30. It uses the same ES quality criteria. No future price, ETF availability or eventual position outcome can delete an otherwise eligible slot.

| 2021–Dec 11, 2026 | All hours | Cash subset |
|---|---:|---:|
| Scheduled slots across 1,482 dates | 63,726 | 16,302 |
| Quarterly rollover exclusion | 4,988 | 1,276 |
| No tape | 1,118 | 286 |
| Insufficient scheduled time before pause | 106 | 0 |
| No mark yet | 22 | 0 |
| Most recent mark over six seconds old | 164 | 31 |
| Failed current quality check | 3,710 | 115 |
| Insufficient uninterrupted history | 405 | 28 |
| **Eligible on 1,335 dates** | **53,213** | **14,566** |

Before June 28, 2021, the 16:15 futures pause precluded the 16:00 decision. Apply the [ES quality checks](m5-quality.md) at the observed mark, including the completed-minute comparison when available. The 45-minute uninterrupted history includes the 20-minute warmup. A gap over ten seconds, a jump over 0.5%, 180 seconds without a price change or a scheduled pause interrupts history. Of the 53,213 eligible decisions, 49,914 had aligned minute data and 3,299 lacked an independent minute file. The corresponding cash counts were 13,704 and 862.

The [tests](../tests/test_m17_clock.py) cover mirrored paths, edge ties, lags, flat intervals, price age, interruptions and intraday truncation. Run `python -m unittest tests.test_m17_clock`. With the private ES tapes and minute files, run `python -m tools.m17_clock` to regenerate both tables. Use `python -m tools.m17_clock --replay` to truncate the sampled ES tape at each eligible anchor on the first and last active date of each year. The earlier clock rows matched exactly at all 505 cutoffs on 14 dates. This checks the use of the recorded observations. It cannot establish exchange order within sampled intervals.
