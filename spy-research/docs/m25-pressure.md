# V25 · Did the final half-hour continue the earlier move?

Across **1,263 uninterrupted closes**, the correlation between the prior move and the final interval was **−0.0281**. A 95% interval from 20,000 whole-month resamples ran from −0.1060 to +0.0486. The rank correlation was −0.0303. These observations provide little evidence that the historical positive closing relationship continued in this sample.

## What the measurement captures

The [price diagnostic](../quant/m25_pressure.py) uses the [registered clock](m25-plan.md). Let P be the previous regular-session closing reference, O the 09:30 reference, M the current decision mark near 15:29:40 Eastern, and E the first uninterrupted observation at or after 30 minutes from that mark. The price predictor and response are

```text
X = (M − P) / P
Y = (E − M) / M
```

The four path rows for each date must agree on E and its timestamp, including when an interruption makes the reference unavailable. This leaves 1,263 of 1,264 evaluation dates with a clock. Four had no change from P to M and still enter the correlation. Of 1,259 nonzero signals, 598 correctly predicted the direction, 24 endpoints were unchanged and 637 moved the other way. Following the sign of X earned an average −0.916 basis points before trading frictions. The entry and exit marks in this calculation are descriptive references. The funded experiment also includes delayed fills, emergency stops, charges, admission checks and the account floor.

| Year | Uninterrupted pairs | Correlation |
|---|---:|---:|
| 2021 | 209 | −0.1250 |
| 2022 | 223 | +0.0348 |
| 2023 | 211 | −0.0056 |
| 2024 | 215 | −0.1006 |
| 2025 | 207 | +0.0423 |
| 2026 | 198 | −0.1618 |

To identify which portion of X contributes to the association, split it into `(O−P)/P` and `(M−O)/P`. Divide each component's covariance with Y by the product of the standard deviations of X and Y. The overnight component contributed −0.0408 and the cash session +0.0127, summing to −0.0281. Their standalone correlations differ because each has its own standard deviation. This arithmetic cannot identify actual hedger positions.

The 618 clocks with matching overnight and cash directions had correlation −0.0295. The 635 with opposite directions had −0.0205. Ten clocks had a zero component. These subsets describe stability only. The interval above resamples 72 calendar months with replacement, retaining all observed pairs in a selected month, and uses the 2.5th and 97.5th percentiles with seed 25025. This single association interval does not account for prior research choices, cross-month dependence or the separate portfolio comparisons.

## How much association could pay for an order?

The [earlier literature notes](m7-research.md) report a historical cash-index adjusted R² of 3.28%. For a scale illustration only, take its positive square root, 0.181, as a hypothetical correlation between pressure and a closing move in points. If those two variables are centered and jointly normal, following the sign has expected gross movement `correlation × closing SD × √(2/π)`. This approximation treats the adjusted statistic as a magnitude assumption and ignores changes in instrument, interval, sample and execution.

The measured standard deviation of closing moves was 12.31 points. The illustration gives +1.78 points gross under that assumed positive relationship. At the same volatility, covering $3.72 or $6.22 alone would require point-move correlations of approximately 0.076 or 0.127. The observed fractional-return association was negative and uncertain. Neither the illustrative calculation nor reversing the sample sign establishes a profitable trading policy.

`python -m unittest tests.test_m25_pressure` checks the decomposition, timing, ties, gaps, cost units, degenerate cases and resampling on synthetic data.
