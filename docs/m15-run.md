# V15 · Review and reproduce the study

Extract the ZIP. Open [the standalone report](../artifacts/model15/report.html) with JavaScript enabled. Everything except the optional X links works offline. Choose a model, execution scenario and year. The session slider shows daily outcomes. Open **Inspect individual trades** to see simulated entry and exit marks. Filter for losses above planned risk. In **SPY posts**, select a date and then the initial post or a follow-up. All dates and clocks use Eastern time.

## Check the release

Keep the artifact folders together. These checks run from the extracted root on Python 3.11+ with an Eastern time zone database and require no research packages. The [independent verifier](m15-verify.md) describes the scope of each check.

```sh
python3 -S -m quant.m15_verify artifacts/model15
python3 -S -m quant.m15_verify_cash artifacts/model15
python3 -S -m unittest tests.test_m15_verify tests.test_m15_map tests.test_m15_map_signal tests.test_m15_map_account
python3 -S -m tools.m15_map --fixture
```

The last command runs an artificial test of the separate [paired map experiment](m15-challenger.md). It does not read the historical account data. An actual replay needs timestamped registrations and synchronized dated ES prices and MES quotes. There is no brokerage action in the experiment.

Optionally run `python3 -S tools/m3_preview.py --current 15` and visit [the local dashboard](http://127.0.0.1:3000/model15/). The [previous study](../artifacts/model14/report.html) remains available. The separate Git bundle contains the source history. To load it use `git clone -b main futures-model15.bundle model15-source`. The ZIP includes derived evidence, the source and reports for V13–15. Raw archives, credentials and virtual environments are excluded.

## Recalculate from the exported panels

Use a fresh working copy, since calculations replace their respective outputs. Verify the original archive first. Run these commands in the extracted directory with the project's research extra installed. The numerical experiments used one BLAS and OpenMP thread.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[research,archive]'
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m tools.m15_timing
python -m tools.m15_levels
python -m tools.m15_learn
python -m tools.m15_account
python -m tools.m15_loss
python -m tools.m15_ablation
python -m tools.m15_selection
python -m tools.m15_stats
python -m tools.m15_feed
python -m tools.m15_conflicts
python -m tools.m15_cadence
python -m tools.m15_cadence_compare
python -m tools.m15_report
python -m unittest discover -s tests -p 'test_m15*.py'
```

The report builder refreshes the file manifest. Small numeric differences may depend on the math libraries. The explanatory text and case summaries are specific to this release. Recheck the prose before using the template for any other run.

| Files under artifacts/model15 | Meaning |
|---|---|
| timing.csv.gz and timing.json | Initial visits, retests, trigger and fill paths, hindsight and executable comparisons |
| learn.csv.gz and learn.json | First-visit scores, coefficients by training cutoff, targets and outcome decomposition |
| portfolio.csv.gz and accounts.json | Every approved order and its routing decision, complete activity and financial checks, including zero-approval policies |
| loss.json | Secondary account outcome, losses and adverse fill decomposition |
| ablation.csv.gz, ablation.json, reduced-orders.csv.gz | Reduced model forecasts, paired daily comparisons and order ledger |
| levels*.csv.gz and levels.json | Pivots, alternate price watches, audit counts and comparisons |
| selection.json and stats* | Prior account replays, matched reassignments, sign refits and uncertainty |
| feed*, conflicts* and cadence* | Price substitutions, earlier-touch check and same-source observation pilot |
| calls.json | Publication timestamps, X links, response fingerprints, post-publication ranges and derived SPY chart values |

## Rebuilding from private inputs

The [timing](m15-timing.md), [level](m15-levels.md), [feed](m15-feed.md) and [cadence](m15-cadence.md) studies document the corresponding `--rebuild` commands. They need the original [sampled prices](m2-tape.md), [minute context](m3-volume.md), [one-second sample](m3-sources.md) or dated futures archive as applicable. A check of the release cannot prove the absence of missing market events in these inputs.

To recalculate the [SPY cases](m15-andrew.md), run `python -m tools.m15_calls FOLDER` before the report builder. The folder must contain each archived X oEmbed response under `p<post_id>` and the Yahoo Finance one-minute SPY chart response under `SP_5d.json` for December 14–18, 2026. The original rolling URL ceases to include those dates. The ZIP contains the computed case evidence, not copies of the source posts or raw price feeds.
