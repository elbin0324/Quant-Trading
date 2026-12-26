# Model 9 · How much is each exit worth on this setup?

The [setup](m9-events.md) fixes the side. The [estimator](../quant/m9_learn.py) can recommend passing on a short at resistance. Buying there requires a new long signal. For each of [eight exits](m9-exits.md) the estimator asks how often a filled trade earns positive gross, how large a win tends to be and how much the remaining trades lose on average. A high hit rate alone can hide poor payoffs.

## Example of a switch

Consider a hypothetical short with a ten-point baseline distance. Both methods enter at the same delayed price. The conditional dollar forecasts below include the possibility of slippage past a stop or target.

| Exit | Chance of positive gross | Mean win | Mean loss including flat trades | Expected gross |
| --- | ---: | ---: | ---: | ---: |
| Symmetric baseline | 52% | $48 | $45 | $3.36 |
| Alternative | 60% | $40 | $43 | $6.80 |

The alternative has a $3.44 forecast advantage on this trigger. Suppose the evidence across earlier signals of this setup supports only a $1.01 improvement after adjustment for uncertainty. The [joint policy](m9-plan.md) credits the smaller amount, bringing the entry score to **$4.37 gross, or $0.65 after ordinary costs**. It can still pass if the rolling threshold is higher. If either advantage is zero or negative, this exit cannot displace the baseline.

## What goes into training?

For each evaluation year the [training loop](../tools/m9_train.py) starts in 2020 and stops before October 1 of the previous year. That fourth quarter initializes the thresholds. Signals enter training without regard to the order limits or profitability of a historical account. Compare exits using exactly the same triggers, trade side and ordinary entry. Exclude cancellations and any signal with an unresolved outcome under **any** exit. Keep time exits, gaps with known fills, flat fills and the full size of losses exceeding planned risk. Consequently these forecasts describe resolved fills. They cannot establish how an unresolved position would have ended.

Let B be the original volatility distance in points. Express all outcomes in units of R = B × $5, including exits with a different stop. For each exit let Y be gross dollars on the permitted side divided by R. Weight each retained observation by `2^(−age/730) / sqrt(z_recent)`. Age counts calendar days to October 1. The recent count includes the current batch and all signals in the previous half hour, excluding the left endpoint. This reduces the influence of crowded periods. Overlapping signals can still share much of a price path.

| Component | Observations | Response | Estimate |
| --- | --- | --- | --- |
| p | All retained signals | 1 if Y > 0, otherwise 0 | Logistic regression |
| W | Y > 0 | Y | Mean with log link |
| L | Y ≤ 0 | −Y | Mean with log link |

Gross forecast in dollars is **R × [pW − (1 − p)L]**. A small positive gross counts as a win for p even if costs make the trade unprofitable. A filled flat trade contributes a zero to L. The model learns each exit's own realized payoff. It never receives a label naming the exit that did best in hindsight.

## How the five setups share information

Each fit pools data across families. The simple control uses 14 terms including its intercept. It uses only the baseline exit. The full model uses 47 terms for each component of each exit.

| Information available at the trigger | Terms |
| --- | --- |
| Both models | Intercept, side, fast sweep, indicators for before 09:30 Eastern, 09:30–10:30 and 12:30 onward, remaining minutes capped at 90, log B, log contact ATR and five family indicators |
| Full model, risk and context | Log of the ratio S/B between structural and baseline stop distances, flag for truncation at 20 points, five- and thirty-minute ES moves, thirty-minute gap between peers and ES, five-minute signed activity, clock-relative volume, level strength, earlier visit count and recovery rate, approach efficiency |
| Full model, reaction | Move since contact and in the last 15 seconds, movement efficiency, current candle close within its range, signed activity, sustained time outside the band, greatest excursion beyond the adverse edge, elapsed time, fraction of time inside and number of returns |
| Full model, earlier confirmation | Age and maximum extension of the parent move, zero on initial signals. Extension favors a successful retest and opposes either failed setup. |
| Full model, family differences | Each family can adjust the shared slopes for thirty-minute ES trend and efficiency since contact. |

[Market moves](../quant/m7_state.py) multiply by the trade side. Signed [reaction measures](../quant/m6_reaction.py) already point along the incoming approach, so multiply them by approach sign times trade side. The adverse excursion is the earlier recoil on a continuation or the earlier penetration on a reversal. Elapsed times, counts and relative volume use log of one plus the value, preserving the sign of time outside. See [the feature list](../quant/m9_learn.py) for the exact transformations. Option measures, future marks, fills and outcomes are outside the predictor list.

Use training weights to center predictors and divide by their training standard deviations. Use divisor one for side, indicators or deviations below 10⁻⁸. Limit the transformed values to ±4. Form family slopes by multiplying the transformed shared predictor by each original family indicator. This leaves less evidence for a separate slope when a family is rare. Apply these same transformations to every component, including the fits on just wins or non-wins.

For linear predictor η, minimize weighted average logistic loss for p and weighted average `exp(η) − response × η` for either magnitude. The latter targets a conditional mean even for noninteger observations. Add half the ridge coefficient times the sum of squared slopes, leaving the common intercept free. If m is the weighted response mean in the component sample, use ridge coefficient 0.5 × m(1 − m) for p and 0.5 × m for magnitudes. This fixes the penalty relative to the curvature at the constant fit. Newton updates limit changes in fitted η to two per iteration. The numerical limits for the logistic and exponential links are ±35 and ±20. Constant responses predict that value. A missing magnitude class contributes zero and has zero estimated probability.

## What evidence permits an exit switch?

Choosing the largest of eight estimates can favor noise. A tighter stop can mechanically change both win probability and payoff size. Shrinking those fits separately can disturb the balance between them, even at fair prices. The selector also requires improvement in **paired realized outcomes** within the family.

1. For each nonbaseline exit subtract baseline Y from its Y on each matched training signal. Call that difference d. Normalize the observation weights to sum to one within the family. Compute the weighted mean μ of d.
2. For each of D session dates sum the weights into a mass h and sum `weight × (d − μ)` into u. The standard error is `sqrt[D/(D − 1) × sum(u²)]`. The effective number of weighted dates is `N = 1 / sum(h²)`. Duplicating every observation the same number of times leaves the precision unchanged.
3. Use a one-sided Bonferroni adjustment over seven comparisons in five families. The standard normal quantile at `1 − 0.05/35` is 2.9827. For D ≥ 20 the credited improvement per unit R is `N/(N + 60) × (μ − 2.9827 × SE)`, using the unrounded quantile. The multiplier shrinks toward zero with the weight of 60 effective dates. With fewer than 20 observed dates credit zero.
4. At prediction time multiply that signed improvement by R to obtain `gain`. The alternative's gross decision score equals `ev_base + min(gain, ev_alternative − ev_base)`. The baseline score equals its own expected gross. The [account](../quant/m9_account.py) takes the largest score in the fixed exit order, baseline first on ties, and applies costs, threshold and feasibility checks.

In the example, μ = 0.09, SE = 0.02, N = 120 and R = $50 give the $1.01 credit. The nominal confidence adjustment covers the 35 family comparisons within one fit under a normal approximation and sufficiently weak dependence across sessions. It gives no simultaneous guarantee over annual refits, individual triggers or account profits. It can reject a genuine improvement limited to a subset of one family. If no switch qualifies, the baseline remains in use.

## Replay and audit

Each annual JSON fit in [the fit directory](../artifacts/model9/fits/) contains the following fields.

| Keys | Meaning |
| --- | --- |
| `year`, `cutoff`, `latest` | Evaluation year, first calibration date, last input date |
| `input_n`, `cancelled`, `unresolved`, `n` | Input rows, cancelled entries, rows unresolved for any exit and remaining matched fills |
| `exits`, `z` | Ordered exit names and the unrounded normal quantile |
| `simple`, `full` | Ordered `terms` beginning with the intercept, training `mean` and `scale` for the raw predictors before interactions |
| `models[method][component]` | For each exit and the simple control, `p`, `win` and `loss` each store row count `n`, coefficients `coef` in term order and a nullable `constant` override |
| `paired[exit][family]` | For each alternative, `n`, `days`, `effective_days`, `mean`, `se` and signed `gain` in R units. Empty families have a null mean. Fewer than two dates give a null standard error. |

For method k, `predict` preserves row indices and returns `p_k`, `win_k`, `loss_k`, `ev_k`, `gain_k` and `score_k`. Every field except p is in **gross dollars**. Win and loss are nonnegative magnitudes. The simple and baseline controls each have zero gain and use their own expected value as score. Use p and ev to check probability and gross forecast errors. Score is a conservative decision rule.

Run `python -m unittest tests.test_m9_learn` with the research dependencies. The [synthetic tests](../tests/test_m9_learn.py) check weighted dollars including flat and gap outcomes, feature orientation, ridge equations, session clustering, both switch requirements, JSON replay and alignment errors. A separate in-memory refit reproduced the saved 2021–23 parameters, forecasts and thresholds exactly on all 55,206 development signals.
