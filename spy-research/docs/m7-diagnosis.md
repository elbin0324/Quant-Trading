# Why Model 6C could trade often and still lose

**The selected trades would have lost money even if they had earned everything the model predicted.** From January 2025 through December 11, 2026, [Model 6C](m6c-results.md) predicted $876.83 gross on 957 trades. Ordinary round trips cost $3,560.04. That left a projected loss of $2,683.21. Gross profit fell another $1,685.58 short of forecast, taking the simulated loss to **$4,368.79**.

## Could the same forecasts support one to three trades per day?

Multiply the forecast by the planned stop distance and $5 per point. Count every trigger above $3.72, including overlapping signals the account could never take together. Under the one-fill limit per [trading window](m6c-plan.md), the number of distinct windows on those dates gives an upper bound on fills before any other restriction.

| Period | Scheduled dates | All triggers | Forecast above cost | Dates with any | Maximum fills | Maximum per day |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 749 | 143,095 | 39 | 23 | 25 | 0.033 |
| 2024 | 249 | 45,939 | 9 | 7 | 7 | 0.028 |
| 2025–26 | 484 | 105,909 | 76 | 33 | 37 | 0.076 |

In the last period the cost test could cover at most **6.8% of scheduled dates**, well below the 80% objective. The ordinary rule admitted relative high scores regardless of cost. Just four of its 957 fills cleared $3.72 in forecast gross. The separate replay that waited for a cost-covering signal took 37 trades and lost $131.39. Skipping an early order can leave a later opportunity available.

## Were the forecasts useful for ranking?

Across all triggers, compare squared prediction errors against always predicting zero gross, in units of planned risk squared. The model increased mean error by 0.00027 in development, 0.00111 in validation and 0.00027 in the last period. The final 95% interval for that change was −0.00021 to +0.00084. On actual final fills, the model overestimated gross by **$1.76 per trade** [+$0.34, +$3.02].

To separate ranking from entry order, keep exactly the dates and windows in which the account traded. Within each, average all trigger outcomes, then just those above the historical score threshold, then use the actual first feasible selection. The first three dollar columns add to realized gross before rounding. Each traded window gets equal weight.

| Period | All offers | Change from threshold | Change from first feasible choice | Gross per fill | Net per fill |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | −$0.15 | +$0.45 | −$0.06 | +$0.24 | −$3.48 |
| 2024 | +$0.005 | +$0.82 | −$0.09 | +$0.73 | −$2.99 |
| 2025–26 | −$0.54 | −$1.03 | +$0.73 | −$0.85 | −$4.57 |

The final threshold effect spans −$2.05 to +$0.05 per fill. The first feasible choice spans −$0.83 to +$2.28 relative to all passing signals. Both intervals include zero. These comparisons use overlapping alternatives and later signals. They describe the choices after the fact. The [random timing comparison](m6c-results.md) used feasible accounts.

## Did volatility or latency explain the loss?

Net was negative in each period for **both sides, all three windows and both volatility groups** when examined separately. The groups use the existing three-point minimum stop distance versus a larger distance driven by recent one-minute ranges. In the final period, the 306 trades at the minimum lost $1,319.57 and the other 651 lost $3,049.22. Longs earned $613.75 gross and lost $1,424.81 net. Shorts lost $1,422.50 gross and $2,943.98 net.

From trigger to ordinary entry, prices moved against the account by $53.75 in aggregate. Even replacing entry prices with trigger marks while keeping exits unchanged leaves a gross loss of $755. This arithmetic assumes instantaneous fills and ignores changes to the stops. In the actual doubled-delay replay every submitted signal still matched. Slower entry prices cost $123.75 and changed exit prices added $221.25, improving net by $97.50. Neither delay scenario approached break-even.

## Did direction add value at the same times?

Stops and targets depend on direction. For a separate diagnostic, measure ES at the first observation at least 30 minutes after each ordinary fill, regardless of the actual exit. Use the same $5 per point for every side. The **side mix** column gives the expected gross if the observed long and short counts were randomly reassigned to the same entries within each calendar month and trading window. It preserves local directional exposure. The last column subtracts that benchmark from the model's indicated side.

| Period | Observed / fills | Correct direction | Always long | Side mix | Indicated side | Incremental gross, 95% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 1,481 / 1,488 | 48.7% | +$0.68 | +$0.06 | +$0.31 | +$0.26 [−$2.80, +$3.69] |
| 2024 | 508 / 509 | 49.7% | +$0.69 | −$0.36 | +$1.71 | +$2.07 [−$1.69, +$6.21] |
| 2025–26 | 954 / 957 | 49.3% | +$1.43 | +$0.34 | −$0.98 | −$1.32 [−$5.00, +$2.21] |

Flat moves get half credit. Final directional accuracy spans 46.3% to 52.6%. No period shows a clear directional gain over the observed mix. All 11 missing marks involved an interruption under the [existing continuity checks](m6-exit.md). The diagnostic requires the same trading segment and excludes intervals over ten seconds, price jumps over 0.5% and unchanged runs of at least 180 seconds. It leaves the original account intact. Fixed-horizon measurements can overlap, ignore protective exits and use realized side counts. They cannot serve as a portfolio replay.

## Reproduce the audit

The [read-only tool](../tools/m7_diagnosis.py) needs the research dependencies and two earlier releases. Restore `offers.csv.gz` and `ledger.csv.gz` under `artifacts/model6c` and all three `joint-scores-*.csv.gz` files under `artifacts/model6`. The 6B files supply only the common execution outcomes, matched one-to-one by session date, contact, plan and trigger. A cancellation earns zero. A completed trade cannot net exactly zero because the tick pays $1.25 and the round trip costs $3.72.

```sh
python -m tools.m7_diagnosis
python -m tools.m7_diagnosis --tape data/m2
```

The second command adds the 30-minute check using the [private session arrays](m2-tape.md). Each interval in the JSON is an estimate followed by the 2.5th and 97.5th percentiles from 5,000 paired whole-month draws with replacement, seed 4017. Means divide by the observations in the sampled months. Scheduled-day counts include idle dates. The intervals preserve within-month overlap and omit dependence across months, refitting uncertainty and repeated research on these dates. This retrospective diagnosis fits no model and changes no trades.
