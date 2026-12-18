# Review Model 6 and the joint follow-up

## Use the ZIP without market data

Extract the private ZIP. Open [the combined comparison](../artifacts/model6/report.html#joint) or the [original dashboard](../artifacts/model6/report.html). The page is self-contained. The blue account stayed in cash. Gold shows what happened when the model always reserved its highest-ranked plan. Click a gold point to open a trade. The 6B section includes the ordinary trades from the additional full-weight comparison. Select another period to see its history.

On Python 3.11+ run these commands from the extracted project root. They use only the standard library. Allow time for the first command to read all 657,421 attempts.

```sh
python3 -m quant.m6_verify artifacts/model6
python3 -m tools.m6_joint_review
python3 -m quant.m6_predict artifacts/model6/portable/final-example.json
python3 -m quant.m6_predict artifacts/model6/portable/development-example.json
python3 -m tools.m6_retest
python3 tools/m3_preview.py --current 6
```

The last command is an optional viewer if your browser limits local files. Open [the local dashboard](http://127.0.0.1:3000/#joint) and stop the server with Ctrl+C. The server permits verified report pages only. The ZIP includes Model 6 and 6B outputs, [portable first-contact estimates](m6-predict.md), source and tests. The separate Git bundle includes source history without generated outputs.

The [verifier](../quant/m6_verify.py) checks the recorded hashes, cutoffs, eligibility, amounts, monthly confidence intervals and verdict. The [joint checker](../tools/m6_joint_review.py) checks trigger counts, recorded score thresholds and order arithmetic. The hashes detect differences relative to the supplied manifest. They cannot verify the original exchange data. Only the private reconstruction can check for signals missing from the release. Never load an untrusted model pickle.

## Interpreting the records

* Every account begins at USD 30,000 per evaluation period and scenario. Strategies are alternatives. The summary uses scheduled days, including dates with no trading. All orders are simulations. The code does not retrieve an account balance, hold IBKR credentials or send orders.
* Session dates label the closing day. Second zero is 18:00 Eastern on the previous calendar date. A setup's contact time is `s`. The entry instruction appears at `trigger_s`, followed by execution at `entry_s` if it fills. The time limit runs from contact. A stop can trigger before the order executes.
* Open the compressed CSV files using gzip. The main ledgers include all attempted watches. The interactive page displays 36,492 ordinary closed trades across the comparison accounts, sharing 27,919 distinct chart paths. Long paths retain selected extrema and observations near events for display. The simulation used every eligible observation.
* `joint-scores-*.csv.gz` contains the later study's trigger evaluations and ordinary hypothetical net. `joint-*.csv.gz` for the two policies contains headers alone because both abstained. `unshrunk-*.csv.gz` contains the additional orders under four execution assumptions. The JSON scoring tool replays the original 6 engine only. Refitting 6B requires the source data.

## Rebuild privately

Use a clean checkout without generated results. Prepare the [earlier market inputs](m4-run.md#build-on-the-private-inputs) through the Model 3 arrays, historical options source, accompanying SPY observations, Model 4 macro inputs and NQ flow. Keep the original private source files and their usage terms. No previous fitted models or IBKR session are needed. Work from the directory containing `pyproject.toml`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[research,archive,ibkr]'
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest discover -s tests -q
python -m tools.m6_walls
python -m quant.m6_panel --years 2020 2021 2022 2023 2024 --workers 3
python -m quant.m6_study train
python -m quant.m6_study review
python -m quant.m6_study freeze
cmp docs/m6-selection.json artifacts/model6/selection.json
python -m quant.m6_panel --years 2025 2026 seconds --workers 3
python -m quant.m6_study test
```

The [selection record](m6-selection.json) locks source, earlier private tables and fit hashes. This release used the same annual builder for all dates and fit and selected on 2020–24 only. The commands above separate materialization of the final dates as well. Platform, compression, numeric or vendor revisions may alter digests. Preserve the original study. A changed experiment needs its own new research directory and decision record. Do not bypass the check to claim equivalence.

```sh
python -m tools.m6_accuracy > artifacts/model6/earlier-accuracy.json
python -m tools.m6_accuracy --final > artifacts/model6/final-accuracy.json
python -m tools.m6_controls --start 2021 --end 2024 --by-year > artifacts/model6/earlier-controls.json
python -m tools.m6_controls --start 2025 --end 2026 --by-year > artifacts/model6/final-controls.json
python -m tools.m6_timing --final > artifacts/model6/timing.json
python -m tools.m6_seconds > artifacts/model6/seconds.json
python -m tools.m6_participation > artifacts/model6/participation.json
python -m tools.m6_sessions > artifacts/model6/sessions.json
python -m tools.m6_coverage > artifacts/model6/coverage.json
python -m tools.m6_paths --years 2020 2021 2022 2023 2024 2025 2026 seconds --workers 2
python -m tools.m6_prefix
python -m tools.m6_replay
python -m tools.m6_export
python -m tools.m6_offers
python -m tools.m6_joint_run fit
python -m tools.m6_joint_run replay
python -m tools.m6_joint_sensitivity
python -m tools.m6_joint_check --unshrunk
python -m quant.m6_report
python -m quant.m6_verify artifacts/model6
python -m tools.m6_joint_review
```

The [book study](m6-data.md) is separate. Its pinned input files and commands are listed there. The [prefix check](../tools/m6_prefix.py) masks later slots in precomputed options maps. It cannot determine when the underlying vendor published records. The [private account audit](../tools/m6_joint_check.py) independently selects trades from saved scores and paths. The [synthetic tests](../tests/test_m6_joint.py) compare the block regression with expanded least squares and perturb future inputs.
