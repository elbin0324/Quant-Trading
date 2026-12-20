# V25 · Did higher risk help the closing trade?

**The single-contract rule lost money even before costs.** In the six-second simulation, doubling the risk limit admitted some profitable positions. Looking at the full set of trades that needed the higher limit changed the picture. The larger account ran out of capital before it could take all of them.

[Plan](m25-plan.md) · [Account conventions](m21-account.md) · [Capacity and returns](../artifacts/model25/funding.json) · [Accounts](../artifacts/model25/accounts.json) · [Rolling starts](m25-windows.md)

## One contract

Across 1,482 scheduled dates there were 1,264 valid closing decisions. Four were unchanged since the previous close. The other 1,260 became proposals. A one-contract reserve equals $1.25 times R in ticks plus $3.72 or $6.22 round-trip friction. With a single decision each day, the $120 cap blocked every unaffordable proposal in the primary accounts. Neither primary account reached a floor denial.

| Single MES with timed exit and protective stop | Six seconds | Twelve seconds |
|---|---:|---:|
| Positions | 1,123 | 1,115 |
| Gross result | −$1,660.00 | −$1,282.50 |
| Modeled costs | $4,177.56 | $6,935.30 |
| Net result | −$5,837.56 | −$8,217.80 |
| Return on $30,000 across the study | −19.46% | −27.39% |
| Peak-to-trough marked drawdown | $5,863.64 | $8,234.08 |
| Loss exceeded reserve at settlement | 114 | 102 |
| Loss exceeded reserve at an observed mark | 152 | 165 |

A stop breach still requires a delayed sale. Trailing management changed the result by just +$12.50 and +$51.25 on the same entries. Closing an early piece on the $240 trailing account cost $592.50 and $682.50 when the original entry list and quantities were held fixed. Its funded result differed from the regular trailing account by +$25.91 and −$1.73, as the changed account lost access to later trades.

## Which trades became affordable?

At six seconds, one contract can fit the $120 limit through 93 ticks of R. Two can fit through 45 ticks, three through 29. The $240 limit raises those thresholds to 189, 93 and 61. At twelve seconds, each threshold drops by two ticks.

| Proposal group valued at one contract each | Six seconds | Twelve seconds |
|---|---:|---:|
| Fits $120 | 1,123 for −$5,837.56 | 1,115 for −$8,217.80 |
| Needs more than $120 and fits $240 | 130 for −$592.35 | 138 for −$1,230.86 |
| Exceeds $240 | 7 for −$64.79 | 7 for −$136.04 |

These are hypothetical one-lot settlements before checking the changing account balance. The six-second $240 account actually took 87 of the 130 newly affordable proposals. They made $672.61. The 43 it could no longer afford would have lost $1,264.96. The apparent benefit of admitting wider stops depended on which trades occurred before the account reached its floor.

## Does adding contracts improve returns?

Changing from one contract to as many as three under $120 added 603 contracts on the same six-second decisions. They earned $241.25 gross and incurred $2,243.16 in costs. The larger account lost $2,001.91 more.

| Funded change from $120 to $240, both up to three contracts | Six seconds | Twelve seconds |
|---|---:|---:|
| Shared timed entries | 980 | 660 |
| Net additional contracts on those entries | 1,091 | 752 |
| Result from changed size after costs | −$4,882.27 | −$4,243.69 |
| Additional trades | 87 for +$672.61 | 45 for +$93.85 |
| Trades displaced from the $120 account | 143 for −$2,073.80 | 426 for −$4,126.44 |
| **Change after subtracting displaced results** | **−$2,135.86** | **−$23.40** |

The $240 timed accounts lost $9,975.33 and $9,993.46. Keeping the position limits and disregarding the $20,000 floor would have produced losses of $15,673.86 and $22,350.03. The latter comparison is a sensitivity calculation outside the funded rules.

## Reading the evidence

The [audit](../quant/m25_funding.py) checks both signs and the original 72-point risk grid, reconstructs the stop width using integer arithmetic, checks uncapped timed settlements, then independently verifies the [ledger](../artifacts/model25/ledger.csv.gz), funding and posted balances. The same checks apply to the long-only account.

In `funding.json` use `primary` for the pressure signs and `long_` for the unconditional comparison. `capacity` reports one-lot groups and cap-only quantities. The funding effect equals actual timed net minus cap-only scaled net. `funded` carries each year's ending cash to the next year. Dollar drawdowns within years start at that year's opening balance. Cumulative marked drawdown as a percentage uses the original $30,000 denominator. The worst 5% statistic sums the lowest net results among active positions, rounding the count upward. `risk` reconciles quantity, early sales and changes in admission. Missing required outcomes withhold the affected totals. Run `python -m unittest tests.test_m25_funding` for adverse gaps, a size reduction without a rejection, ties and unknown prices.
