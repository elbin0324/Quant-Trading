# Model 5 · Did the revision predict the better side?

**The revision avoided a $2,290.26 loss by taking no trades.** The paired forecasts give little evidence of a directional improvement. Across 60,756 possible trades, the original combination identified the better side 50.16% of the time and the revision 50.25%. The difference was +0.09 percentage points, with a 95% interval from −0.51 to +0.76.

## Why the revised account stayed flat

At each of 30,894 confirmed interactions from January 2025 through December 11, 2026, compare the best forecast gross dollars across eligible sides and holding times. An entry needs more than $3.72 for the simulated round trip. Even the **highest revised forecast was just $0.91**. The account limits never had to turn away a profitable-looking revised opportunity.

| Before and after account limits | Original | [Revised weights](m5-revision.md) |
| --- | ---: | ---: |
| Highest gross forecast on one MES | $9.76 | $0.91 |
| Confirmations within one $1.25 tick of cost, $2.47–$4.97 | 1,728 (5.59%) | 0 (0%) |
| Confirmations above cost | 616 | 0 |
| Closed trades | 408 | 0 |
| Gross / costs / net | −$772.50 / $1,517.76 / −$2,290.26 | $0 / $0 / $0 |

The two count ranges overlap. A forecast just above cost can also be within one tick of it. The [account rules](m5-plan.md) control which signals can become trades. The remaining comparisons use every eligible horizon independently, including abstentions and signals blocked by an existing position.

## Same prices and opportunities

For every confirmation and horizon, [replay a long and short](m5-exits.md) with the same delayed fill. Both sides resolved on all 60,756 rows. Let L and S be their gross dollars. The directional outcome D = (L − S) / 2 measures the benefit of choosing the long over an even chance of either side. The average C = (L + S) / 2 can differ from zero because the two stops can trigger at different times.

A model forecasts D in dollars. Its best predicted gross is its forecast of C plus the absolute value of its forecast of D. To isolate directional accuracy, compare each forecast of D with realized D, giving every row equal weight. The zero baseline predicts no advantage to either side.

| Directional forecast | Mean squared error (USD²) | Better side, 95% interval | Slope, 95% interval |
| --- | ---: | ---: | ---: |
| Zero | 1,065.346 | 50% by definition | Undefined |
| Original | 1,066.088 | 50.16% [49.71%, 50.62%] | 0.17 [−0.40, 0.75] |
| Revision | 1,065.330 | 50.25% [49.73%, 50.82%] | 1.22 [−8.06, 10.43] |

| Paired difference | Mean squared error (USD²) | 95% interval |
| --- | ---: | ---: |
| Original minus zero | +0.742 | −0.598 to +1.982 |
| Revision minus zero | −0.016 | −0.212 to +0.205 |
| Revision minus original | −0.758 | −1.886 to +0.479 |

Lower squared error is better. All three paired intervals include zero. The slope is the sum of forecast × realized D divided by the sum of squared forecasts, with no intercept. A well-scaled forecast should have a slope near one. The very small revised forecasts make that slope particularly imprecise. A tied forecast or tied payoff gets half credit. The two sides paid the same on 1,453 rows. Neither fitted model issued a directional forecast of exactly zero.

## What the indicated side earned before costs

Signed D equals realized D times the sign of the forecast. Adding realized C gives the gross result on the indicated side. An exact forecast tie uses the mean of both sides. A correct call can still lose money when both sides hit their stops. These averages describe mutually exclusive and overlapping opportunities. Adding them up would overstate the number of trades an account could take.

| Forecast | Mean signed D | Mean gross | 95% interval for gross |
| --- | ---: | ---: | ---: |
| Zero, random direction | $0 | −$0.066 | −$0.233 to +$0.116 |
| Original | +$0.192 | +$0.126 | −$0.222 to +$0.507 |
| Revision | +$0.065 | −$0.001 | −$0.422 to +$0.378 |

The revision's mean gross was $0.127 lower, with a paired 95% interval from −$0.604 to +$0.340 for the change. Choosing the higher-payoff side slightly more often did not translate into higher average dollars.

Each paired cell below gives **original / revision**. The first three rows group by reaction and the last two by maximum hold. Each grouping covers the same sample.

| Group | Pairs | Better side (%) | Slope | Signed D (USD) | Gross (USD) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Breakout | 22,924 | 49.55 / 50.19 | −0.08 / −1.96 | −0.065 / −0.113 | −0.197 / −0.244 |
| Rejection | 30,892 | 50.78 / 50.29 | 1.08 / 4.16 | +0.559 / +0.194 | +0.605 / +0.240 |
| Retest | 6,940 | 49.42 / 50.30 | −1.93 / 6.15 | −0.591 / +0.077 | −0.940 / −0.273 |
| 10 minutes | 30,894 | 49.89 / 50.32 | 0.47 / 2.27 | +0.211 / +0.054 | +0.183 / +0.025 |
| 30 minutes | 29,862 | 50.44 / 50.18 | 0.03 / 0.79 | +0.172 / +0.076 | +0.068 / −0.028 |

Rejections produced the largest average gross at both horizons. Even for the original model, 10-minute rejections averaged **$0.66 gross** [+$0.26, +$1.10], and 30-minute rejections averaged **$0.55 gross** [+$0.02, +$1.11]. Both are well below $3.72. The subgroup comparisons are exploratory, with no correction for multiple comparisons. They do not establish a profitable selection rule.

## Reproduce the comparison

Run `python -m tools.m5_accuracy` with the research and archive dependencies, private `artifacts/model5/predictions-2026.parquet` and `artifacts/model5/final.csv`. The [diagnostic](../tools/m5_accuracy.py) reads the saved original and revised combinations, checks for duplicate decisions at each horizon and reports all six reaction-by-horizon groups as well. It changes no models or trading rules.

The 95% intervals use 5,000 draws of 24 calendar months with replacement, seed 512. Each draw keeps all pairs in each selected month together and uses the same months for both models and the baseline. This preserves nearby overlapping outcomes within months. The intervals omit dependence across months, refitting uncertainty and effects of earlier research on these dates.
