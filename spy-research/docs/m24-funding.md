# V24 · What happened to the money saved by exiting sooner?

At six seconds, using the one-minute model to manage the original 2,660 hold positions recovered **$1,367.50**. The revised account took 442 more positions and lost **$1,371.74** on them. The account ended $4.24 worse off.

[Plan](m24-plan.md) · [Learned account](../artifacts/model24/accounts.json) · [Hold](../artifacts/model24/hold_accounts.json) · [Close when eligible](../artifacts/model24/flat_accounts.json) · [Comparisons](../artifacts/model24/stats.json) · [Position sizes](../artifacts/model24/risk.json)

## One MES, 1,482 scheduled dates

Every first qualifying sweep creates a proposal to trade outward. Capital, the daily loss allowance and the previous position determine whether it can be funded. In both scenarios the simulated account starts with $30,000. All dollars are USD. These are historical ES marks with modeled MES costs.

| Learned review | Six seconds | Twelve seconds |
|---|---:|---:|
| Outward proposals | 3,745 | 3,745 |
| Blocked by open exposure | 229 | 121 |
| Blocked by the loss budget | 2 | 0 |
| Blocked by the $20,000 floor | 412 | 1,912 |
| Entries | 3,102 | 1,712 |
| Dates with one to three entries | 996 | 540 |
| Eligible for review | 2,772 | 1,567 |
| Sent early exit at review | 1,272 | 584 |
| Gross | +$1,543.75 | +$666.25 |
| Modeled costs | $11,539.44 | $10,648.64 |
| Net | **−$9,995.69** | **−$9,982.39** |
| Last entry | April 9, 2026 | November 14, 2023 |

Trading stopped once the remaining capital could no longer cover a new reserve. On the common dates before any of the four primary trading accounts first rejected a proposal at the floor, V24 lost $8,805.93 over 1,154 dates at six seconds and $9,901.50 over 714 dates at twelve seconds. The V23 response rule lost $1,822.16 and $3,309.19 less over those same dates. The cutoffs depend on realized losses, so this is a descriptive comparison.

## Separate order management from later trading

First preserve the actual entries of the account that always keeps its trailing exit. Reprice its entries with the learned review, holding the number of contracts and round trips fixed. Then allow later decisions to use the updated position release times and capital.

| Learned minus hold | Six seconds | Twelve seconds |
|---|---:|---:|
| Hold entries | 2,660 | 1,684 |
| Improvement on those entries | +$1,367.50 | +$232.50 |
| Net on new entries | 442 for −$1,371.74 | 36 for −$288.92 |
| Net on displaced entries, repriced with learned exits | 0 for $0.00 | 8 for −$61.01 |
| Net change from rerouting, new less displaced | −$1,371.74 | −$227.91 |
| **Funded difference** | **−$4.24** | **+$4.59** |

A hold entry can become unavailable after the model changes earlier outcomes. Repricing those displaced entries using the same learned exits keeps the two effects separate. The gain on fixed entries measures an exit price difference. Both sides pay identical friction there.

## Higher risk and partial sales

Raising the split position limit from $120 to $240 admitted **zero new positions** at either delay. At six seconds it changed quantity on 149 of 1,065 common entries. The net increase of 124 contracts cost $1,056.28 on the runner exits after friction. Changing eligibility for an early sale added $245.00. The larger account also skipped 23 positions that had lost $814.66. The funded change was +$3.38.

At twelve seconds, sizing cost $676.18 on the same measure. Changing the early leg added $158.75, and 22 displaced positions had lost $516.00. The result was −$1.43. The $240 split account last entered on January 28, 2022 and ended at $19,978.49. A delayed liquidation can carry losses beyond the capital reserved at entry. These results give no reason to raise the limit.

## Checking a trade

In the [ledger](../artifacts/model24/ledger.csv.gz), select `full_dynamic` for one contract. Match date, decision second and scenario to the delay in [reviews](../artifacts/model24/reviews.csv.gz) and [actions](../artifacts/model24/actions.csv.gz). `trigger_s` records the instruction, `due_s` the earliest planned settlement, and `exit_s` the observed sale. An earlier stop or target remains binding, including on the review mark. In a split account, `early_exit_s` can describe a separate sale while the other contracts remain open. `touch_s` describes the +1R opportunity in the trailing alternative. It can disappear after a review exit even on a fixed-control row. The static leg, funding and payment remain unchanged.

Run `python -m unittest tests.test_m24_funding` for synthetic checks of delayed partial sales, ties, missing settlements, control assignments and altered instructions. The [review audit](../quant/m24_funding.py) checks every evaluated proposal and both directions of the underlying paths. The [account reconstruction](../quant/m21_reconcile.py) checks admission, quantities, costs and cash independently. Run `python -m tools.m24_study check` for the complete saved study, including trace replay.
