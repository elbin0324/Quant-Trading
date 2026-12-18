# Model 7 · Why did the linear model pick that side?

Run the [offline scorer](../quant/m7_score.py) from the repository root with Python 3.11 or later. The first command shows the four largest contributions by absolute value and groups the other 109. The second prints every term.

```sh
python3 -S -m quant.m7_score artifacts/model7
python3 -S -m quant.m7_score artifacts/model7 --all
```

The examples are the first short and first long submissions from the ordinary linear ledger in each final year, plus the first offer in each year that failed the forecast screen. The selection ignores realized returns. Times are seconds from the 18:00 Eastern session start. Dollar figures are forecasts for one MES.

| Session date | Trigger | Reaction | Long gross | Long after cost | Short after cost | Decision |
|---|---:|---|---:|---:|---:|---|
| 2025-01-02 | 1883 | Reject | −1.31 | −5.03 | −2.41 | Cash |
| 2025-01-02 | 2364 | Reject | −4.25 | −7.97 | +0.53 | Short |
| 2025-01-02 | 56430 | Sweep | +4.45 | +0.73 | −8.17 | Long |
| 2026-01-02 | 1917 | Reject | −1.80 | −5.52 | −1.92 | Cash |
| 2026-01-02 | 58295 | Break | −4.79 | −8.51 | +1.07 | Short |
| 2026-01-07 | 58894 | Retest | +4.05 | +0.33 | −7.77 | Long |

## From a rejection to a short

For the second row, the symmetric barrier is 10.25 points away. At $5 per point the model scales each term by $51.25. It uses 66 market measurements, 19 transformed inputs and interactions, and seven terms for each of four reactions. The [feature builder](../quant/m7_learn.py) defines all 113. Each annual fit stores its own means, scales, coefficients and adjusted intercept.

1. Subtract the training mean from each input, divide by its training scale and clip the result to [−4, 4].
2. Multiply each clipped value by its coefficient and by $51.25. For example, `reject_flow` uses the last five minutes of volume weighted by the sign of each observed price change, divided by total volume. This approximates pressure without identifying the aggressor. Its value of −0.38495 becomes −3.55366 after scaling. With a coefficient of +0.007695 it contributes **−$1.40** to long gross.
3. The other 112 terms contribute −$3.60 in total. Adding the +$0.75 intercept gives −$4.25 long gross. Reverse the sign for a short and subtract $3.72 from each side. The short clears the $0 threshold by $0.53.

An offer must strictly beat its window's lagged threshold after costs. All six examples have a zero threshold. Even a passing forecast still faces the [account rules](m7-plan.md).

Raw zero can contribute after centering. At trigger 2364 the [availability rule](../quant/m7_state.py) sets the lagged RVX/VIX ratio to zero until 20:15 Eastern. That placeholder contributes −$1.04. The coefficient breakdown explains the fitted arithmetic, without establishing a market cause or a trading edge.

## Verification

The scorer reads the six engineered vectors in `explanations.json` and the annual fits under `fits/`. It checks the selected rows against `ledger.csv.gz` and `offers.csv.gz`, and requires matching decisions and gross forecasts within $0.0000000001. The examples cannot verify the underlying feed or every historical decision. With the private annual panels and research dependencies, regenerate them using `python -m tools.m7_explain artifacts/model7/explanations.json`. No refit is involved.
