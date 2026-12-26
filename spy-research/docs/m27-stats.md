# V27 · What did later opportunities change?

The [plan](m27-plan.md) changes the training target and keeps the same data, action menu, models, risk limits and execution rules. Both policies see earlier examples of a proposed position and a reference action, including how a fixed manager would handle the position. **Local** measures the difference in utility at settlement. **Joint** also counts the rest of the session under the same continuation policy on both branches. Each policy then runs independently. A different first choice can change its later cash, available actions and time spent in a position. The two policies can therefore face different account states on the same market clock.

## Where the improvement came from

**Lower fees accounted for most of Joint’s smaller loss.** It still lost money before fees at both delays. In the [published accounts](../artifacts/model27/stats.json), Joint traded on only 191 of 1,482 dates at each delay. Local traded on 196. Neither policy hit the equity constraint, so restarting each morning produced the same decisions and cash flows for both. The two funding conventions do not provide independent corroboration.

| Joint minus Local | 6s clocks | 6s net USD | 12s clocks | 12s net USD |
|---|---:|---:|---:|---:|
| Same entry and management | 136 | 0 | 135 | 0 |
| Same entry, different management | 1 | +32.50 | 1 | −27.50 |
| Different sizes on the same side | 56 | +189.60 | 56 | +422.10 |
| Opposite sides | 0 | 0 | 0 | 0 |
| Only Joint entered | 5 | −81.07 | 5 | −82.32 |
| Only Local entered | 10 | +213.33 | 10 | +242.08 |
| **Total** | **208** | **+354.36** | **207** | **+554.36** |

Joint traded 63 fewer contracts under each delay. The resulting fee savings were $234.36 and $391.86. At six seconds the size changes alone cut gross by $15 but saved $204.60 in costs. Of the five entries unique to Joint, two occurred while Local was occupied and three while Local chose to wait. At all ten entries unique to Local, Joint chose to wait.

Each delay produced just one change in management on identical entries. On July 29, 2024 at six seconds both entered two short contracts. Joint kept the fixed objective and made $62.56. Local sent an exit for $30.06. On October 22, 2025 at twelve seconds both entered two shorts. Joint trailed for $12.56 and Local kept the fixed objective for $40.06. These cases cannot establish general management skill.

| Joint per scheduled date, USD | 6s mean | 6s lower | 12s mean | 12s lower |
|---|---:|---:|---:|---:|
| Against cash | −1.458 | −2.370 | −2.278 | −3.189 |
| Against Local | +0.239 | −0.068 | +0.374 | +0.047 |

Only the comparison with Local under stress had a positive lower limit. The larger $240 allowance changed eligibility at some clocks. The five ordinary and seven delayed budget rejections became voluntary waits, leaving every actual Joint order unchanged. This allowance change tells us nothing about actually trading larger positions.

## Two tests on each account

The [statistics](../quant/m27_stats.py) compare net dollars for every scheduled date, including dates without data, dates spent waiting and dates after a funding restriction. Staying in cash earns zero. A positive difference against Local can reflect paying fewer fees while still losing money against cash. Check both results at each delay.

| Funding | What happens to cash and drawdown? | What the comparison measures |
|---|---|---|
| Continuous | Start with $30,000 once. Carry closing cash and the high-water mark forward. | Results under the actual simulated capital constraint. |
| Reset | Restart each morning with $30,000. Keep the same intraday limits. | How the policy performed without depletion or gains from prior dates. |

Reset net sums the independent sessions. It has no single ending balance. Its marked drawdown is the largest within any session. Continuous drawdown can span dates. Both include observed adverse movements before exit, including any remaining exposure after a partial sale. The analysis rebuilds running peaks and losses from the trade excursions and reconciles daily positions, contracts, gross dollars, costs, net cash and balances. A missing committed settlement, unmatched decision or missing calendar row invalidates the calculation.

Joint's marked drawdown reached $2,257.86 at six seconds and $3,480.42 at twelve seconds in the continuous account. The worst within-session drawdown was $146.25 in both reset books. Marked losses exceeded the original reserve on 70 and 90 positions respectively, while 41 and 57 still exceeded it at settlement.

In `books`, each position counts once regardless of quantity or number of exits. Cadence means one through three positions per scheduled date on average and on a strict majority of dates. The counts in `modes` cover actual management decisions only. A stop or deadline can arrive before an actionable review. The anchor always trails by rule. The `higher` book uses the same Joint policy at a larger position limit and can exceed the risk settings used to fit it. Neither diagnostic enters the primary test.

`over_reserve` counts trades whose realized loss exceeds the planned risk including costs. `days_over_budget` counts closing session losses above $300. The corresponding `marked_over_reserve` and `marked_days_over_budget` counts use the worst observed marks, including losses that recovered before settlement. `marked_days_below_floor` counts dates on which equity went below $20,000, including dates that opened below it. The risk rules limit new orders and cannot guarantee a stop fill. `mean_utility` averages realized session utility after costs, subtracting the squared negative part of session net divided by 600 from each session's dollars. The primary comparisons use simulated net dollars.

## Reading the difference between two policies

`incremental` subtracts Local from Joint. `capital` subtracts Reset from Continuous for each policy. Every figure, including `right_only`, has that same left-minus-right sign. For example, skipping a $10 loss in the right account contributes **+$10**. Each row breaks out gross, cost and net differences, with net equal to gross less cost.

The decomposition counts a clock if either policy committed. Assign it once using the first applicable row below.

| Group | Meaning |
|---|---|
| `left_only`, `right_only` | One order. The other policy's recorded status appears under `by_status`. |
| `side` | Both entered in opposite directions. Quantity or management can also differ. |
| `size` | Same direction with different quantities, including any resulting change in management. |
| `review` | Identical entry, different management instruction. |
| `same` | Same direction, quantity and management. Settlement must agree. |

These are accounting contributions. A floor block can follow a long sequence of earlier decisions. Its recorded status alone cannot identify the value of relaxing the floor. Likewise, the review group measures only positions entered identically by both policies.

## Paired uncertainty

The eight contrasts in `primary` use the [V21 whole-month calculation](m21-stats.md) with seed 27027 and 20,000 shared draws. They cover two funding conventions, two delays and two benchmarks. Each lower limit is in USD per scheduled date. The calculation preserves the pairing across all books and uses the 95th percentile of the maximum standardized centered difference. Every lower limit must be positive for simultaneous support. A constant difference has no usable lower limit. Dropping the strongest year or two dates keeps all other orders fixed.

The draws reuse the observed daily cash flows. They do not reconstruct funding paths under a different chronology. The calculation omits uncertainty from annual refitting, earlier searches on these dates and dependence between months. ES snapshots cannot establish executable MES prices.

Run `python -m unittest tests.test_m27_stats` with the research dependencies.
