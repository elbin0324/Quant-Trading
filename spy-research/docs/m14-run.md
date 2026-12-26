# V14 · Open the study and check the results

## Offline review

Extract the ZIP and open [the V14 report](../artifacts/model14/report.html) in a browser with JavaScript enabled. It is self-contained. Select a year, choose an experiment and use **Daily replay** to open a session. Click a signal time to see the estimated payoff, the recorded reaction and the result of taking the opposite side at the same entry. The full model's grouped coefficients sum to the projected gross payoff for that side. The group values describe the fitted equation, without establishing causation. The separate [V13 dashboard](../artifacts/model13/report.html) is included for comparison.

**Inspect trade** opens the first missing settlement. Balances after this interruption use only known settlements and are provisional. [Results](m14-results.md) describe why the prototype cannot support live orders. No account, network connection or credentials are needed to view the reports.

From the extracted directory, use Python 3.11 or newer to verify the archive. These commands use the standard library.

```sh
python3 -S -m quant.m14_verify artifacts/model14
python3 -S -m quant.m13_verify artifacts/model13
python3 -S -m unittest tests.test_m14_verify
```

Optionally run `python3 -S tools/m3_preview.py --current 14` and open [the local report](http://127.0.0.1:3000/model14/). To restore the source history separately run `git clone -b main futures-model14.bundle model14-source`. Generated files are included in the ZIP. The bundle contains tracked source and documentation.

## Inspect the evidence

| Files under artifacts/model14 | Contents |
|---|---|
| seed.csv.gz, fits.json | 2020 reaction records, regular training grid through 2025 and annual coefficients |
| offers.csv.gz, seconds.csv.gz | Decision features, long and short paths and estimates for the primary and secondary feeds |
| ledger.csv.gz, daily.csv.gz, summary.json | Order history, availability, daily settlements and cumulative results for twelve accounts |
| settled.json, resolution.json | Results up to the first missing exit and an alternate valuation from independent minute bars |
| challenge.json, v13-ledger.csv.gz | Forecast and selection tests plus the prior primary accounts |
| adaptive.csv.gz, adaptive-ledger.csv.gz, exits.json | Changes from the early exit rule, rerouted orders and matched exit comparisons |
| cboe.json, lagged.csv.gz, options.json, options.csv.gz, options-ledger.csv.gz | Cboe source fingerprints, lagged indicators, supplemental fits, approvals and orders |
| reaction.json, reaction.csv.gz, reaction-ledger.csv.gz | Separate continuation experiment and empty order file |
| seconds.json, report.html, sha256.json | One-second check, interactive dashboard and hashes |

After choosing a policy and scenario, join proposals and orders by date, s, d, stage and trigger. Read the times as Eastern seconds from 18:00 the prior day. The original contact is s. The relevant contact for a retest is visit_s. The confirmation time is trigger. Exclude cancellations and unresolved exits from completed results. The [offline verifier](m14-verify.md) independently solves the primary and two reduced models from the exported observations. It cannot recover prices between samples, prove the raw history was complete or confirm executable MES quotes.

## Recompute diagnostics

The project uses Python 3.11 or later. Install dependencies in a virtual environment from the extracted root with `python -m pip install -e '.[research,archive]'`. Run in a separate copy because these commands rewrite outputs. The following need only the code, packages and published files.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m14_challenge
python -m tools.m14_exits
python -m tools.m14_resolution
python -m tools.m14_options
python -m tools.m14_reaction
python -m tools.m14_report
python -S -m quant.m14_verify artifacts/model14
```

## Reconstruct from original data

The underlying archives are excluded. The full pipeline requires the original [ES and peer observations](m2-tape.md) under data/m2, [minute ES bars](m3-volume.md) under data/m3bars, paired seconds under data/m3_second and the [six Cboe files](m14-options.md) under data/m14cboe with their original filenames. Match the checksums in cboe.json because the publisher updates these series. Keep the V13 release files in artifacts/model13 to verify all inherited paths. To regenerate those first see the [V13 guide](m13-run.md). Files before 2020 have minute resolution only and cannot reconstruct these signal paths.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m13_build --workers 3
python -m tools.m14_features --workers 3
python -m tools.m14_feature_check
python -m tools.m14_study
python -m tools.m14_refit
python -m tools.m14_challenge
python -m tools.m14_exits --rebuild
python -m tools.m14_resolution --rebuild
python -m tools.m14_options --rebuild data/m14cboe
python -m tools.m14_reaction
python -m tools.m14_report
python -S -m quant.m14_verify artifacts/model14
python -m unittest discover -s tests -q
```

The intermediate files remain under artifacts/m13_private and artifacts/m14_private. The independent fit check compares public and private measurements before refitting. The public artifacts contain derived measurements and selected prices, without the original continuous tapes.
