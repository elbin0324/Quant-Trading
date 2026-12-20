# Model 13 · Did it choose the right signals and sides?

**Only 275 of 916 completed trades in 2025–26 had a positive net forecast.** The activity screen ranked the size of the model's directional advantage relative to the planned risk. A high rank could still correspond to a forecast loss after the $3.72 expense. The recent trades had a combined forecast of −$465.16 and lost $2,438.77.

## Could positive forecasts alone meet the requested pace?

The model found **479** opportunities with a positive net forecast on **244 of 484** recent scheduled dates. Even taking every one, including overlapping positions, would fall short of one per scheduled date on average. The separate positive-forecast account used all 244 dates, completed 358 trades and lost $1,581.76.

| Ordinary execution | 2021–26 | 2025–26 |
|---|---:|---:|
| All opportunities | 40,618 | 14,897 |
| Positive net forecast | 3,237 | 479 |
| Passed activity screen | 4,047 | 1,371 |
| Also had a positive net forecast | 1,947 (48.1%) | 440 (32.1%) |
| Completed positions in activity account | 2,670 | 916 |
| Completed with positive net forecast | 1,248 (46.7%) | 275 (30.0%) |

Both forecast groups lost money on completed trades. The 1,422 trades with nonpositive forecasts lost $2,937.34. The 1,248 with positive forecasts lost $2,176.31. Simply removing the first group from the ledger would overlook the orders that could replace them. The independently routed positive-forecast account also considered opportunities below the activity cutoff.

## Did the selection help?

Before account constraints, the 4,047 approved opportunities averaged **−$0.91** per proposal. Randomly distributing the same number of approvals among similar opportunities on the same days averaged −$3.12. The estimated advantage of **+$2.21** had a 95% interval of +$0.07 to +$4.32. In 2025–26 the advantage was +$0.28 [−$4.01, +$4.67]. This suggests a possible benefit to selection in the full sample, with little evidence of persistence.

On the 2,670 ordinary trades, holding entry times fixed, the model earned almost exactly what buying every entry would have earned. The model lost $1.92 per trade, including expenses, against a forecast gain of $0.25. The table gives the estimated improvement per trade over each alternative, with paired 95% intervals.

| Fixed-entry alternative | 2021–26 | 2025–26 |
|---|---:|---:|
| Follow the reaction | +$3.39 [−$0.32, +$7.15] | −$0.81 [−$7.40, +$5.39] |
| Trade against the reaction | +$0.21 [−$3.29, +$3.67] | +$1.80 [−$5.70, +$9.32] |
| Buy every time | +$0.02 [−$2.79, +$2.80] | −$0.97 [−$4.70, +$3.06] |
| Fair coin | +$1.80 [−$0.88, +$4.55] | +$0.49 [−$4.98, +$5.63] |
| Reassign the same mix of longs and shorts | +$1.07 [−$1.43, +$3.60] | −$0.89 [−$5.98, +$4.07] |

Giving greater weight to decisions where the two directions paid very different amounts, the model chose the better side for **51.80%** of that weight. It needed **53.71%** to break even. Recently it captured 50.44% versus 52.80% required. Under combined stress, the account completed 1,968 trades and captured 51.38% versus 56.67% required. The difference in stressed and ordinary results includes a change in trading dates as capital ran low.

## What the comparisons measure

Each [historical opportunity](../artifacts/model13/offers.csv.gz) has a protected long and short payoff. Both start from the same delayed ES mark and pay the same expense at one MES contract. Their stops can lead to different exit times. We match the [ledger](../artifacts/model13/ledger.csv.gz) to date, original contact second, approach sign, stage and decision second. Cancellations earn zero. A missing outcome excludes that side from the forecast check and excludes the pair from directional comparisons.

Four overlapping groups answer different questions.

* **All** includes the preferred side at every decision.
* **Active** includes every decision passing the historical cutoff for directional advantage. Some may have a negative net forecast.
* **Economic** includes every decision with a strictly positive ordinary net forecast, whether or not it passed the activity screen.
* **Fills** includes only completed trades in the primary account. For stress, use that account's own completed trades. Both scenarios retain the ordinary forecasts.

The first three groups can contain simultaneous opportunities and proposals after the account runs out of capital. Their average returns are per opportunity. Even on fixed fills, replacing one direction can change the time at which the account is free again. See the [chronological accounts](m13-results.md) for results with constraints reapplied to each alternative.

## Measuring direction after costs

For net dollars L and S under long and short protection, the expected payoff of a fair coin is C = (L + S) / 2. A choice of sign s earns C + sD, where D = (L − S) / 2. The reaction rule follows the observed displacement from the level. Its inverse trades against it. Both use the same entry as the model.

To measure how much direction mattered, weight each correct side by |D|. The fraction of all such weight it captures is q. Across the matched entries, total net equals the sum of C plus (2q − 1) times the sum of |D|. Break-even therefore requires q = ½ − sum(C) / (2 × sum(|D|)). A tie contributes its actual C and zero weight. If the sides always tie, both fractions are undefined.

## Two checks using random reassignment

**Side.** Match the calendar month, reaction direction and whether the decision occurred in cash hours (09:30 to 16:00 Eastern). Within each group, reassign the same number of longs and shorts to the same opportunities. For every opportunity the expected net equals C plus D times the group's mean sign. A group with only one side contributes zero difference.

**Selection.** Match the exact session date, reaction direction and cash-hours flag. In each group, reassign the same number of activity approvals across all opportunities with known payoffs. Each opportunity keeps its own predicted side. With k approvals the expected total net is k times the group's average payoff. Compare it with the actual approvals before trading constraints. Also report the subset where the group contained both an approval and a pass.

Both comparisons compute the exact mean over possible assignments. They use realized counts, so neither could set a live threshold. They hold only the stated characteristics fixed. Differences in risk, market conditions and finer timing can still affect the estimates.

## Reproduce

Run `python -m unittest tests.test_m13_challenge` and `python -m tools.m13_challenge` with the research dependencies and published files. The [calculation](../tools/m13_challenge.py) reproduces the [full results](../artifacts/model13/challenge.json). Each interval uses the 2.5th and 97.5th percentiles of 5,000 paired whole-month draws with replacement, seed 4017. Recompute each denominator per draw, omit undefined draws and require support in at least two months. Intervals describe the fitted historical policies. They omit refitting, repeated research on this history and dependence across months.
