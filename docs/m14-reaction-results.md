# V14 · Did following the reaction cover its costs?

**No forecast cleared the $3.72 round trip.** The [exploratory continuation model](m14-reaction.md) predicted positive gross returns on 6,174 of 40,618 opportunities. Its highest estimate was $3.39, still $0.33 short. Both accounts stayed at $30,000 with zero orders across all 1,482 scheduled dates. The experiment failed the activity and financial tests.

| Year | Known training outcomes | Decisions | Positive gross forecasts | Highest projected gross |
|---|---:|---:|---:|---:|
| 2021 | 5,625 | 5,843 | 789 | $1.67 |
| 2022 | 11,468 | 7,926 | 2,129 | $3.39 |
| 2023 | 19,390 | 5,777 | 15 | $0.16 |
| 2024 | 25,167 | 6,175 | 515 | $1.23 |
| 2025 | 31,335 | 7,389 | 1,353 | $1.83 |
| 2026 through Dec 11 | 38,724 | 7,508 | 1,373 | $1.96 |

The closest call was a downward retest hold on February 24, 2022. The predicted gross was 0.033904 stop units. With a twenty-point stop on one MES, one unit was $100. The required gross was 0.0372 units. The model declined before checking account availability or cash.

## What would following every reaction have earned?

The reaction fixes the direction. Before accounting for overlaps, 40,600 decisions had a known outcome in that direction. Ordinary execution had six cancellations at zero and 18 unresolved outcomes excluded from the average. The average net forecast was −$4.07. Following every reaction would have averaged **−$4.13** under ordinary execution and **−$6.49** under stress.

| Per known opportunity | Mean realized net | 95% whole-month interval |
|---|---:|---:|
| Ordinary | −$4.13 | −$4.93 to −$3.33 |
| Stress | −$6.49 | −$7.32 to −$5.68 |

The ordinary gross forecast reduced mean squared error by just 0.000050 squared stop units relative to predicting zero. The interval for model error minus reference error was −0.000349 to +0.000226. With no approvals, a comparison to other opportunities on the same dates has no estimate. These overlapping outcomes describe the available reactions. A single account cannot trade all of them.

The [protocol](m14-reaction-plan.md) followed inspection of the main results. The fixed penalty shrinks forecasts toward zero and may reduce participation. We kept it unchanged. This result does not establish that every continuation strategy loses. It leaves no evidence for trading this specification.

## Reproduce the replay

Run the following with the research dependencies and the published V14 seed, offers and summary in place.

```sh
python -m unittest tests.test_m14_reaction tests.test_m14_reaction_study tests.test_m14_reaction_check
python -m tools.m14_reaction
```

The [learner and replay](../tools/m14_reaction.py) retain only the 2020 event rows from the [seed](../artifacts/model14/seed.csv.gz), identified by a present contact second. Each later annual fit adds only preceding years' events from the [offers](../artifacts/model14/offers.csv.gz). Read `f_rule` for direction. Reconstruct the gross outcome by restoring the $3.72 fee to the chosen side's ordinary net. When both net labels are zero, the order canceled and gross is zero. A settled quarter-point payoff is a multiple of $1.25 and cannot exactly offset $3.72. Only a missing payoff on the chosen side excludes a row.

The [forecast table](../artifacts/model14/reaction.csv.gz) preserves negative predictions in `reaction_r`. Multiply by five times `pts` to obtain projected dollars. The [order ledger](../artifacts/model14/reaction-ledger.csv.gz) has a header and no entries. The [results](../artifacts/model14/reaction.json) contain annual coefficients, account histories summarized by year, [selection checks](../tools/m14_reaction_check.py) and the verdict. Intervals use the same 5,000 paired draws of calendar months as the [main audit](m14-challenge.md).

A separate check on private reaction rows used the original gross payoffs directly and solved the weighted regression by augmented least squares. All 40,618 predictions matched within 6 × 10⁻¹⁶ stop units and every decision agreed.
