# V21 · What changed when we took profit or risked more?

**The learned single-contract account entered on only 40 of 1,482 scheduled dates.** Its ordinary result was +$231.98 after $245.52 of modeled costs. The always-trailing comparison earned +$345.73 on the same number of entries. Increasing size under the same $120 risk cap reduced the learned account’s result by $165.65. The stronger totals at a $240 cap depend on a small set of historical opportunities.

[Study design](m21-plan.md) · [Account summaries](../artifacts/model21/accounts.json) · [Approvals and trades](../artifacts/model21/ledger.csv.gz) · [Daily balances](../artifacts/model21/daily.csv.gz) · [Implementation](../quant/m21_account.py)

## How many entries could fit?

Of 102,015 evaluation visits, 93,204 had a planned stop distance R of 12–20 ticks. Only **one** of those FULL forecasts passed the ordinary $3.72 hurdle. Since each tick is $1.25, the gross edge as a fraction of stop dollars must exceed 2.976/R. That is 24.8% at 12 ticks and 14.88% at 20. At the other extreme, just 751 visits had R above 40 ticks, yet they supplied 77 of the 84 approvals. Fourteen approvals required more than $120 even for one MES. The largest forecast gross in 2021, 2023 and 2026 was $2.59, $2.59 and $3.02 respectively. No change in position size could admit a trade on those years’ forecasts.

The account accepts a preferred side only after the entry model clears costs. At each approval one position may be in flight, starting at order commitment. A new signal exactly at final settlement can use the posted cash. A partial sale leaves the position occupied. An interruption halts the account for that session. If any committed exposure lacks a price, later activity locks across years. The affected daily and whole-period results become unavailable. A known subtotal retains any partial sales already priced.

Each scenario starts at $30,000 and carries its own balance continuously. For one lot, reserve $1.25 × R plus full round-trip costs of $3.72 at six seconds or $6.22 at twelve. The maximum affordable lot count is the whole number that fits all three limits, subject to the policy’s one- or three-lot ceiling.

- The position limit is $120 in the primary experiment, $240 in the larger risk sensitivity.
- The daily allowance is $300 plus realized session net. A loss reduces the next allowance.
- Equity less planned risk must stay at or above $20,000. No deposits or yearly restarts occur.

The ledger groups excessive position risk and insufficient daily allowance under `loss_budget`. Both can apply at once. The [sizing audit](m21-risk.md) separates orders exceeding the original per-position limit. These checks use cash available at commitment. A delayed fill can lose more. The simulation assumes all lots see the same observed ES price and uses the MES dollar multiplier. It has no market depth, broker margin reconciliation or observed execution.

## Matched exits and funded accounts

Every position begins with the same delayed entry and stop. The learned manager chooses once at an actionable +1R to keep the fixed +2R target or activate a ratcheting stop and +3R objective. Under the split policy one lot tries to exit at +1R when at least two are held. All other lots follow the learned manager. Each instruction has its own full delay. One MES cannot be partially sold.

| FULL policy | Base entries / contracts | Base net | Base marked drawdown | Stress entries / contracts | Stress net | Stress marked drawdown |
|---|---:|---:|---:|---:|---:|---:|
| One fixed | 65 / 65 | +$203.20 | $882.05 | 65 / 65 | +$131.95 | $784.46 |
| One learned | 66 / 66 | +$231.98 | $987.02 | 66 / 66 | +$241.98 | $735.71 |
| One always trailing | 66 / 66 | +$345.73 | $987.02 | 67 / 67 | +$462.01 | $735.71 |
| Up to three learned, $120 | 66 / 86 | +$66.33 | $1,101.96 | 66 / 80 | −$93.85 | $910.56 |
| Up to three split, $120 | 66 / 86 | +$76.33 | $1,101.96 | 66 / 80 | −$117.60 | $910.56 |
| Up to three fixed, $240 | 68 / 173 | +$1,468.94 | $1,208.77 | 67 / 172 | +$1,248.91 | $954.58 |
| Up to three learned, $240 | 64 / 171 | +$1,398.88 | $1,850.29 | 69 / 178 | +$1,531.59 | $923.51 |
| Up to three split, $240 | 64 / 171 | +$1,756.38 | $1,819.04 | 68 / 176 | +$1,947.78 | $757.14 |

To isolate management, first reprice the original funded orders with their original quantities. Such a list can contain overlapping hypothetical positions. The separate funded replay allows order availability, size and cash to change. Three examples show why the distinction matters.

- At one MES, the learned exits added $123.75 on the 65 ordinary fixed entries. One newly available position lost $94.97. The funded improvement fell to $28.78.
- At $240, switching from fixed to split added $862.50 on the original ordinary entries. Across the 63 shared orders it added $841.25 at the original sizes, plus $95.09 from changed quantities. One new order lost $67.47 and five displaced orders had earned $581.43. The funded improvement was $287.44.
- To isolate the partial sale itself, compare split with learned runners under the same cap. At $240 it added $357.50 on identical ordinary entries and quantities. Under stress the same-list change was $253.75. A quantity change added $86.22 and a displaced loss added $76.22, for $416.19 total. At $120 the ordinary and stress changes were +$10 and −$23.75.

Across the ordinary learned runner accounts, raising the cap from $120 to $240 added $1,251.36 by resizing 56 of 61 shared positions. Three added positions lost $211.16 and five displaced positions had lost $292.35. The total increase was $1,332.55. Performance on a few historical dates cannot establish how much risk to take in future sessions.

## Risk and verification

At every observed mark from entry to final settlement, a sold leg contributes realized gross. Each open leg contributes its signed price movement from entry. Deduct all round-trip friction once from the first mark. Calculate the joint loss and high-water drawdown from that path. Tied settlements post together. Separate leg extrema cannot be added because they can occur at different times.

The ordinary $240 split book exceeded its reserve on 10 settled trades and 18 marked trades. It reached a $302.35 deficit from opening cash while a position was open. It never settled below that day’s $300 budget. The stressed account reached $314.88 and exceeded $300 even after settlement. Sampled ES marks can miss worse prices.

The ledger stores prices in quarter-point ticks, clocks in session seconds and money in USD cents. A blank balance on a blocked signal prevents leaking the result of an earlier open position. The runner fields describe the managed lots, and the early fields describe one separately instructed lot. The release clock covers all legs. Rows with no priced alternative cannot contribute a matched result. In the account comparisons, the funded difference equals management plus size plus added net less displaced net. The fixed-list result includes all original positions, including any later displaced orders.

The [independent reconstruction](../quant/m21_reconcile.py) takes the published calendar, events, paths, scores, ledger, daily table and account summaries. It reselects each approved side, tries the permitted quantities in descending order, settles each contract from its price and verifies funding, cash, risk totals and paired attribution. It checks the internal consistency of published excursion fields. Verifying the underlying extrema also requires the sequence of observed marks. Run `python -m unittest tests.test_m21_account tests.test_m21_reconcile` for synthetic paths and altered-table checks.
