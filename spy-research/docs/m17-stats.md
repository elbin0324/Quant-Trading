# V17 · What did the ETF signals add?

**Breadth changed the decision on 447 of 14,565 priced cash clocks.** The 446 added orders earned $204.63 in total before capital and occupancy checks. Reversing a single ES order earned a further $207.50 relative to ES. The breadth orders still lost $639.86 overall, and directional forecast error increased in five of six years.

[Protocol](m17-plan.md) · [Paired estimates](../artifacts/model17/stats.json) · [Separate sign protocol](m17-sign-plan.md) · [Sign results](../artifacts/model17/sign.json) · [Funded accounts](../artifacts/model17/accounts.json)

## Hold the decision clock fixed

Use all eleven possible cash decisions per date, from 10:30 through 15:30 Eastern. Of 14,566 observed eligible clocks in 2021–26, one had an incomplete pair of ordinary outcomes. All remaining clocks have priced outcomes for both long and short. Every model is scored on the same rows, including clocks where it declined both sides. Lower mean squared gross-dollar error is better.

| Period | Pairs | Zero | Momentum | Cash ES | Breadth | Breadth minus ES, 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| 2021–26 | 14,565 | 2,063.733 | 2,064.087 | 2,064.127 | 2,065.698 | +1.571 [−1.473, +4.034] |
| 2025 onward | 4,706 | 2,992.335 | 2,992.755 | 2,993.170 | 2,994.612 | +1.442 [+0.351, +2.756] |

Subtracting the zero forecast's error gives +1.965 [−1.649, +5.039] for breadth. Adding ES structure to the momentum forecast changed error by +0.040 [−1.090, +1.128]. The ES model trained across all hours achieved 2,062.975 on these cash pairs. Across its own 53,200 complete, uncanceled futures pairs it improved by 0.208 squared dollars over zero, with a model-minus-zero interval of [−0.729, +0.291]. It approved only five of 53,213 clocks, including one canceled entry.

For each pair, let C be the mean of long and short gross dollars, and D half their difference. Averaging the squared errors for long and short gives the sum of the C and D squared errors. Breadth increased C error by 0.010 and D error by 1.561 [−1.452, +4.009]. From 2025 onward the changes were −0.014 and +1.456 [+0.219, +2.891].

## Coverage and concentration

The [ETF availability rule](m17-context.md) replaces both breadth forecasts and the decision with exact cash ES values on 1,949 clocks. Those rows contribute zero difference, including 968 of 4,706 clocks since 2025. Missingness can still affect model fitting and which markets supply information. Comparing the combined portfolio with the all-hours portfolio also changes the ES training population during cash hours.

| Year | Cash pairs | ES fallbacks on eligible clocks | Error difference | Breadth approvals | Ordinary net | Net change vs ES |
|---|---:|---:|---:|---:|---:|---:|
| 2021 | 2,407 | 499 | +0.585 | 76 | −$355.22 | −$191.56 |
| 2022 | 2,527 | 90 | −2.604 | 282 | +$1,762.21 | +$1,879.68 |
| 2023 | 2,419 | 153 | +5.522 | 49 | −$648.53 | −$541.06 |
| 2024 | 2,506 | 239 | +3.157 | 14 | −$767.08 | −$767.08 |
| 2025 | 2,420 | 426 | +0.825 | 31 | −$237.82 | +$520.69 |
| 2026 through Dec 11 | 2,286 | 542 | +2.096 | 11 | −$393.42 | −$488.54 |

The 20-point cap applied to 959 of 14,566 cash clocks (6.6%) but 225 of 463 breadth approvals (48.6%). It applied to all 42 approvals since 2025. Ordinary net averaged −$0.98 at the cap and −$1.77 between the 4- and 20-point limits. No 4-point clock qualified. The 463 proposals spanned 269 dates. Removing the two best dates would lower aggregate net to −$1,557.57.

## What the forecasts promised and earned

On an approval, gross forecast equals predicted C plus absolute predicted D. Realized gross equals realized C plus realized D times the approved side. The latter measures the gain over an equally likely choice of long or short at the same instant. Both sides use their own stop and exit.

| Mean per breadth approval | Predicted C | Realized C | Predicted direction gain | Realized direction gain | Ordinary net, 95% interval |
|---|---:|---:|---:|---:|---:|
| 463 approvals | +$0.67 | +$0.85 | +$5.24 | +$1.49 | −$1.38 [−$10.60, +$6.67] |
| 42 from 2025 | +$2.06 | −$6.98 | +$2.87 | −$4.33 | −$15.03 [−$36.32, +$21.33] |

In 108 cases the directional estimate alone failed to clear $3.72. The common estimate brought their total above cost. Those proposals earned −$12.98 each [−$26.76, −$0.46]. They included 33 of the 42 recent proposals. These conditional comparisons use small, selected groups. They do not test an alternate entry rule.

Across the same 463 decisions the chosen side returned $3.62 less per order than buying [−$19.23, +$9.72] and $1.87 less than following the prior 15-minute move [−$6.06, +$1.92]. A zero prior move abstains. The original momentum regression itself approved nothing.

## Where the cash difference came from

| Cash decisions | Count | Breadth ordinary net | ES ordinary net | Change | Change under stress |
|---|---:|---:|---:|---:|---:|
| Both idle | 14,102 | $0 | $0 | $0 | $0 |
| Same side | 16 | −$934.52 | −$934.52 | $0 | $0 |
| Opposite side | 1 | +$90.03 | −$117.47 | +$207.50 | +$201.25 |
| Added by breadth | 446 | +$204.63 | $0 | +$204.63 | −$420.37 |
| Removed by breadth | 0 | $0 | $0 | $0 | $0 |
| All paired | 14,565 | −$639.86 | −$1,051.99 | +$412.13 | −$219.12 |

The incremental gross was $2,071.25 against $1,659.12 in extra fees. Under stress it rose to $2,555.00 while extra fees reached $2,774.12. The pre-account change per paired clock was +$0.028 [−$0.186, +$0.328] and −$0.015 [−$0.209, +$0.232] under stress.

Since 2025 the sole reversal outweighed losses of $175.35 on the 30 added trades, leaving a $32.15 advantage over ES. The 11 shared orders lost $545.92. In a funded replay, changes can also block or enable later orders.

## Does the ETF direction matter?

In the [session-sign check](m17-sign-plan.md), the same random sign multiplies all four ETF terms at every clock of a date. Each of 999 histories uses new signs across 1,526 dates including the 2020 seed. Annual directional models are refitted with that history. The common model is unchanged because its inputs use absolute values. This keeps ES inputs, ETF availability, prices, within-day ETF relationships and risk distances fixed. A draw changes the ETF relationship with ES as well as with later returns. The results describe a falsification exercise and cannot supply a formal probability of skill.

| Breadth minus cash ES | Original | Scrambled median | Central 95% of draws | Draws at least as favorable |
|---|---:|---:|---:|---:|
| Directional error, 2021–26 | +1.561 | +0.490 | [−1.144, +2.071] | 918 / 999 |
| Directional error, 2025 onward | +1.456 | +0.357 | [−3.201, +4.099] | 763 / 999 |
| Net per paired clock, 2021–26 | +$0.028 | +$0.069 | [−$0.088, +$0.223] | 714 / 999 |
| Net per paired clock, 2025 onward | +$0.007 | +$0.165 | [−$0.198, +$0.502] | 822 / 999 |

The scrambled histories produced a median of 176 approvals [80, 528] over the full sample, versus 463 originally. Since 2025 they produced 72 [45, 201], versus 42 originally. The original signed ETF terms strongly affected when forecasts passed the gate. The reference gives little reason to credit their directions with a repeatable predictive gain.

## Reproduce the checks

Run `python -m tools.m17_stats` then `python -m tools.m17_sign` with the research dependencies and V15 calendar, V17 clocks, breadth, paths and forecasts in place. Run `python -m unittest tests.test_m17_stats` for synthetic paired and direct annual refit checks.

The [paired analysis](../quant/m17_stats.py) excludes incomplete pairs and canceled entries from prediction errors. Cash comparisons on known pairs retain cancellations and abstentions as zeros. Approved-side returns use that side's known payoff. Intervals resample whole scheduled calendar months jointly 5,000 times with seed 4017, holding fits fixed and pooling sums and denominators. Undefined ratios are omitted. The many overlapping comparisons and reuse of familiar years limit interpretation.

The [sign implementation](../quant/m17_sign.py) updates only the signed cross-products of the ridge system. It verifies one scrambled history in each fold against ordinary row-level augmented least squares. Draw zero reproduces all published breadth decisions, directional forecasts and reported comparisons. The [draw ledger](../artifacts/model17/sign-refits.csv.gz) retains every history's metrics for both periods. No draws entered a funded portfolio.
