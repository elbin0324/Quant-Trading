# Model 9 · Should we cut exposure halfway to the stop?

## Protocol before replay

Use all 14,450 [unrestricted Model 8 signals](m9-partial.md#no-frequency-limits), keeping their actual directions. Start each historical period at $30,000. Enter two MES together. Give both the same [structural stop distance S](m9-exits.md) and 90-minute deadline limited by the segment close. Neither has a profit target. Reserve the full initial risk on both contracts, capped at $240 and $300 plus realized session net. Suspend below $20,000. Allow one position at a time with no participation target, count cap, cooldown or fresh-contact requirement. A fill closing the last leg releases the account immediately. Interruptions end trading for that date.

At the first observed loss of at least half S since entry, make **one decision**. If the first such mark already reaches the stop, send only the original stop. A deadline or interruption also takes precedence. Otherwise close zero, one or two contracts. A sale or purchase to close is irrevocable. The remaining contract keeps the original stop and deadline. Enter after at least six seconds and fill early exits or stops after at least three seconds. Use the first eligible ES mark, including the original interruption and time-exit rules. Deduct $3.72 per completed contract. Stress doubles both delays and charges $6.22 per contract. It can change which mark triggers the decision.

Each year fit one ridge regression predicting the dollar benefit per contract of exiting early over keeping the runner, divided by S times $5. The paired costs cancel. Use all resolved ordinary opportunities reaching the checkpoint in **earlier calendar years** only, including those the account could have missed. Each represented date has equal weight, shared equally among its observations. Use the [state observed at the decision](../quant/m9_state.py), standardize with training weights, clip to four standard deviations and apply a 0.20 penalty on slopes with an unpenalized intercept. Use the same fit under stress. In 2021, or with fewer than 20 earlier dates, keep both runners.

If forecast improvement is positive through $1.25, close one. Above $1.25, close both. Otherwise keep both. One tick per MES is a fixed threshold for committing both contracts. With identical legs the half exit mechanically averages the two extremes on fixed entries. It is a way to reduce exposure when the forecast is small.

Compare with keeping both runners, always closing one and always closing both at the checkpoint. First hold runner entries fixed. Then rerun each account to include replacement trades and changes in capacity. Show the session calendar, closed and marked drawdowns, lost winners, rescued losses, and 95% descriptive intervals from 5,000 paired calendar-month resamples. Separate 2021 from years with forecasts. No threshold search, promotion or forward-test claim.

## Replay results

**The model cut many losses, but it surrendered more on trades that would have recovered.** From January 2025 through December 11, 2026, the ordinary account finished at $25,098.69. It made $5,321.25 gross across 1,374 positions and paid $10,222.56 in round-trip expenses. Keeping both contracts open until the original stop or deadline lost $2,380.46. The learned response increased that loss to **$4,901.31**.

| What happens at the first half-stop loss? | Development 2021–23 | Validation 2024 | Recent 2025–26 | Recent stress |
| --- | ---: | ---: | ---: | ---: |
| Keep both | −$10,014.50 | −$7,021.10 | −$2,380.46 | −$10,002.88 |
| Always close one | −$10,003.85 | −$6,210.73 | −$7,720.01 | −$10,013.33 |
| Always close both | −$10,002.08 | −$6,026.96 | −$8,546.20 | −$10,007.06 |
| Use the forecast | −$10,002.18 | −$5,909.05 | −$4,901.31 | −$10,135.06 |

The first three columns use ordinary execution. Each cell represents a separate account. All four ordinary development accounts and all four recent stressed accounts fell below $20,000 and suspended trading. Similar ending losses near $10,000 reflect that cutoff. The stressed learned account missed 559 otherwise available opportunities after suspension. On ordinary execution its recent drawdown was $9,704.85 at actual settlements and $10,062.29 on sampled marks, up from $6,800.42 and $7,220.42 with both runners.

### Why the loss grew

On 1,284 fixed recent runner entries, closing both at the warning reduced net by $4,832.50. Closing one cost exactly half that amount. The learned rule ordered reductions on 460 positions. **It projected an improvement of $3,284.82 and lost an extra $285.** It improved 382 outcomes and worsened 78. It saved $10,682.50 on losing positions, deepened other losses by $117.50 and gave up $10,850 on prior winners. Of 325 original winners, 51 became losses. No losing position became profitable.

Changing exits also changed later orders. The account lost access to 35 trades worth $690.85 under the revised management and added 125 worth −$1,545.00. This cost another $2,235.85. Together the two effects reduced net by $2,520.85. The paired interval for the daily change ranged from −$11.69 to +$0.53, including idle dates. Under stress, fixed exits cost $943.75, changes to later orders recovered $811.57 and the difference ended at −$132.18. The intervals describe the observed months and cannot account for earlier research on these same dates.

### Training and coverage

There were no earlier scored opportunities for the 2021 fit. All 1,535 ordinary development positions in 2021 therefore kept both runners, losing $9,785.40. In 2022 the development account completed only 12 more positions before suspension and traded none in 2023. Under stress it suspended during 2021. The predictor continued to learn from earlier years' simulated opportunities whether or not the account had been able to take them. A new account started each evaluation period.

| Forecast year | Prior ordinary checkpoints / dates | Ordinary positions | Decisions | Kept both | Closed one | Closed both |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 0 / 0 | 1,535 | 1,194 | 1,194 | 0 | 0 |
| 2022 | 3,700 / 222 | 12 | 10 | 7 | 0 | 3 |
| 2023 | 6,598 / 449 | 0 | 0 | 0 | 0 | 0 |
| 2024 | 7,535 / 631 | 870 | 717 | 392 | 102 | 223 |
| 2025 | 9,242 / 843 | 695 | 583 | 317 | 54 | 212 |
| 2026 through Dec 11 | 10,552 / 1,037 | 679 | 578 | 336 | 54 | 188 |

Two ordinary 2022 checkpoints lacked a resolved runner outcome and were excluded from later training. Every selected position in the comparisons resolved. The 66 predictors include the initial setup and forecast, elapsed time, observed excursion and reversals, the level and market context, and recent ES and peer moves. At the checkpoint the code truncates every tape before passing it to the state calculator. Reaching the full stop on the same mark precludes a second order. An original stop on the remaining contract can still trigger before the first reduction fills. A threshold touch alone does not establish a fill price.

### Reproduce

The [study](../tools/m9_defense.py) requires the original private Model 8 signal panels and ES observations, published Model 8 offers and [unrestricted two-runner output](../artifacts/model9/partial-open.json). It checks all six control accounts and withholds comparisons with unpriced positions. The [result](../artifacts/model9/defense.json) includes annual coefficients, raw checkpoint coverage, selected actions, matched and rerouted changes, and a digest of the protocol above. Under each period, the outer `both` key means stressed execution. The inner `both` means closing both contracts at the checkpoint.

```sh
python -m unittest tests.test_m9_defense
python -m tools.m9_defense
```

Historical ES samples omit intermediate extremes and cannot establish executable MES prices. The paired comparisons ignore market impact. This experiment supports no deployment or change in risk limits.
