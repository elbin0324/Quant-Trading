# Model 4 · Did extra context improve the dollar forecast?

**There was no clear gain in forecast accuracy.** Across 102,908 candidate actions at 33,849 confirmed decisions, mean simulated net was −$4.43. The full model forecast −$3.83 on average, the chart model −$3.87 and the historical plan average −$3.88. Both fitted models underestimated losses. The historical average alone had the lowest overall error on both measures.

The [comparison](../tools/m4_forecasts.py) pairs the saved forecasts for each feasible exit at each decision from January 2025 through December 11, 2026. It includes every abstention, actions blocked by portfolio limits and 398 gap exits. All outcomes resolved. Each plan at each instant has equal weight. Simulated net already includes the ordinary round trip. These mutually exclusive alternatives cannot be summed as account returns.

| Forecast | Mean squared error (USD²) | Mean absolute error (USD) |
| --- | ---: | ---: |
| Earlier weighted mean for the plan | 2,025.897 | 31.828 |
| Chart | 2,025.971 | 31.831 |
| Full | 2,025.937 | 31.838 |
| Full minus chart, 95% interval | −0.033 [−0.504, +0.494] | +0.007 [−0.003, +0.016] |
| Full minus plan mean, 95% interval | +0.041 [−0.704, +0.746] | +0.010 [−0.001, +0.022] |

Mean squared error evaluates forecasts of the expected dollar payoff and gives large misses more weight. Mean absolute error measures typical error size and favors the conditional median. Negative differences favor the full model. Differences use unrounded values.

## Which plans contributed?

| Plan | Actions | Full minus chart squared error (USD²), 95% interval | Full minus chart absolute error (USD), 95% interval |
| --- | ---: | ---: | ---: |
| Scalp | 20,343 | −0.043 [−0.095, +0.008] | +0.001 [−0.001, +0.004] |
| Structure | 15,865 | −0.406 [−1.234, +0.395] | −0.002 [−0.022, +0.015] |
| Clock | 33,350 | +0.203 [−0.645, +1.165] | +0.020 [+0.005, +0.035] |
| Runner | 33,350 | −0.086 [−0.492, +0.343] | +0.003 [−0.003, +0.008] |

Structure showed the largest apparent reduction in squared error, but its interval includes zero. The full model missed clock payoffs by two cents more in absolute terms on average. The plan comparisons are exploratory, with no adjustment for multiple comparisons.

## How much of the raw forecast survived calibration?

The [learner](m4-learner.md) starts with each plan’s weighted mean from earlier sessions. It multiplies the raw forecast’s departure from that mean by a factor estimated from earlier out-of-sample forecasts. Each cell gives the **chart / full** factors as percentages. Zero leaves only the historical mean.

| Plan | Jan 2025 | Jul 2025 | Jan 2026 | Jul 2026 |
| --- | ---: | ---: | ---: | ---: |
| Scalp | 0.0 / 0.0 | 17.2 / 17.1 | 21.3 / 19.5 | 25.7 / 26.3 |
| Structure | 17.0 / 30.1 | 40.2 / 45.3 | 40.5 / 46.9 | 47.2 / 54.2 |
| Clock | 8.8 / 17.9 | 14.1 / 17.4 | 15.9 / 19.3 | 19.7 / 21.9 |
| Runner | 3.5 / 9.3 | 11.5 / 11.6 | 12.6 / 13.0 | 16.2 / 15.5 |

For example, in the July 2026 fit the full model kept $5.42 of a $10 raw improvement for structure and $1.55 for runner. Larger factors reflect earlier evidence and do not guarantee improvement in a new period. The [chart refit](../quant/m4_train.py) keeps the same level map, detection and exit geometry. The comparison tests the added context fields jointly and cannot isolate a particular data source.

Run `python -m tools.m4_forecasts` with the research dependencies, private `artifacts/model4/actions-2026.csv.gz` and corresponding fit JSON files. The script checks fit dates, shared baselines and the full model’s calibration against its retained raw scores. It draws 5,000 samples of 24 whole calendar months with replacement, seed 412. The paired percentile intervals preserve overlapping outcomes within months. They omit dependence across months and uncertainty from refitting or earlier research decisions. No policy or entry threshold changed.
