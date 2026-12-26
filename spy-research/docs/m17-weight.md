# V17 · Would training on dollar errors help?

**The change did not improve the full-period ETF model.** The ordinary simulation lost $1,735.05, versus $362.57 under the original fit. The stressed one lost $2,291.30, versus $663.91. Since 2025 the revised model lost less in both cases. Its participation remained sparse and the evidence for better directional forecasts remained weak.

[Follow-up plan](m17-weight-plan.md) · [Original model](m17-learn.md) · [Fits](../artifacts/model17/weight-fits.json) · [Scores](../artifacts/model17/weight.csv.gz) · [Full comparisons](../artifacts/model17/weight.json)

## Why this question arose

The original regression penalizes a given dollar error 25 times as much at a four-point stop as at a twenty-point stop. The trade gate is fixed in dollars. Of the original 463 ETF approvals, 225 came at the twenty-point cap. We saw that pattern before specifying this check, so the check reuses familiar data.

For each January, let R equal five dollars times the stop distance in points. Weight both normalized training errors by R² divided by the training mean of R². The two training losses together then equal the average of the long and short squared dollar errors summed over training clocks, divided by the training mean of R². The common forecast C describes the gross payoff shared by both sides. The directional forecast D is the estimated advantage of a long over that common payoff.

Keep the earlier cash training pairs, ordinary gross labels, unweighted centering, penalty of 1,600 including the common intercept, exact ES fallback, gate and account rules. Stress uses the same ordinary estimates with twelve seconds of delay and $6.22 cost. Each account starts separately with $30,000. The recent period uses its portion of that continuous replay.

## How the decisions changed

| Model and period | Approvals, original → weighted | At cap, original → weighted | Added | Removed | Switched side |
|---|---:|---:|---:|---:|---:|
| Breadth, full | 463 → 424 | 225 → 224 | 199 | 238 | 0 |
| Breadth, 2025 onward | 42 → 65 | 42 → 46 | 52 | 29 | 0 |
| ES, full | 17 → 243 | 17 → 179 | 231 | 5 | 0 |
| ES, 2025 onward | 12 → 54 | 12 → 35 | 47 | 5 | 0 |

Only 225 breadth approvals survived both rules. All 225 agreed on direction. In 2022 the count fell from 282 to 203, still nearly half the revised approvals. Ordinary funded breadth results moved from 456 trades on 269 dates to 415 on 256 dates. Of 1,482 scheduled dates only 235 had one to three trades, including 50 of 484 from 2025 onward.

## Error and account comparisons

Changes below are weighted minus original. A lower mean squared error (MSE) is better. Average each pair of long and short squared forecast errors in dollars before computing the mean across all eligible clocks. This leaves 14,565 complete pairs out of 14,566 candidate clocks in either scenario, including all 4,706 recent clocks. The one incomplete pair stays in the decision population. All approved and routed trades have known settlements.

| Period and model | Execution | MSE change in dollars² [95% interval] | C change | D change | Revised net | Change per scheduled day [95% interval] |
|---|---|---:|---:|---:|---:|---:|
| Full, breadth | Ordinary | +1.470 [−0.195, +3.245] | −0.016 | +1.486 | −$1,735.05 | −$0.93 [−2.52, +0.59] |
| Full, breadth | Stress | +1.685 [+0.086, +3.401] | +0.007 | +1.678 | −$2,291.30 | −$1.10 [−2.68, +0.41] |
| Full, ES | Ordinary | +1.525 [−0.359, +3.291] | −0.071 | +1.596 | −$469.02 | +$0.39 [−1.06, +2.16] |
| Full, ES | Stress | +1.340 [−0.623, +3.117] | −0.075 | +1.415 | −$883.99 | −$0.09 [−1.51, +1.58] |
| 2025 onward, breadth | Ordinary | −0.530 [−3.180, +2.420] | −0.523 | −0.007 | −$78.05 | +$0.49 [−1.18, +2.18] |
| 2025 onward, breadth | Stress | −0.324 [−3.006, +2.427] | −0.413 | +0.090 | −$55.55 | +$0.17 [−1.45, +1.86] |
| 2025 onward, ES | Ordinary | −0.498 [−3.458, +2.541] | −0.483 | −0.015 | −$459.66 | +$0.42 [−1.55, +2.38] |
| 2025 onward, ES | Stress | −0.649 [−3.730, +2.421] | −0.424 | −0.225 | −$428.38 | −$0.26 [−2.15, +1.58] |

Ordinary breadth MSE rose from 2,065.698 to 2,067.168. Most of that deterioration came from D. The smaller recent error came almost entirely from C. A positive gross of $163.75 over the 65 recent ordinary trades fell short of their $241.80 cost. Across the full period ordinary gross itself was −$191.25, before $1,543.80 in costs. No account comparison excluded zero change per scheduled date using 5,000 paired whole-month draws with seed 4017. These intervals describe variation across archived months and omit uncertainty from choosing this follow-up.

## Concentration in training

| Forecast year | Training rows | Effective count | Rows at cap | Weight at cap | Weight on 2022 |
|---|---:|---:|---:|---:|---:|
| 2021 | 1,958 | 832 | 6.64% | 28.43% | — |
| 2022 | 4,365 | 1,664 | 3.87% | 20.98% | — |
| 2023 | 6,892 | 3,119 | 5.86% | 23.73% | 52.68% |
| 2024 | 9,311 | 4,107 | 4.66% | 20.76% | 42.91% |
| 2025 | 11,817 | 5,195 | 4.31% | 19.76% | 34.82% |
| 2026 | 14,237 | 6,352 | 5.67% | 23.78% | 26.43% |

The effective count is (Σw)² / Σ(w²). It measures concentration and ignores dependence between clocks. Heavy weights on volatile dates also change the relative influence of a fixed penalty on each predictor. The results offer little support for treating the units of the training loss as the main explanation for failure.

## Reproduction

Run `python -m tools.m17_weight` after the baseline V17 files are present. The [driver](../tools/m17_weight.py) verifies the original account metrics against the archived replay before writing three separate files. Run `python -m unittest tests.test_m17_weight` to check the fit against least squares in dollars, the constant-stop case, chronology, missing coverage and paired-error denominators.
