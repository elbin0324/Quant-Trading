# Model 13 · How the learner picks a side

Suppose buying at a prior high wins 55% of the time after weighting each outcome by how much better one side does than the other. Suppose choosing the better side would add an average 0.60 units of stop risk over a coin toss. The estimated benefit of buying is then (2 × 0.55 − 1) × 0.60 = 0.06 units. With a ten-point MES stop, one unit is $50 and the benefit is $3. If both sides average zero gross together, buying still projects a **$0.72 loss** after the $3.72 round trip.

The [participation test](m13-plan.md) can take that trade if 0.06 clears the cutoff from earlier sessions. The positive-net control skips it. Both choices use the same forecasts. The activity score measures how much directional advantage the model expects, and its usefulness has to be tested on later fills.

## What the training observations represent

For every eligible decision, simulate a protected long and short at ordinary delays. Use the two net outcomes in dollars, L and S. The stops can exit at different times. Let R equal the planned stop distance times $5, before fees. Set d to +1 at a prior high and −1 at a low, retaining that sign on retests. Following means buying at a high or selling at a low.

Define D = d × (L − S) / (2R). The absolute value of D is the advantage of the better side over a coin toss in stop units. The [learner](../quant/m13_learn.py) fits three models.

| Field | Training target | Loss and weighting |
|---|---|---|
| `p_follow` | Whether D is positive | Binary log loss weighted by the absolute value of D. Ties carry zero weight. |
| `mag_r` | Absolute value of D | Poisson loss with a log link. Every pair gets one vote. |
| `raw_common_r` | ((L + S) / 2 + $3.72) / R | Squared error. Every pair gets one vote. |

For example, a correct decision with a four-unit advantage contributes four times as much to the classifier as one with a one-unit advantage. The resulting share estimates the fraction of total advantage on which following wins. Ordinary hit rate gives both decisions equal weight. At a fixed decision state the true weighted share p and mean magnitude M satisfy E[D] = (2p − 1) × M. Separate fitted models can misestimate either term.

If either outcome is unknown, omit the pair from training. Keep every known gap exit and extreme payoff at full size. A cancellation earns zero on both sides. It contributes zero magnitude and $3.72 / R to the common target. These conventions put the fee back before fitting and deduct it once when reconstructing projected net. Training includes overlapping opportunities, even if an existing position would have prevented a fill. Later signal counts and account availability do not reweight them.

## Turning predictions into orders

1. Set `edge_r` to the absolute value of (2 × `p_follow` − 1) × `mag_r`. Ranking in risk units avoids automatically promoting a signal just because its stop is wider.
2. Halve `raw_common_r` to obtain `common_r`. The common component can reflect the two exits' different stop times. The fixed half weight reduces the influence of noisy shared gains or losses. The shared dollar estimate B is R × `common_r` − $3.72.
3. Compute the signed long advantage A = d × R × (2 × `p_follow` − 1) × `mag_r`. The net forecasts are `p_long` = B + A and `p_short` = B − A. Choose the higher forecast, following on an exact tie. The economic control requires `score` = max(`p_long`, `p_short`) / R strictly above zero.
4. The participation policy instead requires `edge_r` at or above the historical cutoff. The prior quarter determines one annual tail fraction from completed trade counts alone. For fraction k/200 and n scores from up to 63 preceding scheduled sessions, sort those scores from low to high and use zero-based index floor((200 − k) × n / 200). Every opportunity that day faces the same cutoff. The current day's signal count, realized fills and future opportunities never enter the ranking. Open positions and risk checks can still prevent an order.

## Timing and reproducibility

For evaluation year Y, fit on the main archive from 2020 through September of Y−1. Use the same model to score the next three months for calibration and all of Y for evaluation. The separate one-second sample receives predictions only. No scoring row needs an outcome.

The 94 inputs comprise 50 [swing and reaction measurements](../quant/m13_signal.py), 43 [context fields](m12-context.md) and the stop distance in points. All are available by the decision. The shifted reference map, alternative exit results and stressed execution fields stay out of training. Each histogram gradient boosting fit uses 48 rounds, learning rate 0.04, at most four leaves per tree, at least 80 rows per leaf, 31 bins, L2 penalty 20, seed 13026 and no early stopping. A constant target gives that constant. Without any directional weight the classifier gives each direction one half.

The [annual records](../artifacts/model13/fits.json) give the feature order, parameters, dates, counts and total directional weight. Run `python -m unittest tests.test_m13_learn` with the research dependencies to check weighting, signs, fee treatment, calendar boundaries, missing outcomes and independence from later rows.

## Which forecasts improved on simple estimates?

**The model predicted the size of the difference more reliably than its direction.** Across the 40,600 complete pairs, predicting magnitude reduced mean squared error by 3.9% relative to using the mean from each year's training sample. The signed estimate did about as well as forecasting zero. The results below cover every eligible decision in 2021–26 with both ordinary payoffs known. Eighteen of 40,618 decisions lacked a complete pair.

| Forecast and loss | Constant reference | Model | Reference | Model minus reference, 95% interval |
|---|---|---:|---:|---:|
| Weighted directional log loss | Equal shares | 0.693232 | 0.693147 | +0.000085 [−0.000496, +0.000631] |
| Magnitude squared error | Training mean | 0.372197 | 0.387160 | −0.014963 [−0.017266, −0.012782] |
| Common squared error after shrinkage | Zero | 0.245396 | 0.245466 | −0.000070 [−0.000301, +0.000166] |
| Signed advantage squared error | Zero | 1.007190 | 1.007107 | +0.000083 [−0.000643, +0.000772] |

Lower loss is better. Log loss uses natural logarithms and weights each pair by the absolute value of D, leaving 39,979 nonzero weights. The squared errors use stop units and equal weight per pair. For signed advantage, compare (2 × `p_follow` − 1) × `mag_r` with D. Among the 4,047 proposals that passed the activity screen, weighted log loss improved by 0.001575 but the interval for the difference still included zero [−0.005379, +0.002076]. These proposals can overlap. The [account and direction checks](m13-challenge.md) address how that translates to dollars.

The [component results](../artifacts/model13/components.json) include annual and recent periods. Reproduce with `python -m tools.m13_components` and check the calculations with `python -m unittest tests.test_m13_components`. Intervals use 5,000 paired draws of whole months with replacement, seed 4017, keeping forecasts fixed. They omit uncertainty from refitting and repeated analysis of this history.
