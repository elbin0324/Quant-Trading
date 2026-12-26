# V27 · The system still trades mostly breakouts

**Research only. The model lost USD 2,161.40 on a simulated USD 30,000 account.** Of 198 entries, 194 followed the break and four went against it. The model lost USD 785 before modeled friction. The maximum marked drawdown was USD 2,257.86. Only 2022 was positive. This system does not support trading with real funds.

[Explore all 198 decisions](../artifacts/model27/report.html) · [Design frozen before replay](m27-plan.md) · [Inputs](m27-context.md) · [Learning](m27-learn.md) · [Account rules](m27-control.md) · [Fills](m27-paths.md) · [Statistical comparison](m27-stats.md)

## What counts as a level?

Only the high and low of each of two windows can start an opportunity. The pre-open runs from 08:30 to 09:30 Eastern and the opening range from 09:30 to 10:00. Freeze the level and a tolerance band based on the previous 20 completed minute ranges. A first breach one band beyond the edge, then a qualifying reaction 60–69 seconds later, can each trigger a decision. The opening range takes priority over a simultaneous pre-open breach. A later reaction can reference the other level. There is no learned ranking of simultaneous levels.

The model sees the 5- and 20-minute simple averages through their difference, their proximity to the main level and the available room for price to move. These averages cannot initiate a trade. It sees the current wick, body, recent progress, volume pressure, volatility, earlier rejection count, time near the level and interactions with nearby markets. It lacks the detailed path and activity of each earlier rejection. NQ and RTY passed the freshness check at 6,538 of the 6,544 decision times, volume at 5,620 and VIX at 2,595.

Yesterday's extremes, overnight extremes, VWAP and longer moving averages cannot initiate trades here. The [old SPY options experiment](m6-levels.md) lacked verified publication times and had only 17 mapped dates in 2026. There is no reliable intraday history of dealer positions in these inputs. Changing the underlying price can move calculated gamma at a strike even without any new option trades.

## One decision in detail

On January 4, 2021, ES crossed below the opening low of 3,736.50. At 10:07:54 the model estimated a one-contract short would lose $0.72 net. It waited. At 10:08:54 ES was at 3,733.50. The direct forecast for a one-contract short was now +$0.13. The estimated improvement in risk-adjusted session value was +$0.42. Selling two or three had higher direct forecasts but negative session scores. The model chose one.

The simulated entry at 10:09 was 3,733.25. At 10:26:39 the gain reached the first decision point of one initial risk unit. Keeping the trade with either a fixed target or a trail had a negative forecast relative to closing. The simulated exit at 10:26:45 was 3,728.50. The result was $23.75 gross and $20.03 net. This was the first funded trade chronologically. The third trade forecast +$3.35 and lost $24.94.

## What broke down?

| Continuous account | Trades | Gross USD | Friction USD | Net USD | Stressed net USD |
|---|---:|---:|---:|---:|---:|
| Joint, horizon through the session | 198 | −785.00 | 1,376.40 | −2,161.40 | −3,376.46 |
| Same model, horizon through this position | 203 | −905.00 | 1,610.76 | −2,515.76 | −3,930.82 |
| Joint with twice the position allowance | 198 | −785.00 | 1,376.40 | −2,161.40 | −3,376.46 |
| Mechanical one-contract sweep | 2,660 | −96.25 | 9,895.20 | −9,991.45 | −9,986.98 |

- **Forecasts missed the economics.** Direct forecasts on selected trades summed to +$328.28. Actual average net was −$10.92 per trade. Training assumes historical management rules. The annual actor may manage the position differently. These discrepancies cannot be assigned solely to direction or to exits.
- **The entry design cannot reach the desired frequency on these dates.** Of 6,419 feasible decisions, 257 had a positive direct forecast for some action. Only 198 had a positive day score on that same action. The first eligible order on each day must start with zero realized session P&L. Even allowing every decision after the earliest feasible approval gives only 569 entries in 1,482 sessions. See the [upper bound](m27-learn.md).
- **Exposure changed more than direction.** Against the position-only comparison we saved $234.36 in fees out of a total $354.36 improvement. Increasing the planned risk cap to $240 changed zero orders. In 41 of 198 trades the final loss exceeded the original reserve. Protection triggers a delayed order and cannot guarantee the exit price.
- **Exit flexibility was rarely used.** Only 77 positions reached an actionable +1R review. Of those, 46 used a fixed target, 16 a trail, 14 an immediate liquidation instruction and one a partial exit with a runner.
- **Correction to V24.** Of 442 incremental trades, the comparison account was occupied on 62 and blocked by the $20,000 floor on 380. Our earlier attribution to faster exits alone was wrong. [Complete reconciliation](m27-origin.md).

## What should change next?

The next research question is whether repeated visits across many price references become predictable when their histories are preserved. A previous [broad swing detector](m21-events.md) alone gave weak evidence, so simply adding more levels has little support.

1. Represent previous session and overnight extremes, confirmed swings, session VWAP and multiple moving averages as potential sources of a decision. Group overlapping bands, retain individual identities and distances, and compare competing levels on the same clock. Store how each visit approached, penetrated, recovered and retested, including volume, candle shape, elapsed time and follow-through observed before now.
2. Evaluate wait, rejection, continuation and confirmed retest under the same position, cost and exit rules. Compare the probability of reaching each barrier first, time to resolution and realized net at the delayed fill. Evaluate the whole account. Keep abstention available and report activity across all scheduled sessions.
3. Fix the alternatives before measuring them. Compare rolling and expanding training windows using chronological validation inside the training period. Reserve newly collected sessions for the final test. Test options walls only with timestamped sources, explicit availability delays, an ES basis adjustment and a separate estimate of changes driven solely by spot movement.

These are proposed experiments. The V27 results include none of these additional triggers. There is no evidence yet that adding them would turn a profit.

## Reproduce

The ZIP provides tracked source plus derived evidence for V23, V24 and V27. From its root in a Python 3.11+ virtual environment run the following.

```sh
python -m pip install '.[research]'
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m unittest discover -s tests -p 'test_m27*.py'
python -m tools.m27_study check --refit
python -m tools.m27_report
```

Omit `--refit` for a faster replay using the saved coefficients. The check verifies digests, replays 324,940 alternative settlements, verifies the earlier funded paths and reconstructs 16 account scenarios. The optional refit rebuilds the training responses from the saved states. To generate new result files from those states use `python -m tools.m27_study fit` and then rebuild the report. The separate `extract` command requires the original private price archive and writes new input tables.

Each January the model fits on earlier years only, starting with 2020 data. Training on a full 2025 and testing January 2025 would reveal the future. The annual schedule, history length and downside penalty are research choices. These years have been repeatedly examined, so the results are exploratory. The replay covers 1,482 scheduled full sessions from January 4, 2021 through December 11, 2026. It uses ES snapshots roughly three seconds apart with MES economics. The delays of at least six and twelve seconds and round-trip costs of $3.72 and $6.22 are modeling assumptions. There is no one-second bid/ask feed, guaranteed stop, overnight entry search or live IBKR execution.
