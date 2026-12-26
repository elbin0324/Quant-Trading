# Independent audit of SPY V29

The locked primary and the auction challenger both lost money in the delayed 2025–2026 replay. A separate Python ledger reproduced every recorded decision status, fill, fee, liquidation mark summary, daily balance and maximum marked drawdown in the 24 detailed accounts examined. The calculations support the reported simulation results. Actual order handling, borrow, market depth, quote freshness and future profitability remain unverified.

## Locked results

Each account started with USD 30,000. Standard fills used one cent of adverse impact per share per side and a complete intervening minute. Stressed fills used an additional minute and two cents per side.

| Period | Policy | Standard net | Stressed net | Standard marked drawdown |
| --- | --- | ---: | ---: | ---: |
| Jan 2025 – Dec 18, 2026 | Primary | −1,313.17 | −2,327.28 | 4,092.87 |
| Jan 2025 – Dec 18, 2026 | With auction entries | −1,898.47 | −2,661.27 | 4,307.77 |
| Jan 2018 – Dec 18, 2026 | Primary | 17,317.68 | 13,100.46 | 4,600.40 |
| Jan 2018 – Dec 18, 2026 | With auction entries | 24,896.40 | 19,663.23 | 4,864.77 |

The continuous history includes development years and overlaps the short test. The fresh 3× primary account ended at 26,958.62 under standard fills and 25,001.54 under stress. The 3× challenger ended at 25,000.69 and 25,001.49, respectively. An account can be unable to fund another share while remaining slightly above the 25,000 floor. The number of explicit floor breaches alone understates that risk.

## Verification scope

- The independent input check reuses the prepared SPY tape and upstream feature builders. It reconstructs the risk grid and paired outcomes, refits the annual ridge parameters with weighted second moments, rebuilds peer marks from the local session archive, and independently calculates the prior-date peer adjustment and the two entry rules. The largest discrepancy in the 12 annual parameter sets was under 1.4 × 10⁻¹². All 28,482 qualifying directional votes and all proposals matched. The recent account had 2,937 primary opportunities plus 209 auction additions. The continuous account had 17,114 plus 755.
- The ledger check uses integer millionths of a dollar for prices and integer cents for settled amounts. It starts from the exported qualifying votes, reconstructs confirmations, and simulates the account independently of the native execution engine. Two periods, six funding and policy combinations, and two cost assumptions produced 244,468 proposal rows and 59,200 fill rows. These counts include repeated observations across scenarios. The check covers the primary, combined, below-two, three, three-wide and combined-three ledgers. Exit variants, alternate data feeds, sampled executions and resampling use separate research diagnostics.
- The source review through 2024 matched 1,548,187 observed full-session minutes against the private archive. It found 8,969 exact repeated rows, 23 absent full sessions in August 2016 and 113 missing minutes in six retained sessions. It verified all ten context fields against the stored prior-day conventions. In 62 empirical suffix tests, the 84 features at 2,074 decision clocks stayed unchanged. This checks the selected archive, declared session schedule and timestamp convention. The vendor's original capture clock and later revisions remain unknown.
- The development checks used 2015–2021 and then 2022–2024. Both periods informed V29. The three-month block comparisons synchronize draws across rules and center each daily mean. They measure search sensitivity inside specific groups of 36 and 60 choices. They condition on trained signals and funded daily paths, omit other design attempts and provide no estimate of prospective success. The historical directional controls retain the original model's proposal clocks. They can lose the ability to trade near the floor. A favorable comparison to those controls does not establish an edge over cash.

## Reproduction

From a checkout containing the research dependencies, use these commands. Set PREP to the prepared data folder containing all.npz and dev.npz. The archive directory data must contain the original m2 sessions and m14cboe inputs. Keep raw files private. Use normal Python assertion mode and limit BLAS and OpenMP to one thread. The tests use synthetic arrays only.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m unittest quant.m28.independent.test_independent
python -m quant.m28.independent.v29_ledger "$PREP/all.npz" artifacts/model29 ledger_check.json
python -m quant.m28.independent.v29_inputs "$PREP" data artifacts/model29 input_check.json
```

The final two commands validate the detailed books and the proposal generation separately. Their reference summaries are v29_ledger.json and v29_inputs.json. Other modules provide the earlier development checks listed in PLAN.md. The development confirmation and peer-selection checks additionally require the recorded v29_confirm.csv grid and the original V28 pilot and validation result folders. No audit connects to a broker or accesses an external service.
