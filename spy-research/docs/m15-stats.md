# V15 · How often would noise clear V14's profit threshold?

**All 999 randomized histories produced approvals.** After refitting V14 with the long and short payoffs randomly swapped by session, the median model projected **+$1.45** per approval. Its median realized net per approval was **−$3.61**. The original estimates were +$1.86 and −$3.48. A model can find many apparently profitable opportunities by screening its own noisy predictions.

[Study plan](m15-plan.md) · [Results](../artifacts/model15/stats.json) · [Every refit](../artifacts/model15/stats-refits.csv.gz) · [Account selection](m15-selection.md)

## What happened when we changed the direction of the outcomes?

The comparison uses the same 40,600 reactions with both ordinary payoffs known, out of 40,618 decisions. It includes cancellations at zero. The table shows the observed results and medians across 999 refits for each way of grouping the swaps. Squared error is measured in squared stop units. A positive error difference favors the simpler forecast.

| 2021 through Dec 11, 2026 | Observed | Swap by session | Swap by month |
|---|---:|---:|---:|
| V14 error minus zero forecast error | +0.001496 | +0.000717 | +0.000693 |
| V14 error minus market-only error | +0.000077 | +0.000073 | +0.000080 |
| Approved among complete pairs | 4,846 | 2,145 | 1,951 |
| Share of approved sides long | 97.48% | 50.75% | 52.03% |
| Projected net per approval | +$1.86 | +$1.45 | +$1.31 |
| Realized net per approval | −$3.48 | −$3.61 | −$3.52 |

The observed error relative to zero was **worse than 950 of 999** session refits and 966 of 999 month refits. Compared with market-only, the extra error from adding the level variables sat near the middle of both distributions. V14 approved unusually often, overwhelmingly on the long side. Its per-approval result was ordinary. Of the 999 session refits, 484 did at least as well and 178 earned positive net per approval. For swaps by month the counts were 495 and 171.

In 2025–26, V14 earned +$0.91 per approval before account checks. The session and month controls matched or beat it in 341 and 347 trials respectively. Its 709 completed trades averaged −$5.97. The [selection study](m15-selection.md) explains the difference. Approval outcomes can overlap and cannot be added together as one account's earnings.

### How to interpret this control

For each trial, give every session an independent fair sign. Swap the long and short net payoffs on negative signs. Use the same sign across all reactions and grid observations on that date, including the 2020 seed. In the second experiment share one sign across a whole calendar month. This reverses each affected half-difference while preserving the average payoff of both sides. The full pool spans 1,530 dates with complete pairs in 84 months including training.

Refit the [original annual regressions](m14-learn.md) on earlier years only, retaining the same features, penalty and half-hour weights. Recompute the preferred side and the $3.72 screen every time. Reuse the same randomized outcomes when scoring a year and when later training on it. The original series is draw zero. Its refitted predictions match the published full and market-only predictions to within 10⁻¹⁵ stop units. Every retained approval agrees.

These are conditional comparisons. The swaps keep shared moves within blocks and remove consistent direction across blocks. Holding features fixed while swapping labels breaks relationships between prices and later inputs. A market with drift or persistent trends need not obey this symmetry. The counts describe a reference distribution. They cannot establish a probability that V14 lacks skill, reproduce executable prices or adjust for the full history of research choices.

## Was the long bias the whole problem?

Let x be the signed forecast and y the long net minus short net divided by twice the planned dollar risk. Both are positive when long is preferable. The [original slope](m14-challenge.md) forced the fitted line through zero. Allowing an intercept asks whether stronger forecasts correspond to better relative results even when the average direction is wrong.

| Calibration on all ordinary pairs | Slope, 95% whole-month interval |
|---|---:|
| Through zero | −0.20 [−0.70, +0.30] |
| With an intercept | −0.67 [−1.27, −0.06] |
| With a separate intercept each year | −0.57 [−1.13, +0.02] |
| With an intercept, each occupied half hour weighted equally | −0.34 [−0.94, +0.29] |
| With an intercept, 2025–26 only | −0.51 [−1.68, +0.64] |

The forecast averaged +0.02085 and the target +0.01037. Annual mean forecasts favored buying in all six years. The largest was +0.03221 in 2022, when the realized mean was −0.02184. Split the excess squared error relative to zero, mean(x² − 2xy), into annual means and deviations around them. The contributions were +0.000215 and +0.001281 respectively. **86% of the excess error came from variation within years.** Changing the long bias alone leaves that component intact.

The slopes are sensitive to weighting. V14's historic training weights depend on all completed observations in each half hour. These are available at refit time, yet they give less weight to an event followed by many more observations in the same slot. [V5](m5-results.md) exposed a related problem. Here we changed only the evaluation weights, giving each occupied half hour equal total weight across its complete reactions. The centered estimate weakened. These results give no dependable basis for reversing forecasts.

## Could this sample detect the projected profit?

| Policy and known outcomes | Count | Mean net, 95% interval | Standard error assuming independent rows | Whole-month standard error | Detectable net at 80% power |
|---|---:|---:|---:|---:|---:|
| Preferred side on every ordinary pair | 40,600 | −$4.55 [−5.64, −3.52] | $0.35 | $0.54 | $1.51 |
| Ordinary approvals | 4,846 | −$3.48 [−7.56, +0.89] | $1.56 | $2.14 | $6.01 |
| Ordinary settlements | 1,876 | −$4.45 [−10.17, +1.39] | $2.39 | $2.96 | $8.29 |
| Stressed settlements | 1,839 | −$5.44 [−10.87, +0.31] | $2.39 | $2.84 | $7.95 |
| Ordinary settlements, 2025–26 | 709 | −$5.97 [−16.89, +4.86] | $4.35 | $5.61 | $15.71 |
| Stressed settlements, 2025–26 | 681 | −$4.89 [−14.00, +5.24] | $4.39 | $5.01 | $14.04 |

The 1,876 ordinary settlements span 827 active sessions. Their precision resembles about 1,225 independent observations of the same variance, computed as row variance divided by squared month standard error. This comparison measures precision for this particular mean. Other metrics have different dependence. Each account also had a cancellation and a missing settlement. As in [V14](m14-results.md), continuing after the missing price is provisional.

Intervals use 5,000 whole-month draws with replacement from the scheduled calendar, seed 4017. Each draw recomputes pooled sums divided by pooled counts, including inactive months in the draw. Slopes also recompute centering. A sensitivity using circular blocks of three adjacent months gives a $2.66 standard error per ordinary settlement. These intervals hold forecasts and account paths fixed.

For one fixed two-sided 5% test, an approximate planning threshold is (1.960 + 0.842) times the standard error. With V14's observed variability, about **$8.29 net or $12.01 gross** per settlement would be needed for 80% power to detect a positive mean. The projected +$1.38 net was far smaller. This threshold describes statistical precision. The break-even gross remains $3.72. A weak test can miss a small edge. The realized gross was already −$0.73.

## What would count as new evidence?

[V3](m3-results.md) used these 1,482 evaluation dates. [V6C](m7-diagnosis.md) met an activity target on the recent dates while expecting a loss after costs. Two trades explained more than [V9's](m9-results.md) entire gain. Slower execution erased [V12's](m12-results.md) exploratory profit. [V13](m13-results.md) calibrated for activity and V14 changed the objective after inspecting V13. Earlier-year fitting protects the chronology of each fit. It cannot make the same dates an independent validation of each redesign.

Use a separate pilot to estimate the variation of **paired daily net versus a frozen price-only control** on synchronized quotes. Set a worthwhile incremental effect and review date before examining a fresh evaluation period. Preserve idle dates and use identical funding and execution assumptions for both accounts. If the attainable sample cannot measure that effect, stop before comparing further model variants.

To reproduce from the V14 exports, run `python -m unittest tests.test_m15_stats` and `python -m tools.m15_stats` with the research dependencies. The [calculation](../quant/m15_stats.py) starts each sign experiment with seed 15015, ordering keys chronologically. Tests check the grouped refits against explicit payoff swaps and direct V14 fits. The [driver](../tools/m15_stats.py) writes the summary and per-draw data.
