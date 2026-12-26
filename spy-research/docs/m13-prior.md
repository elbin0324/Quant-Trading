# Model 13 · Why a second forecast changed so few approved trades

The [exploratory direction test](m13-prior-plan.md) changed the proposed side on 7,559 of 40,618 decisions. **Only seven changes survived the original activity screen.** That screen already favors decisions with a large forecast difference between long and short. A second estimate often had little influence on the choice of side.

## Two estimates on one scale

The [original classifier](m13-learn.md) estimates the share of the directional advantage favoring a continuation. Convert it into the share favoring the long by using `p_follow` at a prior high and 1 − `p_follow` at a low. The [additional model](../quant/m13_prior.py) estimates the long share directly, using broader market conditions at regularly spaced observations. Average the two estimates and buy above 50%, sell below 50%, or keep the original choice on a tie.

For instance, if the original forecast is 54% long and the additional forecast is 49% long, their average still favors buying at 51.5%. Changing the side takes **both** a disagreement and a larger departure from 50% in the additional forecast.

| Comparison | All decisions | Passed the activity screen |
|---|---:|---:|
| Decisions | 40,618 | 4,047 |
| Original median distance from 50%, percentage points | 1.22 | 4.12 |
| Additional median distance from 50%, percentage points | 0.96 | 1.00 |
| Forecasts favor opposite sides | 18,258 | 1,767 |
| Additional forecast farther from 50% | 16,605 | 24 |
| Both conditions hold | 7,559 | 7 |

These counts come from joining the [original forecasts](../artifacts/model13/offers.csv.gz) to the [new shares](../artifacts/model13/prior.csv.gz) by date, contact second, approach sign, stage and trigger second. Apply the original `v13_side != 0` condition for the last column. The [account comparison](m13-prior-study.md) checks both the original entries and a fresh replay because an opposite position can exit at a different time.

## What went into the additional forecast

Use the [half-hour training observations](m13-grid.md) from 2020 through September of the year before each forecast. At each observation simulate the same protected long and short with the ordinary delays and fees. Call their net dollar outcomes L and S. If both are known and different, set the label to one when L exceeds S and zero otherwise. The weight is the absolute value of L − S divided by twice the planned stop dollars, then divided by four. The extra factor tempers the influence of overlapping two-hour periods. It cannot make the outcomes independent.

Fit one logistic regression with 12 coefficients. The inputs are the intercept, four smooth time-of-day terms, a five-minute ES return in points, two earlier ES moves, a five-minute peer gap, local volatility and its interactions with both earlier moves. Use the grid's fixed scaling. At every event apply the very same measurements as of its actual trigger. Multiple events at the same second receive the same market forecast.

For coefficient vector b, minimize the **sum** of weighted binary log losses plus 625 × sum(b²) / 2. Penalize the intercept too. The penalty favors a neutral 50% when the sample provides little information. Do not rescale the weights to sum to one. Solve from zero by Newton updates with an absolute gradient tolerance of 10⁻⁹. The [annual fit records](../artifacts/model13/prior-fits.json) include all coefficients in feature order. The first fit used 5,471 of 5,549 observations and the last used 50,553 of 51,446.

## Reproduce the comparison

With the private V13 panels and research dependencies, run these commands from the project root. The first two build market observations and [score the opportunities](../tools/m13_prior.py). The third uses the published decisions to replay accounts. The tests check coefficient equations, calendar cutoffs, tie handling and event alignment.

```sh
python -m tools.m13_grid --workers 3
python -m tools.m13_prior
python -m tools.m13_prior_study
python -m unittest tests.test_m13_prior
```
