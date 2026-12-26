# V14 verification from the published files

Run these commands from the extracted project root with Python 3.11 or newer. They use the standard library and require only the code and published artifacts.

```sh
python3 -S -m quant.m14_verify artifacts/model14
python3 -S -m unittest tests.test_m14_verify
```

**A successful check means the records reconcile.** The [simulation](m14-results.md) failed its financial and activity criteria. The ordinary V14 model closed 1,876 trades for a loss of $8,356.22. It also canceled one order and entered one position whose exit price is unknown. The loss is the sum of settled trades.

## What gets rebuilt

The [verifier](../quant/m14_verify.py) uses a separate scalar implementation of the [annual regressions](m14-learn.md) and order decisions. It shares the earlier offline checks of swing geometry, execution, calendar, cash and resampling. It never imports a production learner, account engine or broker client.

| Evidence | Check |
|---|---|
| `seed.csv.gz` | 53,861 historical grid rows through 2025 and 5,634 events from 2020. Grid rows carry no level effects. When triggers coincide the market terms, stop distance and paired payoffs must agree. |
| `fits.json` | Before reading each year's outcomes, solve the full, market and clock regressions using only earlier dates. Compare the training counts, weights, matrices, coefficients and effective degrees of freedom across all 18 fits. |
| `offers.csv.gz` | Check all 40,618 evaluations, including prior contact and retest chronology, clock and level transformations, missing inputs, risk distances, forecast arithmetic, preferred sides and approval after costs. |
| `seconds.csv.gz` | Check the 109 secondary decisions against the same annual fit. Keep these observations outside training and the main accounts. |
| Published execution fields | Reconcile prices shared across observations, fill and stop delays, settlement priority, marked bounds, fees and cash for both sides and both execution assumptions. Check the fixed, ten-minute, target and trail alternatives. |
| `ledger.csv.gz`, `daily.csv.gz` and `summary.json` | Reconstruct 18,265 submissions and 17,784 daily records over 1,482 sessions across six policies and two scenarios. Compare balances, blocks, settled and marked drawdowns, annual and recent results, whole-month uncertainty and the [decision criteria](m14-plan.md). |
| `v13-ledger.csv.gz` | Replay both V13 reference accounts from their published direction and approval fields. These checks take the earlier forecasts as inputs. |

### Training and decisions

The verifier groups complete payoff pairs by session date and half hour. A group with k pairs contributes 1/(4k) per row regardless of source. Ties stay in the group. For the 2026 fits, 92,564 of 92,605 historical pairs are complete. They occupy 54,503 half hours and include 1,500 ties. The remaining 41 records have an unknown outcome on at least one side.

Each annual fit uses the observed long-minus-short net difference divided by ten times the stop distance in points. The verifier accumulates the weighted products, adds a penalty of 1,600 to every diagonal including the intercept, and solves each system by row elimination. It recalculates forecasts from those solutions. The tests allow small differences in floating-point summation. Approval requires the published gross directional advantage to exceed $3.72 by more than $0.000000000001. Both scenarios use that same advance decision.

### What happens during an interruption

An order occupies its account through the second before its release. A later data gap cannot change the reason a still-occupied account skipped a proposal. Once a gap exit occurs, the account stays locked for the session.

Ten simulated submissions across the twelve accounts have no exit price, all on January 19, 2024. They represent the same feed interruption across five policies under both execution assumptions. Only the clock accounts avoided it. Before that date the ordinary model had closed 973 trades for a loss of $3,220.81. An unresolved order stays in the ledger with missing net and precludes a passing financial verdict. The continuation carries only known settlements into later sessions. Its balances and any later decisions affected by capital limits remain provisional.

## Limits

The hashes protect against changes relative to the supplied manifest. They cannot prove the source of the files. The exported measurements permit refitting and checking consistency across published marks. They cannot establish the completeness or original timing of the feed, reveal every intervening price, establish exact alternative exit triggers or prove that a real MES order would have filled. The additional exit and options studies have separate checks.
