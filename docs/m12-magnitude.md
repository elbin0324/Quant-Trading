# Model 12 · Can we tell when choosing a side matters most?

**The model could identify when the choice of direction mattered most.** Among the highest fifth of forecasts, 43.2% produced a large difference between protected long and short outcomes. In the lowest fifth, 7.4% did. Yet even in the top fifth the better side needed to be picked with 59.9% accuracy, weighted by dollars at stake, to cover ordinary costs. The [original](m12-learn.md) and [boosted](m12-extension.md) models each reached about 50.5%.

This [exploratory test](../tools/m12_magnitude.py) followed the original policy’s decision to pass on every trade. It used the existing opportunities, features and fills. The size forecast and group ranks never entered an order decision.

## What counts as a large difference?

For a single first return, let L and S be the gross dollars earned by buying and selling one MES respectively. Both protected trades have the same entry clock, original ten-minute deadline and stop distance. They can exit at different times. Call half the difference D = (L − S) / 2. The magnitude is the absolute value of D. This measures how much choosing the better side would add compared with a coin toss on that opportunity. It depends on the stop and delay as well as the underlying ES move.

A large difference means the magnitude reached at least one planned stop risk R, equal to the stop distance in points times $5. For example, with a three-point stop, a $20 long gain and a $10 short loss differ by $30. Half that difference is $15, exactly one R.

## Ranking and calibration

Train one classifier on all earlier ordinary pairs starting in 2020, then forecast the next calendar year. Repeat through December 11, 2026. The histogram gradient boosting classifier uses the [same settings](m12-extension.md) as the exploratory direction model, with binary logarithmic loss. It scores the first decision only. Canceled orders contribute zero. The 223,677 forecast pairs all had known outcomes.

Within each forecast year, rank probabilities and group them into fifths. Keep ties together. The ranks use the complete year's forecasts only to summarize results. The table pools the corresponding groups across years.

| Forecast group | First returns | In cash hours | Mean forecast | Observed large | Mean magnitude | Break-even accuracy | Original accuracy | Boosted accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Lowest fifth | 44,732 | 1.1% | 8.9% | 7.4% | $5.83 | 82.1% | 50.8% | 50.7% |
| Second | 44,737 | 7.6% | 17.8% | 16.4% | $8.43 | 72.3% | 50.9% | 50.7% |
| Middle | 44,740 | 28.6% | 27.6% | 26.2% | $12.87 | 64.8% | 49.8% | 50.5% |
| Fourth | 44,731 | 54.3% | 35.7% | 35.1% | $17.03 | 61.3% | 50.7% | 50.4% |
| Highest fifth | 44,737 | 64.8% | 42.0% | 43.2% | $19.80 | 59.9% | 50.5% | 50.5% |
| All | 223,677 | 31.3% | 26.4% | 25.7% | $12.79 | 64.9% | 50.5% | 50.5% |

The area under the ROC curve was **0.710**. A randomly chosen large outcome ranked higher than a randomly chosen smaller outcome about 71% of the time, giving half credit for ties. Annual values ranged from 0.646 to 0.745. The Brier score, or mean squared probability error, was **0.1716**. Lower is better. Forecasting the overall rate from prior years scored 0.1921. Using separate historical rates for cash hours and other hours scored 0.1871. The classifier's change against the latter was −0.0155, with a paired 95% interval of −0.0169 to −0.0142.

Because the highest group contained more cash-hours trades, we added a finer time-of-day comparison after inspecting the first results. Use the historical rate in each half-hour since 18:00 Eastern. If a slot lacks history, fall back to the broader cash-hours split. This scored 0.1846. The classifier improved the score by **0.0130** [0.0114, 0.0147], with improvements in all six years. Its advantage averaged 0.0070 during cash hours and 0.0156 outside them. The comparison left every forecast unchanged.

## Why larger differences still lost money

Let C = (L + S) / 2. A coin toss earns C before fees. If q is the fraction of total magnitude on which the better side was chosen, gross earnings across a group equal the sum of C plus (2q − 1) times the sum of magnitudes. The break-even share is q = 0.5 + (total fees − total C) / (2 × total magnitude). This calculation includes the effect of both stops. A cancellation carries no fee. The required percentage can exceed 100% when even a perfect choice cannot cover costs.

Forcing the preferred side on every opportunity in the highest group lost **$3.71** per decision under the original model and **$3.70** under boosting. The corresponding 95% intervals were −$3.95 to −$3.48 and −$3.95 to −$3.45. Under stressed costs and delays, the required share rose to 66.0% and losses reached $6.20 and $6.13 respectively. These forced-choice averages include opportunities that overlap. They measure direction before the entry screen and account constraints.

## Reproduction

Run `python -m unittest tests.test_m12_magnitude` and then `python -m tools.m12_magnitude` with the research and archive dependencies, rebuilt private yearly panels, and published original and boosted side forecasts. The [aggregate output](../artifacts/model12/magnitude.json) includes annual fit dates, time-of-day comparisons, ordinary and stressed outcomes. Intervals use [5,000 paired whole-month draws](m12-challenge.md) with seed 12026. They retain the original forecasts and group membership. This is a follow-up on previously examined data, with no independent forward test.
