# V26 · How much overnight risk was affordable?

**A single proposal that neither account could afford earned more than the entire six-second gross result before funding.** On April 9, 2025 the hypothetical one-lot path gained $606.25 before charges. A price interruption triggered liquidation at a later observed mark. The 297-tick stop required a reserve of $374.97, above both position limits and the $300 daily allowance. Across all 524 proposals, including that conditional outcome, gross was +$488.75.

[Plan](m26-plan.md) · [Timed prices](../artifacts/model26/timed.csv.gz) · [Funded orders](../artifacts/model26/ledger.csv.gz) · [Accounts](../artifacts/model26/accounts.json) · [Risk analysis](../artifacts/model26/funding.json)

## One MES with a $120 limit

The classified NQ volume rule proposed buying on 524 of 930 usable nights. No more than one position was possible per scheduled date. All 1,482 dates count toward participation. April 30, 2026 was the last eligible date. Later dates with missing classified volume cannot tell us how the rule would have performed.

| Timed exit with a protective stop | Six seconds | Twelve seconds |
|---|---:|---:|
| Proposals above the position limit | 21 | 22 |
| Funded positions | 503 | 502 |
| Positions with a data gap | 16 | 16 |
| Gross result | −$452.50 | −$361.25 |
| Charges | $1,871.16 | $3,122.44 |
| Net result | **−$2,323.66** | **−$3,483.69** |
| Cumulative return on $30,000 | −7.75% | −11.61% |
| Marked drawdown | $2,762.93 | $3,772.96 |
| Settled loss exceeded reserve | 76 | 66 |
| Loss exceeded reserve at an observed mark | 101 | 115 |

The timed account lost money in every evaluation year at each delay. Changing the exit to a trailing stop and +3R target improved the same entries by $56.25 and $133.75. Both trailing accounts still lost money.

## Wider stops versus more contracts

Separate the effect of allowing a **larger stop on one MES** from the effect of taking **more MES at the same stop**. The one-lot $240 rows below assume every proposal within the cap can be funded. Other rows use the continuous accounts with the $20,000 floor.

| Timed exit | Six-second net | Twelve-second net |
|---|---:|---:|
| One MES at $120 | −$2,323.66 | −$3,483.69 |
| One MES at $240, before floor check | −$1,754.37 | −$3,250.65 |
| Up to three MES at $120 | −$5,468.39 | −$7,224.83 |
| Up to three MES at $240 | −$6,489.23 | −$9,994.00 |

At each delay, 18 proposals fit $240 but exceeded $120. They earned $569.29 and $233.04 on one MES before the floor check. They are different groups. The 188-tick reserve on March 8, 2022 came to $238.72 at six seconds and $241.22 at twelve. Removing each group's two biggest gains leaves **−$64.52 and −$243.27**. These few observations cannot establish an advantage for wider stops.

At six seconds, raising the cap on the scaled accounts added 329 contracts on 503 shared positions. Those additional contracts lost $1,590.13 after charges. The 18 new positions earned $569.29. The larger account lost $1,020.84 more overall. At twelve seconds, the larger account reached a floor denial on March 23, 2026. It could take only 16 of the 18 additional proposals. They lost $113.27. The first missed profitable opportunity on March 24 would have paid $291.28 after charges. Later smaller orders still fit until April 2.

Taking one early profit on the $240 trailing account reduced earnings by $357.50 and $346.25 on the original entries and quantities. With continuous funding, the changes were −$357.50 and −$589.44. The additional loss at twelve seconds included giving up ten trades that would have netted $344.41 under the original trailing policy.

## Reproduction

The [signal audit](../quant/m26_funding.py) checks the previous-hour timestamps, reported classified volume totals, signs of the NQ and ES selectors, the overnight grid, and exact rounding of planned risk. The [shared audit](../quant/m25_funding.py) checks two-hour settlements, cash, capacity, later admissions, annual returns and drawdowns. The archived inputs support checking the reported minute count and totals. The original minute files are required to reconstruct each minute's volume classification. As elsewhere, observed ES marks do not establish a price available to a MES order.

Run `python -m unittest tests.test_m26_funding` for synthetic comparisons with opposing signals, abstentions, delayed settlement and missing exits. Run `python -m tools.m25_study --overnight check` for the released records.
