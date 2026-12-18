# Model 8 · Why did Model 7 lose trades?

**The original forecast picked directions that earned too little to pay for trading.** From January 2025 through December 11, 2026 the model expected $4,085.96 before costs. The trades lost $580 even with free execution at the simulated marks. The $3.72 round trip on each of 819 trades added $3,046.68 to the loss, or **84% of the $3,626.68 deficit**. Costs were already in the forecast. The model overestimated the gross payoff by $5.70 per trade, with a 95% interval of $1.66 to $9.75.

Stops closed **294 of 421 losing trades**. Only 45 of those 294 would have finished profitable at the scheduled exit. Giving every trade more room also exposes the account to losses on paths that keep moving against it. The [risk comparison](m8-risk.md) tests wider stops and larger positions in full accounts.

## How the losses and wins added up

These are [Model 7](m7-results.md) ordinary simulations on one MES using sampled ES prices. Each period starts with $30,000. The original uses equal stop and target distances. The exploratory adaptive refit uses fast exits on rejections and sweeps, and lets breaks and retests run without a target. It also changes the forecasts, sides and entries.

| Period | Policy | Losing trades / fills | Losses at stop / time / gap | Losing net | Winning net | Forecast net | Actual net |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | Original | 667 / 1,308 | 401 / 263 / 3 | −$33,906.24 | +$30,479.23 | +$4,254.19 | −$3,427.01 |
| 2024 | Original | 206 / 417 | 127 / 78 / 1 | −$10,698.82 | +$10,901.33 | +$800.67 | +$202.51 |
| 2025–26 | Original | 421 / 819 | 294 / 126 / 1 | −$28,378.62 | +$24,751.94 | +$1,039.28 | −$3,626.68 |
| 2021–23 | Adaptive | 625 / 1,132 | 366 / 259 / 0 | −$30,213.75 | +$28,736.46 | +$2,971.78 | −$1,477.29 |
| 2024 | Adaptive | 174 / 279 | 107 / 67 / 0 | −$9,157.28 | +$5,910.65 | +$408.03 | −$3,246.63 |
| 2025–26 | Adaptive | 293 / 531 | 205 / 88 / 0 | −$21,239.96 | +$23,125.89 | +$648.66 | +$1,885.93 |

Of the 421 recent original losses, 411 already lost money before costs. Two were flat and eight had small gains. All ten that became losses after costs were time exits. Original stops lost $24,848.68, time exits lost $3,487.47 on losers and earned $2,833.54 on winners, and one data gap lost $42.47. The 280 target exits earned $21,918.40. Rejection trades contributed the largest deficit across setups, losing $2,059.58 on 264 fills after including winners.

Adaptive lost **more often** in the recent period, 55.2% against 51.4%. Its 205 stops lost $18,497.60 and 88 losing time exits lost $2,742.36. Ten of those time exits lost money only after costs. Its winners averaged $97.17 against an average loss of $72.49. The original averaged $62.19 on wins and lost $67.41 on losses. Dropping the two best adaptive sessions leaves −$60.44.

Even the adaptive break profit combines two different trades. It earned $1,029.78 following 326 breaks, including one $1,148.78 short, and $1,568.18 trading against 106 breaks. Both groups lost money in 2024. The [forecast review](m7-calibration.md) and [Model 8 design](m8-debate.md) explain why simply following a break needs its own test.

## Could we have cut losers earlier?

In 2025–26, 351 of 421 original losers and 255 of 293 adaptive losers briefly showed enough profit to cover costs. Three ticks earn just $0.03 net. For a larger move, only 109 original losers and 108 adaptive losers traveled at least half their planned stop distance in the favorable direction. Conversely, 103 of 398 original winners and 75 of 238 adaptive winners moved at least half a stop against the trade.

| Recent paths | Median best move | Median adverse move | Median time to stop fill | Stopped in first five minutes |
| --- | ---: | ---: | ---: | ---: |
| Original losses | 3.75 pts | 14.75 pts | 27 min 52 s | 23 / 294 stops |
| Adaptive losses | 5.50 pts | 16.50 pts | 28 min 46 s | 22 / 205 stops |

The moves use every sampled mark from entry through exit, including the wait after triggering an exit. The first observed stop breach overshot the planned price by $721.25 in total on original stops. The subsequent wait for the fill gave back $63.75 to the account, leaving $657.50 of extra loss already inside gross results. Adaptive's corresponding extra loss was $513.75.

For a timing check, exit if the first observation at least one minute after entry shows a gross loss and the position is still open with no exit pending. Wait at least three more seconds to fill, respecting interruptions and the scheduled exit. Keep all later entries fixed.

* **Original** would have closed 227 eventual losers and 171 eventual winners early. Saving $12,048.75 on losers cost $12,716.25 on winners, a $667.50 setback. The change was −$1,642.50 in 2021–23 and +$240 in 2024.
* **Adaptive** would have closed 153 eventual losers and 89 eventual winners early. Savings of $8,458.75 fell short of $9,266.25 forfeited, a $807.50 setback. The change was −$1,483.75 in 2021–23 and +$1,380 in 2024.

## What happened after a stop?

Start strictly after the recorded stop fill. Look for a mark that would cover the round trip by the original deadline. Count separately whether it came before price ever moved 1.5 stop distances against the entry. To test waiting, ignore both barriers and use the first observation **at or after** the deadline. That fill can arrive slightly later than the last eligible recovery mark. All comparisons below require uninterrupted observations through the time fill.

| Period | Policy | Clean / all stops | Touched net profit | Did so before 1.5× loss distance | Profitable at time exit | Change on clean stops |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | Original | 400 / 401 | 100 | 77 | 56 | −$778.75 |
| 2024 | Original | 126 / 127 | 29 | 19 | 18 | +$113.75 |
| 2025–26 | Original | 294 / 294 | 90 | 62 | 45 | +$70.00 |
| 2021–23 | Adaptive | 365 / 366 | 85 | 53 | 42 | −$1,578.75 |
| 2024 | Adaptive | 107 / 107 | 22 | 16 | 12 | −$441.25 |
| 2025–26 | Adaptive | 203 / 205 | 53 | 33 | 33 | +$1,460.00 |

Waiting improved 145 recent original stops by $10,721.25 and worsened 146 by $10,651.25. Three were unchanged. The $70 gain works out to $0.24 per stop, with a 95% interval of −$12.62 to +$12.04. Through the time fill, 181 paths moved at least 1.5 stop distances against the entry, 102 moved at least twice the distance and the worst loss reached $386.22. Across **all 818 continuous trades**, waiting also surrendered $776.25 on winners, leaving a $706.25 reduction.

Adaptive's 203 continuous stops gained $7.19 each [−$9.32, +$23.54] from waiting. Sixty-two reached twice the adverse distance and the worst time loss reached $443.72. Across all 528 continuous trades the change was +$1,202.50. Applying the original gap rule on the two excluded interrupted stops would subtract another $236.25. The missing original 2024 window had no usable time fill.

## Limits and reproduction

These checks hold entries and costs fixed. They can overlap, breach risk limits and change which later trades the account could take. A temporary profit on an observed ES mark offers no assurance of an executable MES fill. The [original clock](m7-exits.md) limits the planned hold to 90 minutes, ten minutes for fast orders, or 30 seconds before the segment ends if sooner. We made no claim about later recoveries. The archive lacks a separate minute cross-check for 158 recent original trades and 109 adaptive trades, including that largest short. These groups contributed −$1,254.01 and +$1,098.27 respectively.

The [audit](../tools/m8_losses.py) checks all six accounts against Model 7's published totals and replays the corresponding paths. Intervals resample calendar months with replacement 5,000 times using seed 4017. They condition on the observed trades and omit uncertainty from refitting, repeated historical research and dependence across months.

With the research dependencies and Model 7's `exit-ledger.csv.gz` and `alternatives.json` in `artifacts/model7`, run `python -m tools.m8_losses --published` for the ledger analysis. Omit `--published` with the original private session files under `data/m2` to include the path checks. Both commands print aggregate JSON. Run `python -m unittest tests.test_m8_losses` for the synthetic tests.
