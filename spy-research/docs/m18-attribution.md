# V18 · Why did waiting for a better price help?

**The 752 mandatory fills improved the entry price by $8,315 in total. On those same decisions, entering immediately would have lost $8,302.50 before costs.** Waiting left just $12.50 gross. With $1,857.44 of modeled costs, those mandatory trades lost $1,844.94. The strong improvement over immediate entry mostly offsets exposure to an unfavorable move.

[Protocol](m18-plan.md) · [Dated MES decisions](../artifacts/model18/passive.csv.gz) · [Cash attribution](../artifacts/model18/attribution.json) · [Calculation](../quant/m18_attribution.py)

## A matched decision

Of 2,849 scheduled clocks on 259 dates, 65 lacked required observations. Among the 2,784 supported clocks, 605 were idle under both rules and 2,179 allowed an order. Keep idle clocks at zero. Exclude missing observations from paired means and never assign them a price. No position competes for account funding in this comparison.

Compare a one-lot MES limit with a same-side immediate entry on exactly the same clocks. Both settle at the opening transaction of the minute beginning 15 minutes later. The hypothetical immediate trade uses the first print of the decision minute, which is itself needed to check eligibility. It is an accounting reference. A trader could not observe that print and assume the right to trade at it.

For a filled buy the entry improvement is $5 times opening price minus limit. Reverse the sign for a sell. Costs drop from $3.72 to $2.47 per completed round trip. On a missed order, subtract the immediate trade's entire net result. The sum of these three effects is the change in net. Apply the **same** fill assignment to all three terms.

| Optional fills included | Fills | Better price | Lower cost on fills | Missed trades | Change from immediate | Posted net |
|---|---:|---:|---:|---:|---:|---:|
| None | 752 | +8,315.00 | +940.00 | −2,155.31 | +7,099.69 | −1,844.94 |
| All | 862 | +9,530.00 | +1,077.50 | −2,707.01 | +7,900.49 | −1,044.14 |
| Losses only | 788 | +8,758.75 | +985.00 | −3,354.23 | +6,389.52 | −2,555.11 |
| Winners only | 826 | +9,086.25 | +1,032.50 | −1,508.09 | +8,610.66 | −333.97 |

Immediate entry on all 2,179 opportunities lost $8,944.63 after costs. On prices that traded through the limit, a fill was mandatory under the [study assumptions](m18-plan.md). A touch allowed a fill or a miss. The last two rows use hindsight to bound all assignments of the 110 optional fills. Neither row is an execution rule. Whether an immediate order would later be in the mandatory group is also unknowable when choosing an entry.

## How fragile is the loss?

| Assumptions | Immediate cost | Posted cost | Immediate net | Posted net range |
|---|---:|---:|---:|---:|
| Primary | 3.72 | 2.47 | −8,944.63 | −2,555.11 to −333.97 |
| First-minute crossings alone optional | 3.72 | 2.47 | −8,944.63 | −3,120.86 to −260.43 |
| Commission only | 1.22 | 1.22 | −3,497.13 | −1,570.11 to +698.53 |
| Higher friction | 6.22 | 3.72 | −14,392.13 | −3,542.55 to −1,364.03 |

The favorable assignment in the primary replay still needs $333.97 across 826 fills, about $0.40 or 0.32 tick per fill, to break even. If the queue cannot favor positive optional dollars over negative optional dollars, the best observed total is the larger of the mandatory-only and all-touch outcomes. Here that is −$1,044.14. With only commission and every touch filled, the net is +$33.36. A single tick of extra exit friction costs $1,077.50 on 862 trades.

## Does one period explain the result?

| Calendar period | Supported clocks | Immediate net | Posted lower | Posted upper |
|---|---:|---:|---:|---:|
| 2023 Q4 partial | 296 | −291.17 | −260.82 | −144.39 |
| 2024 Q1 | 681 | −1,880.38 | −311.71 | +204.99 |
| 2024 Q2 | 703 | −2,804.96 | −1,032.66 | −373.79 |
| 2024 Q3 | 708 | −2,637.99 | −654.89 | −24.71 |
| 2024 Q4 partial | 396 | −1,330.13 | −295.03 | +3.93 |

The least favorable posted result beat immediate entry in every quarter. Omitting each calendar month in turn left the favorable primary total between −$634.52 and −$38.63. Under delayed activation that range was −$560.98 to +$31.19.

The primary optimistic net averaged −$0.12 per supported clock. Its 95% interval from resampling whole dates was −$0.74 to +$0.50. The pessimistic net averaged −$0.92 [−$1.53, −$0.33], while its paired advantage over immediate entry was +$2.30 [+$1.58, +$2.99]. The 5,000 draws use seed 4017, keep both rules together and recompute the supported denominator. Date resampling allows co-movement within a date and does not preserve dependence across dates.

The negative upper bound excludes a profit on the observed supported clocks under the primary assumptions. New dates can differ. A reversal of this conclusion would need credible evidence of different executable exits or costs, different trade-through assumptions, or genuinely new observations. A better result versus a losing immediate order alone cannot justify taking the inventory risk.

Run `python -m tools.m18_attribution` with the published decisions and `python -m unittest tests.test_m18_attribution` for controlled checks.
