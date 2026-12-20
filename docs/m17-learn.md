# V17 · What did the ETF inputs change?

**The ETF model approved 463 proposals. The same cash hours and ES measurements alone produced 17.** All models used the same $3.72 gate. Adding four market inputs changed the range of the estimates, especially in 2022. A wider range can increase activity even when forecast accuracy deteriorates.

[Protocol](m17-plan.md) · [Annual fits](../artifacts/model17/fits.json) · [Predictions](../artifacts/model17/learn.csv.gz) · [Paired errors](../artifacts/model17/stats.json) · [ETF contributions](m17-context.md) · [Dollar loss follow-up](m17-weight.md)

## A model that reverses when the price path reverses

V16 selected the incoming direction on every approved visit. V17 observes the market on a fixed half-hour clock and predicts a long and a short, even when no swing is being tested. The directional estimate must reverse when every signed predictor reverses. The model cannot learn a constant preference for buying.

At each eligible clock price a delayed long and short with the same planned stop distance in points. The stop starts from each fill and the two positions can end at different times. With one MES let L and S denote their ordinary gross dollars, and R = 5 × stop points. Two ridge regressions estimate different quantities.

* The **common** response is (L + S)/(2R). Use an intercept and the absolute values of each predictor after subtracting its training mean magnitude. For predictor x the term is |x| − mean(|x|).
* The **directional** response is (L − S)/(2R). Use the original signed predictors without an intercept or centering.

Fit each January with all earlier years starting in 2020. Retain only observations with both gross results priced, including known gap settlements. Exclude cancellations and unknowns. Use equal weight per eligible pair and leave the responses uncapped. Minimize summed squared errors plus 1,600 times the sum of squared coefficients, including the common intercept. The penalty is fixed across years and predictor sets. As history grows, the data have greater influence relative to this penalty.

Multiply predicted responses by R to obtain C and D in dollars. Buying forecasts C + D and selling forecasts C − D. Enter the better direction only when C + |D| exceeds $3.72 by more than $10⁻¹² and D is nonzero. Stress uses the original estimates and gate. A negative C can rule out a trade with a promising direction. A positive C can admit one even if the direction estimate alone falls short.

## Four fits and one combined account

The first three fits use eleven possible half-hour clocks per eligible date, 10:30 through 15:30 Eastern. The all-hours fit also includes other valid futures clocks between 19:00 on the prior evening and 16:00 on the session date. All times use only the data available at the clock.

1. **Momentum** uses the past 15-minute ES move divided by the stop distance. Its coefficient can favor continuation or reversal. Following the last move mechanically is a separate control.
2. **ES** adds a 15-minute move observed one minute earlier, the first ten minutes of the latest move, close location, recent price pressure, extension beyond a frozen earlier range and three responses to that extension. The lagged move aligns with the ETF interval.
3. **Breadth** adds the average of XLK, XLF, XLP and XLY returns less SPY, the mean sign of those four returns, XLY less XLP and HYG less TLT. Scale the three fractional spreads by 500. All components need a valid observation at both ends of the lagged window. Use zeros for unavailable ETF terms in training and the exact separately fitted ES forecast when evaluating an unavailable window. This fallback applied to 1,949 of 14,566 cash clocks.
4. **All hours** uses the nine ES terms on the full eligible schedule. The combined account takes breadth decisions on cash clocks and the all-hours decisions elsewhere. It requires no further fit.

| Model, 2021 through Dec 11, 2026 | Scored | Approvals | Dates with approvals | Buys | Needing positive C to cover cost | Maximum projected gross |
|---|---:|---:|---:|---:|---:|---:|
| Momentum | 14,566 | 0 | 0 | 0 | 0 | $2.08 |
| ES | 14,566 | 17 | 13 | 4 | 9 | $5.88 |
| Breadth | 14,566 | 463 | 269 | 215 | 108 | $17.50 |
| All hours | 53,213 | 5 | 5 | 2 | 3 | $4.42 |

These are proposals before occupancy and loss budgets. The penultimate column counts approvals with |D| at or below cost. The mean C among breadth approvals was $0.67 and mean |D| was $5.24. Actual ordinary gross averaged $2.34 per proposal. Adding ETF terms increased the average paired squared dollar error by 1.57 [−1.47, +4.03] compared with the cash ES model. The directional part accounted for 1.56 of that difference. The interval uses paired calendar months and cannot correct for reuse of the same historical archive.

## Why the activity varied

| Forecast year | Paired cash training rows | All-hours training rows | Effective directional degrees of freedom, breadth | XLY − XLP coefficient | HYG − TLT coefficient | Breadth approvals |
|---|---:|---:|---:|---:|---:|---:|
| 2021 | 1,958 | 7,166 | 2.27 | +0.0154 | +0.0183 | 76 |
| 2022 | 4,365 | 15,719 | 3.31 | +0.0229 | +0.0262 | 282 |
| 2023 | 6,892 | 25,309 | 4.18 | +0.0153 | +0.0273 | 49 |
| 2024 | 9,311 | 33,832 | 4.69 | +0.0059 | +0.0161 | 14 |
| 2025 | 11,817 | 42,640 | 5.12 | −0.0026 | +0.0107 | 31 |
| 2026 | 14,237 | 51,626 | 5.52 | −0.0046 | +0.0079 | 11 |

A 20 basis point spread equals one predictor unit. At a twenty-point stop that unit of XLY minus XLP contributed about +$2.29 to the 2022 directional estimate and −$0.46 to the 2026 estimate, with other terms held fixed. The coefficient is conditional on the other inputs. By itself it cannot establish that the spread caused or predicted a price move. Effective degrees of freedom sum h/(h + 1,600) over eigenvalues h of the predictor cross-product matrix.

There is also a scale mismatch. For an identical dollar forecast error the training loss at a four-point stop is 25 times its value at a twenty-point stop. Yet $3.72 translates to 0.186 of the smaller R versus 0.0372 of the larger. Sector spreads can also grow on volatile days. Of 463 approvals, 225 occurred at the twenty-point cap, including all 42 from 2025 onward. This observation motivates caution about interpreting the model's most confident estimates.

## Reproduction

Run `python -m tools.m17_learn` and `python -m unittest tests.test_m17_learn` with the research dependencies. The [learner](../quant/m17_learn.py) reads the published clock, breadth and paths tables. Annual records contain ordered terms, the vector of training mean magnitudes, common coefficients beginning with the intercept, directional coefficients, root mean square inputs and fit support. The estimate uses all eligible training rows in the specified clock population, regardless of future account availability.

For a fresh clock in a scored year, call `quant.m17_learn.predict(clock, breadth, fits[year])` with the year as a string. Only valid clock inputs and aligned ETF rows are needed. Out-of-scope cash predictions remain blank with side zero. Replaying the 2026 clocks from saved estimates reproduced every published score. Synthetic tests check sign reflection, the common term, fallback, chronological exclusion, clipping checks and coefficients against augmented least squares.
