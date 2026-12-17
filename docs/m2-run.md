# Run and verify Model 2

The prototype is a local, read-only research system. There is no function to send a trade. The private ZIP contains the offline dashboard, coefficients, saved setup features and outcomes, all comparison ledgers and one historical example. The Git bundle contains the implementation and history. Market archives are excluded.

## Review without installing packages

Open [the dashboard](../artifacts/model2/report.html) directly in a browser. **Active research** shows the 959 trades from the separate activity experiment. Click any trade, open **Why this signal?**, and step through the path. The default cost-filtered model stayed flat. The ledger's internal strategy names are `selected` for the strict linear rule, `ranked` for the active paired rule and `first` for the untrained reference.

If the browser blocks local HTML files, start the report viewer from the repository root with `python3 tools/m2_preview.py` and open [the local dashboard](http://127.0.0.1:3000/) on that computer. The viewer checks the report against its release digest, serves only the dashboard and accepts no orders. It requires the generated report and manifest in `artifacts/model2`. Stop it with Ctrl+C.

With Python 3.11 or later, run this command in the extracted project folder. It checks the released file digests, recomputes all saved forecasts and checks portfolio accounting. It cannot validate raw exchange prices.

```sh
python3 -m quant.m2_verify artifacts/model2
```

## Replay a session with the one-second clock

The following commands use Python 3.12 and a virtual environment. They run locally. Installing dependencies may need internet access.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[research,archive,ibkr]"
python -m unittest discover -s tests -q
python -m quant.m2_watch artifacts/model2/example/2026-01-13.npy --day 2026-01-13 --model artifacts/model2/models/two-2026.json --activity
```

The included [historical snapshot example](m2-tape.md) is the first 2026 evaluation session with all three formation types in the active ledger. It produced 31 candidates and three hypothetical entries, for a net loss of USD 26.16. Each JSON event shows the setup, score, decision and additive forecast contributions. Use `--until 1466` to finish at the first signal, 18:24:26 Eastern on the previous evening. Omit `--activity` and use `--model artifacts/model2/models/linear-2026.json` to reproduce the selected strict policy. The date always denotes the futures session ending date. Only coefficients for the same calendar year trained on earlier sessions are accepted.

## Optional follow mode

The [IBKR recorder](m2-record.md) is separate and requires a compatible read-only local paper session with appropriate data subscriptions. The recorder was tested with fake events only. No one tested a real connection here. An offline CSV uses the same header and whole-second UTC times. The command below illustrates a fresh December 17, 2026 session file. Replace the date and name together for another session.

```sh
python -m quant.m2_watch data/m2-202703-01.csv --day 2026-12-17 --model artifacts/model2/models/linear-2026.json --follow
```

Start the recorder on a new file and follow the file during one full scheduled session. The monitor prints a heartbeat once per second. It checks for the most recent newly appended row no more than one second old. It uses the current processing second and never backdates a late arrival. No new mark means no new price action or fill. After a gap the next observation resets the chart context. An open simulated position may remain unresolved if the feed stops. It is never filled from an interpolated price. Quiet periods can prevent the engine from obtaining the required history. Pauses, stale values and clock drift can interrupt operation.

Use one uninterrupted run for any session you intend to evaluate. The monitor starts fresh, ignores older backlog and does not restore positions, losses or cooldowns on restart. Treat interrupted output as partial and replay the completed CSV offline to reconstruct it. Press Ctrl+C to stop. Keep broker recordings private. Use the applicable trading calendar, expiry and account permissions. Paper ports and read-only mode are safeguards for recording only.

## Rebuild the research from the original archives

Follow [the tape guide](m2-tape.md) for the historical ZIP and [the independent print guide](m2-quotes.md) for the optional eleven daytime files. Run in a fresh location with enough disk for private data and cached labels. The cache assumes fixed input files. Use a new directory after any source or converter change.

```sh
export OPENBLAS_NUM_THREADS=1
python -m quant.m2_tape data/tos.zip data/m2
python -m quant.m2_batch --cache runs/m2-panels --through 2023
python -m quant.m2_study --cache runs/m2-panels --through 2023 --out runs/m2-development
python -m quant.m2_batch --cache runs/m2-panels --through 2024
python -m quant.m2_study --cache runs/m2-panels --through 2024 --out runs/m2-validation
python -m quant.m2_batch --cache runs/m2-panels --through 2026
python -m quant.m2_study --cache runs/m2-panels --through 2026 --out runs/m2-final
python -m tools.m2_parity --release runs/m2-final --out runs/m2-final/parity.json
python -m quant.m2_quotes data/es-prints runs/m2-final/ledger.csv --out runs/m2-final/quotes.json
python -m quant.m2_second data/es-prints --out runs/m2-final
```

A rebuild generates the scientific outputs and the report. The sample session and SHA-256 manifest are packaging steps. Compression metadata and floating-point implementations can differ across systems. Compare ledgers and decisions. For the released portfolios, [the parity script](../tools/m2_parity.py) verifies all candidate scores and trade fields using one-second stepping instead of skipping quiet seconds.
