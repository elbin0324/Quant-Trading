# V16 · Did richer information change the trading direction?

**All six sets of approvals followed the arriving move.** The trees could choose the opposite side at every visit. None of those opposite-side estimates cleared costs as the preferred trade. Adding context changed participation, with the largest drop on the shorter path.

[Protocol](m16-plan.md) · [Scores](../artifacts/model16/learn.csv.gz) · [Annual trees](../artifacts/model16/fits.json) · [Account results](m16-results.md)

## Same observations, different inputs

Each annual fit uses all earlier session years since 2020. Only 2021 through December 11, 2026 receive evaluation forecasts. All three specifications see the same 30,188 eligible [first visits](m15-learn.md), including commitments that may later cross a boundary before filling. The 529 V15 continuation approvals play no part in estimating coefficients or selecting tree splits.

* **Geometry** uses the [eleven V15 terms](m15-learn-plan.md) for distance, volatility, age, approach history and time.
* **Structure** adds 18 [ES measurements](m16-structure.md) including trailing price behavior, prior reactions and nearby reference prices.
* **Full** adds 10 [peer and volume inputs](m16-context.md). These arrive with a six-second lag for the peers and a two-second publication allowance after the end of a volume bar. Missing measurements contribute zero. A tree can still infer availability from a cluster of exact zeros.

The incoming direction d is +1 on an approach to a high and −1 on an approach to a low. All estimation uses that frame. Standalone market direction is absent. The approach features describe a move ending at first contact. The future reaction appears only in outcomes.

## Price both alternatives

Set B equal to half the frozen excursion H rounded up to a quarter point. The normalizer R = $5 × B prices a barrier measured from the pivot. It is distinct from the adverse distance at contact and the actual loss at settlement.

For each observation let F and A denote ordinary gross dollars from following and fading the approach. The early trade exits at either B barrier or at ten minutes. Both sides exit together, so A = −F. Estimate F/R. On the wide trade a favorable move can continue to H while an adverse move still exits at B. The 30-minute limit gives each side its own exit. Fit the average (F + A)/(2R) and half-difference (F − A)/(2R) separately. Exclude unpriced or canceled pairs in the relevant fit and retain priced gaps. Give every retained row unit weight without clipping the response.

Multiply estimates by R for dollar forecasts C and D. Set C to zero on early trades. Following forecasts C + D and fading forecasts C − D. Require C + |D| above $3.72 by more than $10⁻¹² and a nonzero D. Use market side d when D is positive and −d when negative. Stress keeps these ordinary decisions. The separate bridge comparison retains the original barriers and increases only the time limit. It has no fitted model.

| Path and inputs | Approvals | Dates with an approval | Fades | Approvals needing C to clear costs |
|---|---:|---:|---:|---:|
| Early geometry | 128 | 81 | 0 | 0 |
| Early structure | 57 | 40 | 0 | 0 |
| Early full | 27 | 20 | 0 | 0 |
| Wide geometry | 465 | 228 | 0 | 84 |
| Wide structure | 427 | 227 | 0 | 69 |
| Wide full | 312 | 178 | 0 | 68 |

These counts precede account checks. The final column counts approvals with |D| at or below costs. Among the 312 full wide approvals the mean shared estimate was $0.23 and the mean directional magnitude was $4.80. Removing C would change the rule and potentially admit other visits. The table describes the original approvals only.

## Predicting rejection is a separate task

Estimate the probability that the first observed crossing by 600 seconds is a rejection. Assign 1 to rejection and 0 to continuation or expiry. Omit a path with neither an observed hit nor a reliable deadline. In 2021–26 there were 30,178 known outcomes, including 5,950 expiries, and ten unknowns. The model uses all earlier known outcomes. It can predict a lower rejection rate simply because a deadline has become more likely.

On the frozen 529 V15 approvals, the full estimate averaged 47.08% versus 38.56% realized. A veto based on full exceeding geometry skipped 272, of which 104 rejected. Among 257 retained, 100 rejected. The veto avoided $6,395.89 of ordinary losses but sacrificed $6,502.80 of gains before portfolio constraints. The [statistical comparison](m16-stats.md) separates this diagnostic from the primary test of forecast error in dollars.

## Reconstruct the estimates

For each feature set use histogram gradient boosting with 32 rounds, learning rate 0.05, depth two, at most four leaves, 200 observations per leaf minimum, 63 bins, L2 penalty 100, seed 16026 and no early stopping. Use squared loss for the three monetary targets and binary log loss for rejection. With the pinned research dependencies and the published V15 timing, V16 structure, context and paths tables, run `python -m tools.m16_learn` and `python -m unittest tests.test_m16_learn`.

Every [fit](../artifacts/model16/fits.json) is keyed by forecast year and input set. Read the ordered `features` list. Each of `early_direction`, `wide_common`, `wide_direction` and `reject` records its training count, first and latest session, initial value and 32 trees. For example, the 2026 fits used 28,729 early payoffs, 28,726 paired wide payoffs and 28,714 known rejection labels.

Begin at `base`. Within each tree start at node zero. A four-number node gives the zero-based feature index, threshold and left and right child indices. Go left at or below the threshold. A one-number node gives the amount to add, already scaled by the learning rate. For rejection apply the logistic function after summing. For the other targets multiply by R. The [learner](../quant/m16_learn.py) checks these exported estimates against the fitted library on every scored visit before releasing predictions. This verifies the transformation of the tree outputs. It cannot validate observed crossing order between samples or execution on MES.
