# V15 · Does a swing price matter more than a nearby price?

**We found no clear directional advantage from placing the watch at the swing.** Following the confirmed reaction instead of choosing a side at random was worth −$0.38 per original pivot at the swing and −$0.14 on average at the two displaced prices. The difference was **−$0.24 [−$0.82, +$0.33]**. After costs, following and fading both lost at all three prices.

[Study plan](m15-plan.md) · [Detector](../quant/m15_levels.py) · [Calculation](../tools/m15_levels.py) · [Counts and estimates](../artifacts/model15/levels.json)

## Where to watch

The [V13 detector](m13-signal.md) confirms a swing high or low at price P once price retreats by the frozen reversal distance H. That confirmation starts three independent watches. Set Δ to three quarters of H rounded down to the nearest 0.25 point. For a high, watch P − Δ, P and P + Δ. Reverse the offsets for a low. For example, a high at 5,006 with H of four points arms watches at 5,003, 5,006 and 5,009 once price reaches 5,002 or lower. None can trigger on the retreat that armed it.

Keep the same frozen band width, confirmation distance H/2 and observation rules at all three prices. The next confirmed high replaces untouched high watches. The same applies to lows. Each first visit can yield a reaction, and each break can yield one opposite-side retest. A new pivot cannot erase a visit already in progress. A jump can trigger several watches on one observation. An interruption ends outstanding watches. Every decision needs the same remaining session time and the same quality checks through that instant as V14.

Across 1,482 scheduled sessions from 2021 through December 11, 2026, we skipped 116 rollover dates and 26 missing dates. The remaining 1,340 tapes yielded 53,773 pivots. The first-visit count includes pending, late and unverified visits. Decision counts require a timely confirmation and passed quality checks.

| Price watched | First visits | Eligible first decisions | Eligible retests | Median seconds from pivot confirmation to first visit¹ | All eligible decisions |
|---|---:|---:|---:|---:|---:|
| Nearer | 50,105 | 49,195 | 16,616 | 40 | 65,811 |
| Actual pivot | 30,593 | 30,193 | 10,425 | 993 | 40,618 |
| Farther | 15,845 | 15,638 | 5,449 | 1,789.5 | 21,087 |

¹ Among eligible first decisions only. Conditioning on reaching the farther price before studying the nearer one would use future information. We retain every original pivot in the primary denominator, subject only to missing execution outcomes.

## How often did the price break or hold?

A first approach generally starts closer to the rejection barrier. A retest usually starts closer to a hold. At either visit, let x be the observed distance from the watched price, positive in the original approach direction, and B be H/2 rounded up to a tick. The chance of reaching +B before −B in an ideal driftless walk is ½ + x/(2B), bounded to [0, 1]. A jump that resolves the visit immediately has probability zero or one by then.

| Price watched | Break on first decision | Distance benchmark | Hold on retest | Distance benchmark |
|---|---:|---:|---:|---:|
| Nearer | 37.01% | 38.19% | 62.26% | 60.86% |
| Actual pivot | 37.90% | 39.03% | 62.63% | 60.54% |
| Farther | 38.13% | 40.44% | 63.09% | 60.47% |

Subtracting each group's benchmark, the pivot exceeded the mean of the two controls by 0.61 percentage points [−0.15, +1.40] for breaks and 0.08 [−1.04, +1.19] for holds. All three prices exhibited more holds than the benchmark. The samples here consist of eligible resolutions. Censoring, unobserved crossings and overshoots can alter the benchmark. The [first-visit model](m15-learn-plan.md) addresses a different question with a ten-minute deadline and includes visits that never resolve.

## What was left after confirmation?

We priced a long and short from every eligible decision, before any model approval or account constraint. The [protected paths](m13-exits.md) use ES marks for one MES, an 8–20 point stop, a two-hour maximum hold, six-second entry delay, three-second stop delay and $3.72 cost. Stress doubles those delays and raises cost to $6.22. Each side has its own exit. A fair coin earns their mean net. Following uses the direction of the confirmed reaction. Fading takes the opposite side.

For each original pivot, sum the difference between following and the coin over its first decision and any retest, separately at each watched price. No decision and canceled orders contribute zero. Omit the entire pivot if either side of any decision is unpriced. Subtract the average of the two displaced results from the actual result. The controls receive equal weight despite the large difference in reach. These opportunities can overlap and compete for the same account.

| Period and execution | Paired pivots | Omitted | Actual vs coin | Nearer vs coin | Farther vs coin | Actual minus controls, 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| 2021–26 ordinary | 53,751 | 22 | −$0.38 | −$0.32 | +$0.04 | −$0.24 [−0.82, +0.33] |
| 2021–26 stress | 53,751 | 22 | −$0.31 | −$0.27 | +$0.04 | −$0.19 [−0.76, +0.38] |
| 2025–26 ordinary | 19,633 | 9 | −$0.82 | −$0.35 | +$0.21 | −$0.75 [−2.00, +0.52] |
| 2025–26 stress | 19,633 | 9 | −$0.70 | −$0.29 | +$0.19 | −$0.65 [−1.89, +0.59] |

There was a small difference in shared payoff. A coin at the actual price lost $2.74 per original pivot versus $3.09 across controls. That $0.35 difference includes different frequencies of paying costs. Adding the directional effect leaves a $0.11 [−$0.50, +$0.71] improvement in following net, which still lost $3.12 per original pivot. Fading improved by $0.59 [+0.01, +1.18] over the controls and still lost $2.36 per pivot. These secondary comparisons share data.

### Ordinary net per decision with both sides known

| Price watched | Decisions | Long | Short | Follow | Fade | Follow vs coin |
|---|---:|---:|---:|---:|---:|---:|
| Nearer | 65,783 | −$3.04 | −$4.47 | −$4.01 | −$3.49 | −$0.26 |
| Actual pivot | 40,600 | −$3.09 | −$4.17 | −$4.13 | −$3.13 | −$0.50 |
| Farther | 21,080 | −$3.95 | −$4.13 | −$3.95 | −$4.14 | +$0.09 |

Each row keeps its own priced decisions. There were 28, 18 and seven unknown pairs respectively, and three, six and five zero-payoff cancellations. The difference in follow advantage per decision was −$0.42 [−$1.19, +$0.31]. The real breakout subset lost $4.30 per decision following and $2.63 fading. The positive breakout total among [V14's selected trades](m14-results.md) therefore cannot establish that buying or selling every breakout pays.

## Interpretation and reproduction

Shifting the price also changes the preceding path, contact time, eligibility and volatility. A displaced price can coincide with another real reference. These controls test whether this post-confirmation rule benefited from watching the swing itself. They leave open whether a different map published before the approach or information at first contact has predictive value. Intervals resample the same calendar months jointly 5,000 times with seed 4017, recomputing means in each draw. They do not account for repeated research on this history or dependence across months.

Run `python -m unittest tests.test_m15_levels` with the research dependencies. Run `python -m tools.m15_levels` to check [pivots](../artifacts/model15/levels-pivots.csv.gz), [decisions](../artifacts/model15/levels.csv.gz) and the [daily audit](../artifacts/model15/levels-audit.csv.gz) against the V14 calendar and decisions and regenerate the estimates. Add `--rebuild` to reconstruct all three tables from private ES tapes and minute bars. The keys are session date, original direction and pivot second, plus watch and stage for decisions. All 40,618 actual decisions matched V14 exactly on 43 shared fields including quality, confirmation clocks and ordinary and stressed settlements. Their visit marks also matched the separate [timing panel](../artifacts/model15/timing.csv.gz).
