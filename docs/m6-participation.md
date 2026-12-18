# Model 6 · Did the engine learn when orders would fill?

**Yes, and some dollar rankings also separated stronger and weaker fills.** Across 48,410 development contacts in 2021–23, the engine ranked retest first 48,381 times and break first 29 times. Only one highest score was positive. The top-ranked plans entered on 4,473 contacts (9.24%) and earned **$0.08 gross per fill** against a $3.72 cost. That amounts to −$0.34 net per contact before account limits. Overlapping contacts cannot be added to estimate account earnings.

## What higher scores meant

For each plan compare the highest quarter of the engine’s dollar scores with the lowest quarter within each half-year. Every waiting plan entered less often in its highest quarter. The rejection and retest groups also earned more per completed fill. Even the strongest group, the highest retest quarter, earned only $1.96 gross per fill and lost $0.15 per contact. The intervals below are pointwise and exploratory.

| Plan | Score vs predicted fill rank correlation | Change in fill rate, percentage points (95%) | Change in gross per fill, USD (95%) | Top quarter net per contact |
| --- | ---: | ---: | ---: | ---: |
| Reject | −0.45 | −9.55 [−10.98, −8.17] | +0.83 [+0.08, +1.60] | −$1.09 |
| Sweep | −0.50 | −9.36 [−11.30, −7.39] | −0.91 [−1.75, +0.01] | −$0.67 |
| Break | −0.35 | −7.30 [−8.71, −5.92] | +0.57 [−0.43, +1.53] | −$0.95 |
| Retest | −0.20 | −1.13 [−1.92, −0.39] | +2.62 [+0.91, +4.40] | −$0.15 |

Touch and delay each entered on 48,409 of 48,410 contacts. Their top quarters lost $3.68 and $3.66 per contact. No position was unresolved in any plan.

## How predictable was entry?

The separately fitted entry model reduced Brier error for all four conditional plans. The simultaneous intervals cover all six comparisons. Touch and delay had only one missed entry each and errors increased by less than 0.000001. Such rare misses provide almost no evidence about future execution problems.

| Plan | Entry rate | Historical Brier | Fitted Brier | Error reduction (simultaneous 95%) |
| --- | ---: | ---: | ---: | ---: |
| Reject | 36.14% | 0.23081 | 0.22485 | 0.00596 [0.00515, 0.00677] |
| Sweep | 19.07% | 0.15454 | 0.14859 | 0.00596 [0.00526, 0.00665] |
| Break | 31.16% | 0.21468 | 0.20844 | 0.00624 [0.00525, 0.00723] |
| Retest | 9.23% | 0.08377 | 0.08350 | 0.00027 [0.00016, 0.00038] |

The original dollar forecast’s error decomposition below helps distinguish these effects. For sweep, predicting participation helped by 0.01074 USD² while the gross component cost 0.00387 USD². For retest the gross component helped more than the entry component, but the total improvement of 0.00401 USD² had a pointwise 95% interval of −0.00018 to +0.00811. Entering less often can improve a forecast of losses without making any trade worthwhile.

## Plan recorded before this diagnostic

The [engine](m6-learn.md) almost never forecast a positive net payoff in development and validation. One explanation is that the score favors watches that seldom enter. A plan worth −$4 per fill loses $2 per contact if half of watches enter, but only $0.40 if one in ten enters. The second plan has the higher value even if it has no advantage after entry.

This exploratory study uses only 2020–23 contacts. It leaves the decisions, trading rules and fitted engine unchanged. Score every eligible contact in 2021–23, including those skipped by the account. Keep normal execution and the $3.72 round trip. Report unresolved positions separately.

1. **Can the contact predict entry?** Refit the existing ridge and randomized trees each January and July using the same predictors, settings and 730-day half-life on all earlier contacts from 2020. Replace the target with the indicator of a simulated entry, including an entry whose exit is unresolved. Average the two predictions equally after limiting each to [0, 1]. Compare each plan with its own historical weighted fill rate. The primary measure is the reduction in mean squared probability error, the Brier score. A positive difference favors the fitted probabilities.
2. **Which contacts receive high dollar scores?** Use the saved walk-forward net forecasts. Within each plan and half-year compute the midranks of net forecasts and separately fitted fill probabilities. Correlate the centered percentile ranks across contacts. Compare the highest and lowest quarters of net forecasts on predicted and observed entry rates, gross dollars per completed fill and net dollars per resolved contact. Give equal scores at a boundary the same fractional weight. If every score ties, both groups receive the same contacts. Also count the highest-ranked plan at each touch using the original tie order. This describes scores before account limits.
3. **What contributed to dollar forecast accuracy?** For each plan and half-year, let M denote the historical net mean, p the historical fill rate and G the historical gross mean per completed fill. Use the original calendar weights and resolved training outcomes for these three quantities. At a new contact, I indicates a fill, g is realized gross and d is the engine’s forecast minus M. Average these contributions over resolved evaluation rows.

```text
Fill contribution            2 d (I − p) (G − 3.72)
Gross contribution           2 d I (g − G)
Adjustment penalty           −d²
Sum                           squared error of M minus squared error of M + d
```

This identity holds because M = p(G − 3.72). A positive fill contribution means the model adjusted in the direction of realized participation at a fixed historical payoff per fill. A positive gross contribution means the changes aligned with the payoff beyond that historical average. Their sum must cover the penalty to reduce forecast error.

Use 5,000 paired resamples of whole calendar months with replacement, seed 6607. For the six primary Brier gains use simultaneous 95% intervals based on the maximum absolute centered bootstrap deviation divided by each estimate’s bootstrap standard error. Other intervals are pointwise. Hold forecasts and rank groups fixed. These intervals omit model refitting, cross-month dependence and prior research on these dates. The quartiles use completed half-years for description only. Conditioning on actual fills changes the mix of market situations. No result establishes causation, live MES fill probability or a trading rule.

Run `python -m tools.m6_participation` with the research and archive dependencies and private 2020–23 event and 2021–23 prediction files. The [diagnostic](../tools/m6_participation.py) prints aggregate JSON. Run `python -m unittest tests.test_m6_participation` for synthetic checks of prior-only fitting, ties, unresolved exits, the decomposition and paired resampling.
