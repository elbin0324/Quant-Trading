# Model 3 · ES signals with one simulated MES

**Research only.** From 2021-01-04 to 2026-12-11, the positive-forecast rule closed 0 trades for 0.00 USD. Removing the positive-forecast requirement produced 3,725 trades, or 2.51 per scheduled session. Gross P&L was −4,788.75 USD, costs 13,857.00 USD and net P&L −18,645.75 USD.

**Coverage.** 1,449 of 1,482 scheduled evaluation sessions had observations. The other 33 count as idle. The study used 2020 for warm-up and initial calibration. Each quarter used only earlier outcomes. Earlier prototypes have already examined these years. No independent live validation.

## Fixed policy comparisons

All dollar figures use one MES contract. The first row requires positive expected profit. Every other row uses a historical rank cutoff alone. Drawdown runs from a prior closed-equity peak. Net per day includes idle sessions. Brackets show the middle 95% of 5,000 whole-month resamples with a fixed random seed and unchanged fitted forecasts.

| Rule | Fills | Active days | Gross | Costs | Net | Drawdown | Net per day [95%] | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Positive forecast + rank | 0 | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 [0.00, 0.00] | 0 |
| Rank only | 3,725 | 1,331 | −4,788.75 | 13,857.00 | −18,645.75 | 18,729.68 | −12.58 [−14.14, −11.09] | 0 |
| No history | 3,728 | 1,330 | −5,033.75 | 13,868.16 | −18,901.91 | 18,985.84 | −12.75 [−14.35, −11.21] | 0 |
| Test count only | 3,729 | 1,330 | −4,981.25 | 13,871.88 | −18,853.13 | 18,937.06 | −12.72 [−14.38, −11.15] | 0 |
| No volume or options fields | 3,731 | 1,333 | −4,750.00 | 13,879.32 | −18,629.32 | 18,713.25 | −12.57 [−14.09, −11.10] | 0 |
| No options fields | 3,732 | 1,333 | −5,037.50 | 13,883.04 | −18,920.54 | 19,004.47 | −12.77 [−14.36, −11.26] | 0 |
| Linear alone | 3,724 | 1,330 | −5,038.75 | 13,853.28 | −18,892.03 | 18,975.96 | −12.75 [−14.29, −11.25] | 0 |
| Double delays | 3,726 | 1,331 | −4,953.75 | 13,860.72 | −18,814.47 | 18,917.15 | −12.70 [−14.30, −11.20] | 0 |
| Extra tick per fill | 3,725 | 1,331 | −4,788.75 | 23,169.50 | −27,958.25 | 28,028.40 | −18.87 [−20.54, −17.23] | 0 |

## What did the extra information buy?

The [reaction study](m3-reaction.md) separately predicts the next eligible setup. The [execution diagnosis](m3-diagnosis.md) separates directional movement, exit prices and costs. The [two worked examples](m3-examples.md) show the exact prior visits and alternative exits.

Each line compares the full rank-only policy with a refitted alternative on the same calendar. Positive values favor keeping the extra inputs. The candidate map is shared. For example, removing option predictors still allows an options wall to define a zone. These comparisons do not isolate the value of an entire data feed. Intervals ignore model search, training uncertainty and dependence across month boundaries.

| Full rank-only minus alternative | USD per scheduled day [95%] |
| --- | ---: |
| Test count only | 0.14 [−0.18, 0.45] |
| No history | 0.17 [−0.02, 0.39] |
| No options fields | 0.19 [−0.01, 0.38] |
| No volume or options fields | −0.01 [−0.27, 0.25] |
| Linear alone | 0.17 [−0.13, 0.48] |

## Where did it trade?

| Period | Sessions observed / scheduled | Positive fills | Positive net | Rank fills | Rank gross | Rank net | Median hold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 246 / 251 | 0 | 0.00 | 546 | −373.75 | −2,404.87 | 272.0s |
| 2022 | 250 / 250 | 0 | 0.00 | 749 | −693.75 | −3,480.03 | 243s |
| 2023 | 234 / 248 | 0 | 0.00 | 537 | −961.25 | −2,958.89 | 214s |
| 2024 | 249 / 249 | 0 | 0.00 | 593 | −843.75 | −3,049.71 | 211s |
| 2025 | 243 / 247 | 0 | 0.00 | 656 | −1,187.50 | −3,627.82 | 210.0s |
| 2026 | 227 / 237 | 0 | 0.00 | 644 | −728.75 | −3,124.43 | 203.0s |

In the rank-only simulation, 151 days had 0 fills, 91 days had 1 fill, 86 days had 2 fills, 1,154 days had 3 fills.

## Which entries looked promising?

Take the preferred exit at each decision time before screening for profitability, other positions, daily limits or cooldowns. These are overlapping observations. The last two columns show the actual rank-only simulation after those constraints. Canceled and unresolved actions have no realized trade to include in these averages.

| Condition | Observations | Mean forecast | Gross per fill | Net per fill | Rank fills | Rank net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| magnet | 28,884 | −4.92 | −1.01 | −4.73 | 2290 | −11,758.80 |
| anticipate | 32,354 | −4.66 | −0.97 | −4.69 | 686 | −2,871.92 |
| reject | 15,050 | −4.72 | −1.04 | −4.76 | 283 | −1,242.76 |
| break | 17,817 | −4.66 | −1.15 | −4.87 | 378 | −2,253.66 |
| retest | 8,409 | −4.70 | −1.17 | −4.89 | 88 | −518.61 |
| overall | 102,514 | −4.74 | −1.04 | −4.76 | 3725 | −18,645.75 |
| ranked | 33,141 | −5.42 | −1.91 | −5.63 | 3725 | −18,645.75 |
| below cutoff | 69,373 | −4.42 | −0.62 | −4.34 | 0 | 0.00 |
| memory | 79,879 | −4.75 | −1.05 | −4.77 | 2717 | −13,205.99 |
| no memory | 22,635 | −4.71 | −1.01 | −4.73 | 1008 | −5,439.76 |
| repeated | 56,687 | −4.74 | −1.07 | −4.79 | 1511 | −7,297.17 |
| MA in zone | 40,839 | −4.76 | −1.05 | −4.77 | 1319 | −7,305.43 |
| wall in zone | 2,137 | −5.08 | −1.40 | −5.12 | 108 | −909.26 |
| wall data | 34,763 | −5.01 | −1.43 | −5.15 | 1584 | −8,362.48 |
| no wall data | 67,751 | −4.61 | −0.84 | −4.56 | 2141 | −10,283.27 |
| cash | 44,589 | −5.03 | −1.45 | −5.17 | 1928 | −10,389.66 |
| outside cash | 57,925 | −4.52 | −0.72 | −4.44 | 1797 | −8,256.09 |

Calibration gave the raw return forecast a zero slope in 1 of 24 quarters. The median slope was 0.099. With zero slope the model can still rank a plan highly because fixed fees consume a smaller fraction of a wide stop. That alone says nothing about directional skill.

## How did the active trades exit?

Hold is the median time in seconds from fill to exit. Favorable and adverse moves are the mean best and worst excursions in points from entry. The drop from peak includes any loss below entry. A limit exit counts only its fill.

| Plan | Fills | Target / stop / time / gap | Hold | Favorable | Adverse | Peak to exit | Net USD per fill |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Quick | 9 | 1 / 5 / 3 / 0 | 84 | 2.39 | 6.33 | 7.42 | −28.86 |
| Structure | 3,716 | 1,470 / 1,339 / 907 / 0 | 223 | 2.16 | 2.48 | 2.41 | −4.95 |

**How much did price move before entry?** The median wait was 6 seconds. 1,454 of 3,725 fills were worse than the signal price. Mean signed slippage was -0.02 points, positive for worse fills. At entry, 2 were at or beyond the stop and 36 at or beyond the target.

**Did gains disappear?** 1,158 of 1,950 losing trades showed a favorable move worth more than the round-trip cost. Their first peak came a median 72 seconds after entry.

**How close were missed targets?** Among 2,250 stop or time exits with the target ahead at entry, 392 covered at least 75% of the distance and 104 reached the target price without a target fill. The limit requires another tick and a pending stop takes priority.

**How far did stops slip?** 696 of 1,344 filled worse than the stop. Mean signed slippage was +0.27 points. Gross loss exceeded planned risk on 631 of these trades.

### What happened after the exit?

Moves start at the exit fill in the original direction. R is the planned stop distance. Count only uninterrupted windows. Both extremes can occur in one window and these totals cannot establish which came first.

| Exit | Next | Complete / exits | Median favorable pts | Median adverse pts | Reached +1R | Reached −1R |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Target | 1 min | 1,471 / 1,471 | 1.25 | 0.50 | 145 | 53 |
| Target | 5 min | 1,469 / 1,471 | 2.75 | 2.00 | 529 | 354 |
| Stop | 1 min | 1,343 / 1,344 | 1.00 | 0.75 | 72 | 96 |
| Stop | 5 min | 1,341 / 1,344 | 2.25 | 2.25 | 406 | 425 |
| Time | 1 min | 905 / 910 | 0.75 | 0.75 | 8 | 15 |
| Time | 5 min | 899 / 910 | 1.75 | 1.75 | 204 | 173 |

Among losing stop exits, 1,340 had five minutes of coverage with the target still ahead. Price moved enough to cover the loss in 298 cases and traded at least one tick through the original target in 74. These counts cannot establish executable exits.

### Would the other exit plan have helped?

Compare total net USD only where both plans closed after the same entry time and price. Switching exits could change later eligibility, so these fixed entries do not simulate a second portfolio.

| Family | Pairs / fills | Quick | Structure | Chosen | Chosen minus other |
| --- | ---: | ---: | ---: | ---: | ---: |
| Anticipate | 686 / 686 | −2,368.17 | −2,871.92 | −2,871.92 | −503.75 |
| Break | 378 / 378 | −1,917.41 | −2,258.66 | −2,253.66 | −331.25 |
| Magnet | 2,284 / 2,290 | −10,556.48 | −11,570.23 | −11,570.23 | −1,013.75 |
| Reject | 282 / 283 | −1,371.54 | −1,205.29 | −1,205.29 | 166.25 |
| Retest | 88 / 88 | −462.36 | −518.61 | −518.61 | −56.25 |
| All | 3,718 / 3,725 | −16,675.96 | −18,424.71 | −18,419.71 | −1,738.75 |

Among paired entries, the chosen plan earned more on 1,332, the same on 758 and less on 1,628.

## What changed on the other feeds?

Across 22 full-calendar dates with partial one-second coverage, 371,498 of 425,244 observed ES seconds had a paired MES close. Of 58 completed rank-only ES trades, 47 could be compared on both paths. Their ES net was 133.91 USD and their MES net was 138.91 USD. At 642 matched signals before filtering, ES net was −3,866.99 USD and MES net was −3,739.49 USD. These latter actions overlap. Only timestamps with both prices are available for MES, and selection and cooldowns follow ES. No live spread, queue or signed order flow was observed.

The separate [minute study](m3-minute.md) runs from 2019-05-06 to 2026-07-31. Its 192,769 simple five-minute holds averaged −3.86 USD after costs. This series cannot recover intraminute stop ordering.

## Scope and limitations

Across training and evaluation, 45,774,763 observed snapshots on 1,668 dates produced 118,806 decision times and 237,201 bracket alternatives. 92,500 decisions included an earlier visit to the area. 118,560 had a last-complete-minute volume comparison. The clock incorporated 2,056,643 matched archival minutes, 182,024 sampled activity estimates and 12,799 minutes without usable volume.

Options maps existed on 1,389 dates and at 40,405 decision times. 2,388 decisions used a frozen area containing a wall. A frozen area can outlast the current map. Prior-date SPY chains are repriced every five cash minutes. They reveal neither intraday position changes nor dealer exposure signs. In 2026 only 17 dates have maps and none overlap the one-second sample.

Quotes typically arrive about every three seconds in the long replay. A rapid sweep, target or stop can pass between observations. Secondary bars, SPY option books and VIX readings can have publication delays or revisions. The independent minute archive ends in July 2026. Later sessions use sampled activity and lose daily references once stale. Contract identification, especially across rolls, is uncertain. These figures cannot establish tradability.

[Frozen decisions](m3-protocol.md) · [Levels](m3-levels.md) · [Fit](m3-fit.md) · [Exits](m3-exits.md) · [Research](m3-research.md) · [Reproduce](m3-run.md)
