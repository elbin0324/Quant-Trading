# V14 · What did the forecasts and the entry rule add?

**The model overestimated the return from choosing a side.** Across 1,876 ordinary trades V14 predicted an average $5.10 advantage over a coin toss. It actually earned $1.14 less than a coin. The average shortfall was $6.24, with a 95% interval of $0.39 to $11.81.

The assumption of zero shared gross payoff mattered less. Choosing between buying and selling with equal probability would have earned $0.41 gross [−$1.22, +$1.96]. Subtracting the $1.14 directional loss and $3.72 cost leaves **−$4.45 per completed trade**, compared with a forecast of +$1.38. Of the 1,878 submitted orders, one canceled and one had an [unpriced exit](../artifacts/model14/resolution.json). Both are outside the completed-trade comparison.

## Did the model identify the better side?

On 40,600 decisions with both ordinary payoffs known, V14 had slightly higher mean squared error than forecasting zero. The signed calibration slope was −0.20 [−0.70, +0.30]. The comparison below uses the same decisions throughout, including ones the models declined. Errors are in squared stop units. Positive differences favor the reference.

| Reference | Reference error | V14 error | V14 minus reference, 95% interval |
|---|---:|---:|---:|
| Zero | 1.007107 | 1.008603 | +0.001496 [+0.000415, +0.002628] |
| Clock only | 1.007529 | 1.008603 | +0.001074 [+0.000421, +0.001747] |
| Market without event features | 1.008526 | 1.008603 | +0.000077 [−0.000104, +0.000256] |
| V13 | 1.007190 | 1.008603 | +0.001413 [+0.000293, +0.002570] |

The market and full models preferred opposite sides on 4,277 complete pairs. That disagreement shrank to just one of the 4,846 approved pairs and **none of the completed trades**. The models' different account totals therefore reflect changes in approvals and which orders the accounts could fill. V14 bought 1,820 times and sold 56 times. It bought every completed entry in 2021–22.

| Same-entry comparison | V14 advantage per trade in 2021–26 | In 2025–26 |
|---|---:|---:|
| Always buy | +$0.57 [−$0.94, +$2.21] | +$0.80 [−$2.90, +$4.63] |
| Follow the reaction | −$2.47 [−$10.98, +$6.74] | −$6.67 [−$22.10, +$9.05] |
| Fair coin | −$1.14 [−$6.72, +$4.71] | −$3.12 [−$13.87, +$6.94] |
| Clock only | +$1.02 [−$0.71, +$3.03] | +$1.29 [−$2.84, +$5.80] |
| Market without event features | $0.00 | $0.00 |
| V13 preferred side | −$0.89 [−$8.04, +$6.33] | +$0.87 [−$10.98, +$12.01] |

V14 picked the better side on 50.43% of its entries, counting ties as half. Weighting by how much the decision mattered, it captured 49.24% of the available difference. It needed 52.19% to break even. In the stressed simulation the corresponding figures were 49.68% and 53.27% on 1,839 completed trades.

## Did it approve better opportunities?

Before account constraints, 4,849 approvals included three with unknown outcomes. The 4,846 known outcomes averaged **−$3.48** against a forecast of +$1.86. Redistributing these approvals within groups of similar opportunities averaged +$1.30. The model trailed this control by $4.78 [$2.32, $7.74] per approval. Among 3,972 approvals in groups containing at least one skipped opportunity, the shortfall was $5.83 [$2.80, $9.40].

| Projected ordinary net | Known outcomes | Mean forecast | Mean realized net, 95% interval |
|---|---:|---:|---:|
| Zero or less | 35,754 | −$2.53 | −$4.69 [−$5.79, −$3.65] |
| Above zero through $3.72 | 4,214 | +$1.37 | −$3.18 [−$7.57, +$1.72] |
| Above $3.72 through $7.44 | 595 | +$4.88 | −$4.12 [−$15.29, +$5.55] |
| Above $7.44 | 37 | +$8.64 | −$27.20 [−$66.44, +$22.40] |

These opportunities can overlap. In 2025–26, the 1,704 approvals averaged +$0.91 while the 709 positions the account actually completed averaged −$5.97. The gap was larger from August through December 11, 2026, after minute volume coverage ended. Of 2,903 opportunities, 323 approvals averaged +$4.41. The 122 completed trades averaged −$20.39 [−$40.66, +$15.67]. Conditions and the mix of trades also changed. Five months of data cannot isolate an effect of missing volume.

## How the checks work

**Forecast quality.** For every [decision](../artifacts/model14/offers.csv.gz), price a long and a short from the same delayed entry using each side's own protection. Let L and S be their net dollars and R the dollar value of the stop before fees. The target y = (L − S) / (2R) is positive when buying did better, regardless of the original approach. Convert the [V13 forecast](m13-learn.md) to that orientation using its projected long minus projected short divided by 2R. Compare squared error on the same complete pairs with equal weight per decision. Include ties and cancellations at y = 0. Omit pairs missing either outcome.

**Calibration.** For signed forecast x, the reported slope through zero is Σ(xy) / Σ(x²). A slope of one would be consistent with the forecast scale. A slope near zero means that stronger forecasts did little to predict the realized difference. The slope is descriptive and never enters an order. The net dollar checks also group all decisions by predicted profit using fixed cutoffs at zero, $3.72 and $7.44.

**Direction on matched entries.** At every [completed trade](../artifacts/model14/ledger.csv.gz), compare the model's side with buying, trading in the direction of the reaction, a fair coin and the preferred sides of the other models. Use each alternative's raw direction even if its own gate would have skipped. An alternative stop can change the exit time and allow or block another order. These comparisons isolate direction. The [chronological simulations](m14-results.md) apply position limits and capital constraints again.

A fair coin's expected net is C = (L + S) / 2. With D = (L − S) / 2, choosing side s earns C + sD. Weight each correct choice by |D| and divide by the total weight to get the share captured. Breaking even requires a share of ½ − ΣC / (2Σ|D|). If all pairs tie, neither fraction is defined. This differs from the fraction of trades that made money.

**Selection.** Match opportunities on session date, preferred model side, cash hours (09:30 through just before 16:00 Eastern) and stop distance (8–10 points, above 10 through 15, above 15 through 20). Keep each group's observed number of approvals and redistribute those approvals at random among opportunities with a known payoff on that side. The exact expected net for k approvals equals k times the group's mean. Groups where every opportunity was approved contribute zero difference. The separate “varied” result uses only groups containing both approvals and passes. The counts and direction mix depend on the completed session and may reflect later price moves. This comparison cannot be traded or used to justify reversing the model.

## Reproduce

With the research dependencies installed, run `python -m unittest tests.test_m14_challenge` and `python -m tools.m14_challenge` from the project root. The [calculation](../tools/m14_challenge.py) reads the published forecasts, calendar and primary account ledger and writes [challenge.json](../artifacts/model14/challenge.json). Stress holds the ordinary forecasts and gate fixed, then uses stressed outcomes and the stressed account's own fills. The single-side forecast check includes known payoffs even when the opposite side is unknown. A cancellation earns zero.

The 95% intervals pair the same calendar months across alternatives, sampling whole months with replacement 5,000 times with seed 4017. Recompute ratios on each draw, skip undefined draws and require at least two contributing months for intervals. These intervals hold the forecasts fixed. They omit refitting, dependence across months and the effects of repeated experimentation on this archive.
