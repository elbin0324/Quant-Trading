# V14 · What did the level observations change?

**They changed which entries cleared costs.** The full model and the model using only market conditions favored the same side on every event that either account completed under ordinary execution. Yet the full model lost $8,356.22 on settled trades and the market model lost $2,703.14. Each account also had one unresolved order. Here is how a small change in forecasts affected the two accounts.

## What the model estimates

At each observation simulate a long and a short using the same [delayed entry and protective rules](m13-exits.md). Call their net results L and S and the dollar value of the planned stop before fees R. With one MES, R is $5 times the stop distance in points. The [regression](../quant/m14_learn.py) estimates the advantage of buying over a coin toss in units of that risk.

**Target y = (L − S) / (2R).** A positive value favors buying at either a prior high or a prior low. Keep ties, including cancellations, at zero. Omit pairs with either result unknown. The two stops may end positions at different times, so the common gross payoff can differ from zero. For orders we assume it averages zero. The [forecast audit](m14-challenge.md) checks that assumption separately.

For a prediction x the two projected net amounts are Rx − $3.72 and −Rx − $3.72. An order requires |x|R above $3.72. For example, x = 0.05 with a ten-point stop gives $2.50 gross and a projected $1.22 loss. At a twenty-point stop the same prediction gives $5 gross and a projected $1.28 gain. The threshold varies from 0.093 stop units at eight points to 0.0372 at twenty. The [account](../quant/m14_account.py) treats differences within $0.000000000001 of break-even as a tie. Both ordinary and stressed replays use the ordinary forecast.

## How earlier observations enter

Each January from 2021 through 2026, pool all previous full years available since 2020. The [half-hour grid](m13-grid.md) supplies market observations. [Level reactions](m13-signal.md) supply the same market data measured at their confirmation times plus nine reaction inputs. The grid sets those nine fields to zero. Only reactions can become orders. The one-second feed supplies no training examples.

For each scheduled session split the clock into half-hours beginning at 18:00 Eastern. If k complete pairs share a half-hour, give each weight 1/(4k), counting grid and reaction rows together. Thus one ordinary observation and three reactions in the same half-hour each receive weight 1/16. Four occupied half-hours carry a total weight of one, reflecting the two-hour maximum hold. Overlap and dependence remain. Only past training observations use these counts.

The learner minimizes the sum of weighted squared residuals plus 1,600 times the sum of squared coefficients, including the intercept. The [protocol](m14-plan.md) fixes this penalty. With one stop unit of noise it corresponds to a coefficient scale of 1/40 in a Gaussian ridge model. That is an assumption about effect size. It can influence how often forecasts clear costs. No trade frequency or realized profit enters the penalty, and we ran no search over alternative values.

The full model uses an intercept and [24 measurements](m14-features.md). The market comparison refits 16 coefficients after excluding all nine reaction inputs. The clock comparison refits five coefficients using just an intercept and two sine and cosine pairs. All three use identical observations, weights and penalties. Each decides independently whether it expects to cover costs.

| Forecast year | Complete training pairs | Weight | Effective degrees of freedom out of 25 | Approved proposals |
|---|---:|---:|---:|---:|
| 2021 | 13,318 | 1,940.00 | 7.36 | 729 |
| 2022 | 28,046 | 4,194.25 | 10.52 | 1,805 |
| 2023 | 45,830 | 6,681.25 | 12.66 | 227 |
| 2024 | 60,517 | 8,940.00 | 13.77 | 384 |
| 2025 | 75,885 | 11,273.00 | 14.70 | 886 |
| 2026 | 92,564 | 13,625.75 | 15.53 | 818 |

Effective degrees of freedom measure how strongly the fitted regression responds to its training labels. For each eigenvalue h of XᵀWX, add h/(h + 1,600). As history grew, more variation in the predictors survived shrinkage. Annual approvals still varied sharply. In the final fit the 38,722 complete reaction pairs contributed 27.4% of total weight. Market measurements were present on both sources.

## Why the accounts diverged

Across all 40,618 decisions, adding the nine reaction terms and refitting shifted the signed dollar estimate by a median absolute $0.42. To separate the two effects, multiply each reaction input by its annual coefficient and sum the nine products. That contribution alone had median absolute size $0.42 after multiplying by R. The corresponding median change from refitting the 16 shared coefficients was under one cent.

The nine terms shifted the estimate against the observed move on 31,371 decisions. Of 958 proposals approved only by the full model, 777 were buys after downward moves. Only one of those 958 proposals involved disagreement on the preferred side. The market model alone approved another 671 proposals. Both models approved 3,891, always in the same direction.

| Ordinary completed events | Full trades | Full net | Market trades | Market net |
|---|---:|---:|---:|---:|
| Both completed the same event | 1,029 | +$1,008.37 | 1,029 | +$1,008.37 |
| Only one model approved | 625 | −$5,975.00 | 322 | −$2,651.59 |
| Both approved, one account completed | 222 | −$3,389.59 | 211 | −$1,059.92 |
| **Total** | **1,876** | **−$8,356.22** | **1,562** | **−$2,703.14** |

To reproduce the table, match [orders](../artifacts/model14/ledger.csv.gz) to [forecasts](../artifacts/model14/offers.csv.gz) by date, contact second, approach direction, stage and trigger second. Keep ordinary exits labeled time, stop or gap. A full approval has nonzero `v14_side`. Market approval requires |market_r| × 5 × pts above $3.72. Distinct reactions can fill at the same second. Three more pairs of trades shared an entry time but came from different events.

Across all completed buys after a downward move, the full model lost $6,010.02 on 1,166 trades. The market model gained $1,347.61 on 712. These samples include different entries. One early approval can block later proposals, so the dollar differences alone cannot identify a profitable rule for switching sides.

## Verification

The [annual records](../artifacts/model14/fits.json) include feature order, coefficients, counts, weights and the cross-products XᵀWX, XᵀWy and yᵀWy. Set `const` to one. Combine the [seed](../artifacts/model14/seed.csv.gz) and earlier offers, restricting every training row to dates before January 1 of the forecast year. For the controls select the corresponding rows and columns of the cross-products. The [public verification](m14-verify.md) checks the exported calculations.

With the private feature tables, run `python -m tools.m14_refit`. The [independent fit](../tools/m14_refit.py) verifies source rows and recomputes weights. It appends 40 times an identity matrix to the weighted design and zeros to the weighted target, then uses least squares. All three sets of predictions matched to within 9 × 10⁻¹⁶ stop units on 40,618 main and 109 secondary decisions. Every primary approval agreed. Run `python -m unittest tests.test_m14_learn` for synthetic checks of weights, risk, sign, timing, duplicate rows and unavailable outcomes.
