# Model 13 · Learning from ordinary market observations

The [exploratory direction test](m13-prior-plan.md) asked whether the same market history could help predict a side when sampled independently of level reactions. The additional [predictors](../quant/m13_grid.py) use a regular clock during training. Every [entry opportunity](m13-signal.md) still uses its own observed confirmation time.

## Historical sample

The [builder](../tools/m13_grid.py) reads local ES, NQ and RTY observations. For each scheduled half hour beginning at 18:30 Eastern, use the first mark at or after that time, within ten seconds. Require the same 20-minute volatility history, [ES quality checks](m5-quality.md), rollover exclusions and 1,845 seconds remaining before the next scheduled closure. If that mark fails, skip the sample. The final possible grid point is 16:00 or, before June 28, 2021, 15:30 because of the scheduled 16:15 pause.

Simulate both sides with ordinary [delayed execution and protection](m13-exits.md). Keep their net dollars and initial stop distance. Each annual fit can read only preceding dates through the prior September. For the last fit this supplied 51,446 pairs over 1,264 dates from January 27, 2020 through September 30, 2025. Removing 19 incomplete pairs and 874 ties left 50,553 with directional weight. Two-hour outcomes can overlap. The [estimator](m13-prior.md) discounts their weights and penalizes large coefficients.

## Inputs at either clock

Use the latest observed mark at or before each lag boundary in the same uninterrupted segment. Let P be ES at the current time and P₅, P₆₀ and P₁₈₀ its prices five, 60 and 180 minutes ago. A is the typical minute range known at this time. Positive price changes always point upward, regardless of the approach to a level.

| Predictors | Definition |
|---|---|
| Four clock terms | Sine and cosine of 2π times session seconds divided by 86,400, and sine and cosine of twice that angle |
| Local move | (P − P₅) / (A × √5) |
| Earlier trends | (P₅ − P₆₀) / (A × √55) and (P₅ − P₁₈₀) / (A × √175) |
| Other index futures | Subtract the five-minute ES move from P₅ times the mean five-minute fractional return of NQ and RTY. Divide by A × √5 |
| Volatility and two interactions | Log base two of A clipped to [−2, 2], plus its products with the two earlier trend inputs |

Clip all four movement inputs to [−4, 4] before computing interactions. Use zero for a missing measurement. For each peer require a valid price change within the preceding 30 seconds at both endpoints. A missing quote, interruption, jump over 0.5% or 180-second freeze breaks continuity. Both peers must qualify. These asynchronous samples cannot establish a lead between markets.

## Replay checks

After building the private reaction tables, run `python -m tools.m13_grid --workers 3`. The two private tables are `grid.parquet` for training and `event_prior.parquet` for prediction under `artifacts/m13_private/`. The latter contains predictors at 40,551 distinct session timestamps. A many-to-one join restores all 40,618 decisions. The 111 timestamps shared by both tables had identical inputs. This overlap matters only across annual fits because each fit predates its evaluation year.

We also cut each tape at the first, middle and last observation row in each table on its first and last represented date per year. The middle index was the row count divided by two, rounded down with zero-based indexing. Rebuilding through each cutoff matched exactly in all 36 training and 36 event checks. Run `python -m unittest tests.test_m13_grid` for the [synthetic checks](../tests/test_m13_grid.py) of clock selection, stale peers, missing lags, clipping, interruptions and future-data independence.
