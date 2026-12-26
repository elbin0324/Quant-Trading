# V16 · Would the same entries benefit from a longer trade?

**The larger target added $1,180 on the original 521 V15 fills after allowing more time.** Those same trades lost $299.93 under the wider rule from 2025 onward. More positions stopped out, more exceeded their planned risk and the uncertainty on the improvement includes a loss. The longer trades also changed which orders the account could take.

[Protocol](m16-plan.md) · [Exit records](../artifacts/model16/paths.csv.gz) · [Paired comparisons](../artifacts/model16/paths.json) · [Rerouted accounts](../artifacts/model16/accounts.json)

## Changing one exit rule at a time

Start from every [V15 first visit](m15-timing.md) still inside the two decision prices. Let P be the pivot price and H the original swing reversal distance. Round H/2 upward to a tick to get B. For a long, the adverse boundary stays at P − B. For a short it stays at P + B. Enter at the identical observed ES mark in every comparison and simulate one MES at $5 per point.

| Rule | Favorable boundary for long / short | Time limit after contact |
|---|---|---:|
| Early, the V15 baseline | P + B / P − B | 10 minutes |
| Bridge, more time | P + B / P − B | 30 minutes |
| Wide, farther target | P + H / P − H | 30 minutes |

In every rule the first observed crossing initiates an exit. The order stays committed through the entry delay. Use the first observed mark at or after the earlier of crossing plus delay and the scheduled deadline. A delayed crossing at or after that deadline counts as a time exit. Gaps can override either. Ordinary delays are six seconds per leg with a $3.72 round trip. Stress uses twelve seconds and $6.22. All visits already require at least 30 minutes 45 seconds before a scheduled pause.

## Same side, same opportunities

V15's secondary screen approved 529 proposals, all in the incoming direction. Its ordinary account completed 521. Its stressed account completed 515. Each row below holds its original list fixed even if a longer trade would block another. Totals include costs. The final column measures the mean change per entry with a 95% interval.

| Fixed list | Count | Early | Bridge | Wide | Wide minus early per entry |
|---|---:|---:|---:|---:|---:|
| All proposals | 529 | +$433.37 | +$700.87 | +$1,975.87 | +$2.92 [−2.67, +6.95] |
| All proposals, stress | 529 | −$991.63 | −$665.38 | +$513.37 | +$2.84 [−3.04, +7.11] |
| Ordinary fills | 521 | +$840.63 | +$949.38 | +$2,129.38 | +$2.47 [−2.72, +6.39] |
| Stressed fills | 515 | −$523.30 | −$407.05 | +$775.45 | +$2.52 [−3.09, +6.76] |
| Ordinary fills from 2025 | 294 | −$202.43 | −$63.68 | −$299.93 | −$0.33 [−11.49, +5.00] |
| Stressed fills from 2025 | 288 | −$1,038.86 | −$918.86 | −$938.86 | +$0.35 [−11.47, +6.30] |
| Ordinary fills from August 2026 | 67 | −$57.99 | +$124.51 | −$101.74 | −$0.65 [−28.32, +5.34] |

On the ordinary 521, extending the clock changed 175 exit times and added $108.75, or $0.21 per entry [−$2.30, +$2.27]. Extending the favorable boundary changed 228 exit times and added $2.26 per entry [−$1.51, +$5.19]. The same $1,938.12 of fees applied throughout. Replaying each rule with account constraints produced 520 bridge trades for +$1,028.10 and 510 wide trades for +$1,714.05. The latter is $415.33 below the fixed list.

The initial response helps explain where the extra money came from. These groups use later prices and cannot be known at entry.

| First ten minutes of the original 521 trades | Count | Early net | Bridge net | Wide net |
|---|---:|---:|---:|---:|
| Break | 150 | +$9,675.75 | +$9,683.25 | +$10,424.50 |
| Rejection | 199 | −$10,374.03 | −$10,374.03 | −$10,374.03 |
| Neither observed by ten minutes | 172 | +$1,538.91 | +$1,640.16 | +$2,078.91 |

The rejection group kept exactly the same total loss. The other two groups added $748.75 and $540.00. The initial response is a crossing classification. An observed crossing during the final delay can still settle at the deadline.

## The cost of staying in

| Risk on those same 521 ordinary entries | Early | Bridge | Wide |
|---|---:|---:|---:|
| Median seconds from entry to exit | 346 | 346 | 643 |
| Losing trades | 265 | 277 | 318 |
| Net on losers | −$11,615.80 | −$14,176.69 | −$16,105.46 |
| Stop exits | 196 | 269 | 298 |
| Losses beyond the budget at commitment | 107 | 141 | 158 |
| Dollars beyond those budgets | $1,505.00 | $1,826.25 | $2,017.50 |
| Mean maximum adverse move from fill before costs | $31.67 | $35.31 | $38.93 |

For each of the 158 wide stops exceeding the plan, compare the planned adverse move from contact with the realized loss from the delayed fill. Worse entry prices contributed $457.50, observing price already through the stop added $661.25 and movement after that observation cost $898.75. Across **all** 298 wide stops the three terms were −$232.50, +$1,027.50 and +$143.75. The one gap exit on the wide list lost $73.72. The stressed wide path had 136 overruns costing $2,345 on the original 515. Sampled prices cannot establish actual MES fills.

## Why price both directions?

Across all 30,188 initial opportunities, following the approach averaged −$3.56 early, −$3.54 with more time and −$3.50 with the larger target. The total change was +$0.06 [−$0.15, +$0.29]. From 2025 the wide average was −$3.68. Results on selected V15 trades cannot be generalized to the entire population.

In the wide rule one side can hit its stop while the other remains exposed. Of 30,185 ordinary pairs with both paths known, **7,833 lost gross on both sides** and 118 gained on both. The mean shared gross payoff was −$0.04 [−$0.17, +$0.08]. Half the difference between following and fading averaged +$0.26 [+$0.01, +$0.54]. The three unknown exits were all on the fade side. We preserve the available side when measuring a fixed follow policy and require both sides for the two-sided comparison.

## Reproduce

The [path engine](../quant/m16_paths.py) takes only date, contact clock, direction, visit mark, pivot and frozen H. It verifies delayed entries against V15. A disruption before entry cancels the order for zero. After entry the next usable mark in the same segment settles a gap, or the exit remains unknown. The [calculation](../tools/m16_paths.py) checks the first bridge crossing against V15, reconciles stops and reprices fixed entry lists. The reported intervals use 5,000 paired whole-month draws with seed 4017, recomputing the pooled denominator. They condition on previous decisions and cannot address repeated design changes on this archive.

Run `python -m unittest tests.test_m16_paths` and `python -m tools.m16_paths` from the project root with research dependencies. The latter uses the published paths, V15 timing, forecasts and ledger, and the calendar in the V14 summary. To rebuild paths from the private ES tapes add `--rebuild --workers 2`.
