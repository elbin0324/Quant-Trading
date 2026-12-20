# Independent V17 replay

Run these commands from the matching repository root using Python 3.11 or later. The audit uses the standard library and the published `model17` folder.

```sh
python -S -m quant.m17_verify artifacts/model17
python -S -m unittest discover -s tests -p test_m17_verify.py
```

## What is checked

The verifier checks every file named by the release manifest. It rebuilds the half-hour calendar including scheduled sessions with no trading. It checks slot dispositions and eligibility against visible timestamps, quality labels, quarterly exclusions and the former afternoon pause. On valid clocks it derives the ES state from exported interval evidence. It checks ETF windows and age flags, counts availability, and verifies price and time consistency across paths, including stops measured from the delayed fill.

For each annual model, it reconstructs the earlier fitting sample and computes the normal-equation residual for each coefficient. The penalty of 1,600 on every parameter makes the solution unique, even with collinear predictors. The audit requires maximum absolute residual below 0.0000001. It checks economic decisions, the exact ES fallback on missing ETF coverage and the combined account's assignment of cash hours.

The verifier reconstructs the order and cash history for all ten primary accounts, including funded differences, annual results, idle dates and activity checks. It independently computes the ordinary and stressed paired forecast errors, cost and delay effects, approval and decision changes, selected confidence intervals and sign-control summaries. It compares the unchanged draw with the original results. It reads the randomized draws from the release.

Two follow-ups use the original market paths. The verifier checks the alternate loss weights, prior fit scales, fitted equations, revised forecasts and paired economics. It reconstructs the activity cutoffs from prior chronological predictions, resets both accounts in 2022 and checks added, displaced and restored fills. Neither follow-up is independent validation.

## Limits

This replay checks the consistency of published evidence. It relies on the supplied archive coverage, quality judgments, interval extremes and private ETF inputs. It cannot recover unobserved prices or authenticate the market data and simulated fills. It does not regenerate the 999 randomized fit histories, private data prefix checks, every explanatory table or the supplemental later-week rehearsal. Manifest hashes require a trusted manifest.
