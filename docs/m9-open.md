# Model 9 · Can the new signals support two contracts?

## Protocol before the account comparison

Use the already fitted [Model 9](m9-plan.md) signals and [four two-MES exits](m9-partial.md) without any frequency restrictions. The main Model 9 results and the earlier Model 8 comparison are known. The following entry screens are diagnostics with no tuning or promotion.

* **Staged** requires the sum of the forecast gross dollars for the half-B target and the runner to exceed $7.44. This directly models the unchanged split.
* **Optimistic** requires the maximum of eight raw exit forecasts to exceed $3.72. Maximizing noisy estimates introduces selection bias. This deliberately optimistic diagnostic also includes methods outside the four tested here.
* **Rule** requires the gross forecast for the predetermined Model 9 family exit to exceed $3.72.
* **Joint** requires the Model 9 conservative score to exceed $3.72.

Use the same scores under stress. Rank simultaneous triggers by descending score, earlier contact, then alphabetical setup. Take every feasible positive signal, including new reactions from the same contact at or after the last leg exits. No windows, rolling participation thresholds, cooldown, quotas or trade-count limits. Retain a single open position, $240 planned loss per pair, $300 plus realized session net, $20,000 equity floor and day locks after interrupted orders. Restart at $30,000 for 2021–23, 2024 and January 2025 through December 11, 2026. Repeat with doubled delays and $6.22 per contract. Account for both contracts' fees. Count idle dates, including in 95% whole-month intervals for daily net. Compare each exit on the two-runner account's fixed entries and in independently rerouted accounts. Compare tightening directly against the unmodified split. A screen can yield zero trades. The other three screens and the tightened stop have no direct forecast of the two-leg payoff.

## Replay results

**Removing participation restrictions left very few forecasts above costs.** Of 43,282 recent Model 9 signals, just one cleared $7.44 in projected gross on the two-leg split. Even accepting a signal whenever any of eight raw forecasts exceeded costs admitted only 115, across 65 of 484 scheduled dates. The [Model 8 replay](m9-partial.md#replay-results) took many more trades under the same account rules. Its forecasts and signal directions differed.

| Period | Decisions | Staged | Optimistic | Rule | Joint |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 55,206 | 9 | 1,216 | 58 | 690 |
| 2024 | 17,141 | 0 | 49 | 8 | 7 |
| 2025 through Dec 11, 2026 | 43,282 | 1 | 115 | 51 | 1 |

These counts precede account constraints. Screens overlap. **All 16 ordinary development accounts lost money.** In 2024 all 12 that traded lost money. The four staged accounts had no qualifying signal. The [full results](../artifacts/model9/open.json) include stress, daily intervals, loss overruns, fixed entries and independent accounts for all periods.

### Recent account outcomes

Each cell gives ordinary and stressed net USD, in that order. Both contracts start with the same stop based on the observed price band. Taking both targets means closing both at half the original Model 8 volatility distance. The split leaves one runner. Tightening moves that remaining stop only after the first profit order fills.

| Entry screen | Both targets | Both runners | Split | Split and tighten |
| --- | ---: | ---: | ---: | ---: |
| Staged | −117.44 / −124.94 | −117.44 / −124.94 | −117.44 / −124.94 | −117.44 / −124.94 |
| Optimistic | +81.00 / −379.06 | +22.78 / −164.78 | −115.97 / −409.78 | −209.66 / −614.72 |
| Rule | −144.92 / −389.92 | −970.40 / −1,452.90 | −701.65 / −1,049.15 | −729.15 / −946.65 |
| Joint | +70.06 / +60.06 | −69.94 / −67.44 | +0.06 / −3.69 | +28.81 / +21.31 |

The staged screen's only entry was a November 19, 2025 retest. Both legs hit the initial stop. The joint screen's only entry was a December 18, 2025 break. Its split gained $7.50 gross and paid $7.44. A single observation cannot establish the relative value of the exits. The rule screen filled 43 ordinary positions when taking both targets and 35 for each other exit, on 31 dates.

### What changed under the optimistic screen?

Maximizing the forecasts creates selection bias. The following figures illustrate what this permissive screen bought in the recent ordinary account.

| Exit | Positions | Gross | Costs | Net without best two days | Realized / marked drawdown |
| --- | ---: | ---: | ---: | ---: | ---: |
| Both targets | 100 | 825.00 | 744.00 | −666.98 | 1,046.60 / 1,194.10 |
| Both runners | 88 | 677.50 | 654.72 | −1,034.90 | 1,517.18 / 1,649.62 |
| Split | 88 | 538.75 | 654.72 | −794.90 | 1,257.18 / 1,353.37 |
| Split and tighten | 89 | 452.50 | 662.16 | −888.59 | 1,095.35 / 1,242.85 |

Closing both positions at the target cost $277.50 on the same 88 entries as the two-runner account. Leaving earlier allowed 12 additional positions worth $335.72. The $58.22 overall improvement has a paired daily 95% interval from −$3.57 to +$4.41. Splitting instead cost $138.75 on those 88 entries. Tightening reduced the split payoff by another $140.00 there, then one extra position returned $46.31. None of these changes demonstrates a dependable improvement. The ES tape can miss executable MES prices between observations.

### Reproduce

With the private annual Model 9 predictions, archived paths and ES observations in place, run the [comparison](../tools/m9_open.py) from the project root. It checks the original development freeze and compares the clocks and gross payoffs of both simultaneous-exit strategies against twice the archived single-contract outcomes. The protocol hash covers the text above “Replay results” without trailing whitespace.

```sh
python -m unittest discover -s tests -p 'test_m9_open.py'
python -m tools.m9_open
```
