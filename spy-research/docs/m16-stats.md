# V16 · Did the model anticipate the costly rejections?

**The screen rejected 272 proposals, but the retained trades hit the adverse barrier just as often.** Rejection occurred on 104 of 272 skipped visits (38.2%) and 100 of 257 retained visits (38.9%). Skipping the flagged visits saved $6,395.89 of losses and gave up $6,502.80 in gains. That reduced ordinary net by $106.91 before account constraints.

[Protocol](m16-plan.md) · [Paired estimates](../artifacts/model16/stats.json) · [Annual forecasts](../artifacts/model16/learn.csv.gz) · [Funded accounts](../artifacts/model16/accounts.json)

## Did the extra inputs improve the forecast?

At each of the 30,188 [V15 initial visits](m15-learn.md), compare three versions of the same annual learner. Geometry uses approach measurements, timing and distances. Structure adds ES price history. Full adds market and volume context. The primary test fixes each visit and both delayed ten-minute outcomes. The table reports mean squared gross-dollar error. Lower is better. Intervals use the paired differences in error.

| Visits with both ordinary outcomes | Zero | Geometry | Structure | Full | Full minus geometry, 95% interval |
|---|---:|---:|---:|---:|---:|
| Early, 30,188 | 280.753 | 281.188 | 280.828 | 280.839 | −0.349 [−1.112, +0.207] |
| Early from 2025, 11,068 | 393.366 | 394.676 | 393.889 | 393.869 | −0.807 [−2.781, +0.517] |
| Early from Aug 2026, 2,181 | 395.099 | 395.033 | 395.195 | 395.573 | +0.540 [−0.399, +2.422] |
| Wide, 30,185 | 590.443 | 590.592 | 590.305 | 590.574 | −0.018 [−0.844, +0.696] |
| Wide from 2025, 11,067 | 823.889 | 825.527 | 824.366 | 824.671 | −0.856 [−2.786, +0.806] |

The primary full forecast was slightly worse than forecasting zero gross, with excess error of +0.087 [−0.387, +0.636]. Adding peers and volume to ES structure changed early error by +0.012 [−0.149, +0.166]. The corresponding change on the wider path was +0.269 [+0.015, +0.523]. The later interval is one of multiple secondary comparisons. The [coverage change](m16-context.md) from August 2026 coincided with changes in market conditions.

For each visit, average the two squared errors for following the incoming direction and fading it. This equals the squared error of the common gross payoff C plus the squared error of the directional advantage D. C is the mean of both payoffs and D half their difference. C is zero on the original symmetric path. On the wide path the two positions have different exits. Three wide pairs lack at least one outcome. We omit incomplete pairs from paired error and use a known individual payoff when assessing an approved side.

## How did those estimates translate into decisions?

Trading the full model's preferred side at **every** early visit, ignoring the financial threshold, averaged −$3.51 net. Always following the approach averaged −$3.56. The difference was +$0.048 [−$0.045, +$0.141]. Once projected gross had to exceed $3.72, every approval in every specification followed the approach. The predictors changed which visits passed the screen.

| Proposals before position and budget checks | Count | Mean forecast gross | Mean ordinary net | Mean stressed net |
|---|---:|---:|---:|---:|
| Early geometry | 128 | $4.65 | −$11.06 | −$15.72 |
| Early structure | 57 | $4.51 | −$8.59 | −$13.50 |
| Early full | 27 | $4.56 | −$11.22 | −$17.24 |
| Wide geometry | 465 | $5.71 | −$1.38 | −$3.32 |
| Wide structure | 427 | $5.19 | +$2.27 | −$1.02 |
| Wide full | 312 | $5.04 | +$2.27 | −$1.05 |

The 27 early full approvals occupied just 20 dates and 11 months. Their ordinary net interval was −$40.64 to +$35.70 per proposal. For the 312 wide full approvals it was −$4.49 to +$9.62. From 2025 onward the 162 wide full approvals averaged −$1.35 under ordinary execution and −$4.51 under stress.

## The separate rejection test

A rejection means that the first observed crossing through 600 seconds went against the incoming direction. A break or an uninterrupted timeout scores zero. Ten unknown outcomes are excluded from the Brier score, the mean squared probability error. These models trained on earlier visits across all conditions. The 529 previously studied V15 approvals provide a selected diagnostic sample.

| Sample | Observed rejection | Full forecast | Geometry Brier | Full Brier | Full minus geometry, 95% interval |
|---|---:|---:|---:|---:|---:|
| 30,178 known visits | 52.17% | 51.14% | 0.245279 | 0.245307 | +0.000028 [−0.000041, +0.000094] |
| 529 V15 approvals | 38.56% | 47.08% | 0.241074 | 0.240808 | −0.000266 [−0.000744, +0.000144] |
| 302 approvals from 2025 | 40.07% | 46.85% | 0.241952 | 0.242013 | +0.000061 [−0.000179, +0.000413] |

The screen vetoes an original approval when the full rejection probability exceeds the geometry estimate by more than 10⁻¹². Vetoed visits earn zero. On the same 529 visits the ordinary change was −$0.20 per original approval [−$2.56, +$1.88]. Only 25 of these 529 visits independently cleared the full early model's incoming-dollar threshold, 15 retained and 10 vetoed.

**Why did the veto save $548.09 under stress?** The 272 skipped visits would have earned $1,118.75 gross under ordinary fills and $1,143.75 gross under stress. The extra $2.50 charge on each raised their total cost by $680. That more than offset the $25 higher gross. Skipping them improved stressed net by $1.04 per original approval [−$1.25, +$3.07]. The retained strategy still lost $0.84 per original approval. The apparent improvement under stress came from avoiding more expensive trades.

## Reproduction

Run `python -m tools.m16_stats` and `python -m unittest tests.test_m16_stats` from the project root with research dependencies installed. The [driver](../tools/m16_stats.py) checks the V15 timing and target records and joins V16 paths and forecasts by session date, contact second and approach direction. The [calculations](../quant/m16_stats.py) preserve canceled entries at zero and track unpriced outcomes separately. Exact directional ties receive a paid coin's expected payoff in the preferred-side comparison and no order in the cost screen.

Intervals resample entire scheduled months 5,000 times with seed 4017, recomputing pooled means and differences on paired rows. Undefined ratios are omitted. The estimates hold fits fixed, and the same years informed repeated model changes. Overlapping proposals cannot all be traded. The account simulations apply capital limits, interruptions and availability again.
