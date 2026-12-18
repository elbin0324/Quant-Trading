# Model 9 · Why did the account take just one recent trade?

**The forecasts almost never covered the $3.72 round trip.** From January 2025 through December 11, 2026, the [detector](m9-events.md) recorded 43,282 decisions. The model expected a positive gross payoff on 13,205. Only one exceeded expenses. The rolling threshold was zero on every recent signal. The account took the one qualifying trade. Removing the cooldown, window limits or daily loss limit could not have added another.

## When did participation fall?

The range of forecasts narrowed after the first year. By 2026 the highest gross forecast was $2.50. The [screen](m9-plan.md) requires strictly positive expected net even when the rolling threshold is zero.

| Year | Signals | Gross forecast SD | 99th percentile | Maximum | Above $3.72 | Dates above $3.72 | Completed trades |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 16,637 | $2.27 | $5.74 | $14.75 | 655 | 178 | 272 |
| 2022 | 22,812 | $0.93 | $2.85 | $4.82 | 31 | 28 | 30 |
| 2023 | 15,757 | $0.71 | $2.20 | $4.24 | 4 | 4 | 4 |
| 2024 | 17,141 | $0.85 | $2.14 | $4.84 | 7 | 6 | 6 |
| 2025 | 20,336 | $0.95 | $2.04 | $4.08 | 1 | 1 | 1 |
| 2026 through Dec 11 | 22,946 | $0.75 | $1.17 | $2.50 | 0 | 0 | 0 |

None of the 210 historical setup and exit comparisons across the six annual fits cleared the [paired uncertainty adjustment](m9-learning.md). Every joint forecast therefore used the symmetric exit. The adjustment mattered, but even the largest **unadjusted** forecast among all eight exits exceeded costs on only 115 recent signals across 65 dates. That is an optimistic upper bound for choosing among these forecasts with the same cost requirement. Selecting the largest estimate can reward noise.

## Why did gross forecasts stay small?

Let p be the estimated chance of positive gross, W the average win in dollars and L the average loss magnitude including flat trades. The forecast is the sum of two terms.

* **Win probability** contributes `(p − 0.5) × (W + L)`. A probability below half subtracts from the forecast.
* **Payoff asymmetry** contributes `(W − L) / 2`. Larger wins help, even if p is below half.

The chance required to cover expenses is `(L + $3.72) / (W + L)` on each signal. Estimated probabilities clustered close to half and often moved against the payoff advantage. In 2026 the probability term averaged −$0.62 and the size term added $0.18. Their correlation was −0.83. A higher chance of winning often came with a less favorable ratio of wins to losses.

| Year | Mean p | SD of p in percentage points | Mean required p | Mean probability term | Mean size term | Correlation of terms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 49.44% | 3.00 | 56.14% | −$0.30 | −$0.04 | −0.04 |
| 2025 | 49.29% | 1.38 | 55.01% | −$0.52 | +$0.24 | −0.72 |
| 2026 | 49.26% | 1.25 | 54.66% | −$0.62 | +$0.18 | −0.83 |

The 43,270 recent signals with resolved fills under every exit averaged −$0.22 gross on the baseline path, compared with −$0.36 forecast. The root mean squared dollar error was $55.97. Probability error measured by Brier score was 0.250106, slightly worse than the 0.25 from always predicting half. These aggregate checks offer little evidence that more extreme forecasts would have identified profitable trades.

## Did a setup or time window stand out?

| Recent setup | Signals | Mean forecast gross | 99th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Rejection including sweep | 18,983 | −$0.53 | $1.21 | $2.76 |
| Failed rejection | 4,858 | −$0.22 | $1.50 | $2.66 |
| Breakout | 11,714 | −$0.03 | $2.17 | $4.08 |
| Failed breakout | 4,202 | −$0.80 | $0.77 | $2.50 |
| Retest | 3,525 | −$0.22 | $1.90 | $3.38 |

During the 09:30–16:00 Eastern cash session, 15,815 signals produced a maximum forecast of $3.62. Outside those hours, 27,467 signals produced the only qualifying trade.

**December 18, 2025, 08:40:50 Eastern.** A long breakout with an 18-point bracket had p of 52.67%, an estimated win of $73.38 and an estimated loss of $73.04. It needed 52.42%. The probability term contributed $3.91 and the size term $0.17, leaving $0.36 after costs. The simulated entry was 6,831.50 and the target order filled at 6,849.25 for +$85.03 net. One outcome provides little evidence about forecast accuracy.

To trace that decision back to the coefficients, add the fitted log odds of winning to the log win-to-loss ratio. Each predictor contributes its probability coefficient plus its win coefficient minus its loss coefficient, multiplied by its transformed value. The trade scored 0.10691 + 0.00464 = 0.11155. It needed more than `log(1 + 3.72/L) − log(1 − 3.72/W)`, or 0.10171. The thirty-minute peer gap added 0.03900, trade side 0.02787, structural-to-baseline stop ratio 0.02013 and recent impulse 0.01594. The intercept subtracted 0.01453. These are selected terms on the log scale. They explain the fitted calculation and do not establish causes of the gain.

## Did regularization suppress too many forecasts?

After reviewing participation, we refit the baseline for diagnosis only. Each comparison changes one part of the original estimation. Removing calendar decay gives older signals equal weight before the crowding adjustment. Removing ridge lets the slopes vary freely while retaining the two-year half-life. Both keep the original training dates, shared resolved sample, observations and response definitions. The calculations stop at the gross forecast, before account decisions.

| Baseline fit | 2025 forecast SD | 2026 forecast SD | 2025 signals above cost | 2026 signals above cost | Recent dates above cost |
| --- | ---: | ---: | ---: | ---: | ---: |
| Registered | $0.95 | $0.75 | 1 | 0 | 1 |
| No calendar decay | $0.85 | $0.74 | 3 | 1 | 4 |
| No ridge | $1.94 | $1.87 | 187 | 163 | 196 |

Ridge materially narrowed forecasts. Even dropping it entirely left just **350 qualifying signals on 196 of 484 scheduled dates**, before conflicts or order limits. That falls short of both one trade per date on average and participation on 80% of dates. These are upper bounds on opportunity counts. This exercise says nothing about the profitability of the extra signals. The separate [participation study](m9-participation.md) examines accepting forecasts below expenses. [Model 9B](m9-direct.md) asks whether fitting the planned exit payoff directly can find more opportunities while still charging costs.

## Reproduce

Run the [audit](../tools/m9_sparsity.py) from the repository root with the research dependencies. The first command uses published offers, fits, ledger and summary only. The second also needs the archive dependencies and private Model 9 decision and ordinary path panels. Both print tables without writing files.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m9_sparsity
python -m tools.m9_sparsity --sensitivities
```

The private check uses a separate Newton solver with a minimum-norm least-squares step to handle redundant family terms without ridge. It first reproduces the registered baseline coefficients within 10⁻¹⁰ and all four outputs within 10⁻⁹ on 25,052 and 28,643 rows respectively for the 2025 and 2026 fits, each including its preceding calibration quarter. The script checks exact row order against both released tables. Calibration rows stay out of the fit for that evaluation year. All standard deviations use the population convention over triggers. Counts can include overlapping opportunities.
