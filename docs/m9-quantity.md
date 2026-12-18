# Model 9 · What does a third contract buy?

## Protocol before comparing sizes

Use the same [14,450 Model 8 signals without frequency limits](m9-partial.md#no-frequency-limits). The two-contract results are already known. This historical diagnostic compares position sizes on a common signal stream and common loss budgets. No forecasts are retrained. Keep the original forecast's side, including conflicts with the setup, and the full $3.72 ordinary cost screen under stress.

Before entry, set the [stop S](m9-exits.md) from the band, price history through the trigger and volatility at first contact. Each MES requires S times $5 plus its own round-trip costs. All sizes share a $240 limit per position, $300 plus realized session net and a $20,000 equity floor. Fixed sizes of one, two or three skip a signal if the entire position cannot fit. Variable size takes the largest affordable whole quantity up to three. Count otherwise available offers blocked by the position limit first, then those blocked by the session budget.

* **Runners** leave every contract open to its initial stop or time limit.
* **Staged exits** keep one runner. A second MES takes profit at half the original B distance, rounded outward to a tick. A third takes profit at B. All legs share S. Keep the other stops unchanged when a target fills. One MES is identical in both comparisons.

Use a single position and no windows, count limit, cooldown or fresh-contact rule. Rank by trigger, higher forecast net, earlier contact and then alphabetical setup. Accept a trigger as soon as the last leg exits. Stop the day after an interruption. Enter after at least six seconds and execute triggered exits after at least three. Combined stress doubles both delays and charges $6.22 per contract. Keep the 90-minute clock and segment cutoff. Use the established stale-price and interruption rules. Assume simultaneous fills at the same price regardless of quantity.

Start each account at $30,000 for 2021–23, 2024 and January 2025 through December 11, 2026. Compare ordinary and combined stress, counting idle dates. Show the numbers of positions and contracts, risk skips, fees, net, overruns, and drawdown at individual leg settlements and on observed marks. Separate results on common entries from those added or dropped. Use paired 95% intervals for daily change from 5,000 resamples of whole calendar months. Combined dollar totals across periods represent separate starts, including any suspension, and cannot describe a continuously funded account. Validate the two-contract controls against the previous replay. No size qualifies for live trading through this diagnostic.

## Replay results

**Adding a third runner increased the recent loss by $2,662.99.** During 2025–26 the three-runner account earned $6,618.75 before costs and spent $11,662.20 on 3,135 contract round trips, leaving a $5,043.45 loss. Giving the third contract its own target also failed to recover costs. The staged three-contract account stopped entering on October 6, 2026 after losing $10,030.17.

At a ten-point stop, three MES require $161.16 including ordinary costs. The $240 cap allows three up to 15.25 points, or 14.75 under stress. In the recent ordinary three-runner simulation the cap ruled out 86 otherwise available signals. The remaining session budget blocked another 1,177. Multiple signals can occur on the same date. The realized session loss passed $300 on 17 dates, up from 11 with two runners. Delays and interruptions can produce larger losses than planned.

### Same forecasts and budgets, different positions

Positions count entries, each of which can contain several contracts. Dollar figures cover January 2025 through December 11, 2026. Only the stress column uses doubled delays and the higher cost.

| Exit and size | Positions | Contracts | Costs | Net | Stress net | Realized / marked drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One runner | 1,505 | 1,505 | 5,598.60 | −3,742.35 | −7,895.03 | 4,608.00 / 4,801.75 |
| Two runners | 1,284 | 2,568 | 9,552.96 | −2,380.46 | −10,002.88 | 6,800.42 / 7,220.42 |
| Three runners | 1,045 | 3,135 | 11,662.20 | −5,043.45 | −8,070.09 | 8,720.85 / 9,293.34 |
| Variable runners | 1,168 | 3,290 | 12,238.80 | −6,852.55 | −10,022.61 | 9,178.67 / 10,134.74 |
| Two staged | 1,372 | 2,744 | 10,207.68 | −6,952.68 | −10,075.30 | 8,003.53 / 8,162.31 |
| Three staged | 1,012 | 3,036 | 11,293.92 | −10,030.17 | −10,045.08 | 10,473.03 / 10,549.28 |
| Variable staged | 1,118 | 3,202 | 11,911.44 | −10,028.94 | −10,090.04 | 10,471.80 / 10,539.30 |

The two- and three-runner accounts shared 1,016 ordinary entries. On those, the extra runner cost $1,604.52 net. The larger account also lost $229.89 on 29 new positions and missed 268 worth +$828.58. The 95% interval for the total daily difference was −$16.96 to +$5.06. Under stress three runners did $1,932.79 better than two, which suspended below $20,000. The stressed interval was −$13.71 to +$22.03. The ordering is uncertain.

With **three staged contracts**, the added leg targeting B lost $4,943.39 on its own. It reached its target 237 times, stopped 687 times, timed out 86 times and closed on two gaps. Only 235 positions exited at three distinct times. Across 997 common entries with two staged contracts, this additional leg lost $4,610.09.

Using the largest affordable size usually meant taking three. Variable runners took three on 1,028 entries, two on 66 and one on 74. With staged exits the counts were 1,010, 64 and 44. The [stale tape on November 20](m9-partial.md#replay-results) affected the one-runner and two-staged accounts. Some other accounts had already suspended or passed on the signal. The historical losses depend on which fills remained possible.

### Across the separate starts

Every size lost after costs in each period under both assumptions. The table sums the three independent ordinary runs. Large losses triggered suspensions and shortened exposure, so similar totals around −$30,000 can reflect three stops at the equity floor.

| Size | Runners net | Staged net | Periods suspended, runners / staged |
| --- | ---: | ---: | ---: |
| One | −18,346.94 | −18,346.94 | 1 / 1 |
| Two | −19,416.06 | −24,214.48 | 1 / 1 |
| Three | −24,678.66 | −30,124.02 | 1 / 3 |
| Variable | −26,978.41 | −30,131.03 | 2 / 3 |

### Reproduce

Use the [private inputs](m9-bridge.md#reproduce) and [two-contract reference](../artifacts/model9/partial-open.json). The [account replay](../tools/m9_quantity.py) uses a shared [settlement routine](../quant/m9_three.py) for three contracts. All twelve two-contract controls matched on trade counts, costs, net, risk skips, overruns and drawdowns. [Full data](../artifacts/model9/quantity.json) include the paired comparisons and a SHA-256 digest of this protocol up to “Replay results”, excluding trailing whitespace.

```sh
python -m unittest discover -s tests -p 'test_m9_quantity.py'
python -m tools.m9_quantity
```
