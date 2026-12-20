# Independent V16 replay

Keep the release folders together. From the repository root run the following with Python 3.11 or later. The verifier uses only the standard library.

```sh
python -S -m quant.m16_verify artifacts/model16
python -S -m unittest discover -s tests -p test_m16_verify.py
```

V16 needs its manifest and all files it names. Its sibling `model15` folder needs `sha256.json`, `timing.csv.gz`, `learn.csv.gz` and `accounts.json`. The V15 hashes cover the three inputs. The complete V15 replay separately checks the origin of the inherited forecasts.

## What it checks

* Identify open first visits from the V15 timing panel, including prior observations from 2020. Reconstruct the original features and outcomes, check the new feature lists, availability, as-of clocks, limits and coverage. Match each visit once with each input and each scoring year.
* Check bidirectional path payoffs, the price and session clocks, barrier logic, consistency of ES marks at shared timestamps and agreement of bridge exits with the earlier path where commitments coincide.
* Use only eligible earlier observations to check all 72 model baselines, fit periods and 2,304 exported trees. Traverse the published splits, calculate gradients and Hessians, require at least 200 historical examples per leaf, and check the regularized updates within an absolute tolerance of 0.0000001 to allow for float32 training gradients. Recalculate every current forecast and economic decision.
* Reconstruct the 20 funded policy and cost combinations in cents. Check every approval, block, same-mark charge, position lock, settlement and running balance. Recompute activity, drawdown, annual and recent results, verdicts and paired account differences over the calendar, including idle dates. Recompute key diagnostics for classification, vetoed gains and losses, paired prediction errors, proposals, matched changes to exits and selected whole-month confidence intervals.

## Limits

The replay checks consistency conditional on supplied rows and tree splits. It cannot verify the source archives, completeness of private observations, how histogram splits were chosen, individual raw peer moves or actual execution. The bootstrap measures variation in these observations with fixed forecasts. It omits uncertainty from model search and historical reuse. Release hashes detect changes only when the manifest is trusted.
