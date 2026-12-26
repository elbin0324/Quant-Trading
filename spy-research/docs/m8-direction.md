# Model 8 · Why did it buy after a rejection at resistance?

**The model often treated the move away from a level as a temporary setback.** An upward approach followed by a rejection ordinarily suggests a short. Model 8 could buy if its fitted forecast favored a renewed rise. The same logic could produce a short after a bounce at support.

From January 2025 through December 11, 2026 the primary account opposed the conventional direction on 530 of 754 trades. This happened on 217 of 238 rejections, 147 of 188 sweeps, 140 of 280 breaks and 26 of 48 retests. The combined price path and activity terms favored the override on 524 of those 530 trades. The combined clock, risk and market terms favored it on 501.

## How the trade screen amplified the effect

The [forecast](../quant/m8_learn.py) can favor either side. The score must also clear the $3.72 cost and a threshold learned from earlier dates. The account then takes the first feasible order within its position, risk and timing limits. Each fraction below counts **rejections** where the model opposed the usual side.

| Period | All triggers | Cleared screen | Filled | Net on overrides | Usual side on same fills |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 9,196 / 17,228 | 1,021 / 1,818 | 168 / 328 | +$232.54 | −$1,482.46 |
| 2024 | 3,697 / 5,556 | 534 / 653 | 108 / 126 | −$779.26 | −$24.26 |
| 2025–26 | 8,992 / 12,979 | 902 / 1,044 | 217 / 238 | −$2,327.24 | +$712.76 |

The recent override rate rose from 69.3% of signals to 86.4% after screening and 91.2% of fills. The model expected +$271.75 net on those 217 trades. The **121 longs lost $2,033.87**, versus +$1,133.63 on matched shorts. The 96 shorts lost $293.37, versus −$420.87 on matched longs. Each comparison holds the symmetric entry and exit fills fixed and charges one round trip. The advantage changed sign after development. A rule that reverses every conflict would need its own account test.

## Which terms pushed it toward the incoming direction?

The direct rejection coefficient continued to favor the usual side. It fell from +0.02901 in 2021 to +0.00372 in 2024, +0.00211 in 2025 and +0.00214 in 2026. Other terms readily outweighed it.

* After an upward approach, a falling price during the last 15 seconds produces a negative move. Its fitted coefficient was −0.02527 in 2025 and −0.01266 in 2026. A more negative move therefore pushed the forecast toward **buying**. A longer rejection hold also favored buying. The coefficients on signed hold time were −0.00890 and −0.01502.
* The model multiplies the frequency of changes in price direction by the usual trade side. For a short this makes the input negative. Its coefficients were −0.01188 and −0.01867, so choppier paths also pushed toward buying. These effects reverse for a downward approach. Coefficients apply to standardized, clipped and centered inputs.

The table adds each fitted term on the logit scale, oriented so positive favors opposing the rejection. Values are means multiplied by 100. A total of +15 corresponds to forecasting 53.7% of absolute movement toward the override. The forecast weights larger moves more heavily than smaller ones.

| 2025–26 rejections | Setup labels | Price path and activity | Clock, risk and markets | Level history and interactions | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| All 12,979 triggers | −0.35 | +5.38 | −0.09 | −1.08 | +3.85 |
| 217 overrides | −0.35 | +6.94 | +8.28 | +0.62 | +15.48 |
| 21 usual-side fills | −0.33 | +4.38 | −13.75 | −5.04 | −14.74 |

The path and activity terms favored an override on 51.7% of all rejection triggers in 2021–23, 94.9% in 2024 and 97.8% recently. They favored it even on 19 of the 21 recent usual-side trades. The clock and market terms separated these groups more sharply, favoring the override on 213 of 217 conflicts and none of the 21 usual-side fills. This describes how correlated inputs combined in a fitted model. It cannot establish why the market moved.

## Check the arithmetic

The [audit](../tools/m8_direction.py) uses the original annual coefficients and all 90 transformed predictors plus the intercept. It reconstructed 95,535 ordinary forecasts within $0.0000000001 and checked the selected sides, scores, thresholds and costs against the ledger. The clock group includes the intercept. Markets include ES, peers and volatility measures. Activity includes price reversals, relative volume and inferred pressure. The level group includes approach, prior visits, nearby levels and interactions with the setup. Rounding can affect displayed sums.

Run `python -m tools.m8_direction --published` for coefficients, counts and matched results from the Model 8 release. Omit `--published` with the private [reaction panels](m8-panel.md) to reconstruct the contributions. No model was refitted for this analysis.
