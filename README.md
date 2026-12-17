# MNQ Research

A Python prototype for testing fast Nasdaq-100 futures strategies. It can receive Interactive Brokers quotes, simulate one Micro E-mini Nasdaq-100 contract, replay recordings and generate offline interactive reports. **There is no broker order path.** The broker adapter requires a read-only local paper session. Every order and fill lives in the simulator.

**Decision for this version — stay flat.** No tested strategy earned a recommendation for further deployment. The order-book strategy still needs genuine MNQ bid/ask history. The [research review](docs/results.md) explains the decisions and links to the data. In the downloadable package, open [review.html](artifacts/review.html) in a browser for the interactive version. Research artifacts and market data are excluded from Git.

## Try it without an account

Use Python 3.11 or later with an IANA time zone database. Python 3.12 was tested. From the project root on macOS or Linux, run the following.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m quant demo --out runs/demo
python -m quant replay runs/demo/quotes.csv --sessions examples/sessions.csv --out runs/replay
python -m unittest discover -s tests -q
```

In Windows PowerShell, use `py -3.12 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the first two lines. Open `runs/demo/report.html` to inspect a simulated trade. The synthetic tape uses artificial price drift and bid/ask sizes to exercise the software. Its P&L has no evidentiary value.

Every command takes a **new** output directory. Each run saves `results.json`, `trades.csv` and a self-contained `report.html`. Ledger prices are index points, times are UTC with offsets, sides are +1 long or −1 short and cash fields are integer USD cents. Chart drawdown uses closed trades. A missing quote never creates a fictional closing fill. Open risk is reported separately.

## Reproduce the research

Run `python -m pip install -e ".[research,ibkr]"` for the full environment. No brokerage login or network is needed to run the tests. The base install skips optional dependency checks. This workspace contains private inputs under `data/`. To rebuild them elsewhere, follow the linked provenance notes. Archives rotate and must match the recorded fingerprints for exact replication.

| Study | Input | What it measures |
| --- | --- | --- |
| [Seconds forecast](docs/seconds.md) | [NQ snapshots](docs/snapshots.md) | A gradient booster predicts a 60-second change. Three years follow training. MNQ costs are modeled on an NQ price proxy. |
| [Volume](docs/participation.md) | [MNQ outrights](docs/outrights.md) | Trade continuation after a high-volume move. Select one contract using the prior session. Timed exits avoid guessing intrabar order. |
| [Pilot](docs/protocol.md) | [One MNQ contract](docs/bars.md) | Compare a reversal rule and [ridge regression](docs/forecast.md) through chronological validation, then evaluate a 21-session holdout. |

```sh
python -m quant seconds data/nq.csv --out runs/forecast
python -m quant participation data/active.csv --out runs/participation
python -m quant pilot data/MNQ_Z26_1min_sample.csv --out runs/pilot
python tools/review.py runs
```

The last command assembles this version's review and checks its reference totals. The other commands support their documented input ranges. The seconds and participation studies run offline. They have separate input requirements from the bid/ask event loop.

## Simulate on a quote stream

1. Read the [Canadian broker and CME guide](docs/markets.md). Check the contract, permissions and trading calendar. MNQ normally trades from Sunday evening to Friday afternoon with daily breaks. It cannot trade continuously through every weekend or maintenance window.
2. For historical data, use the [Databento MBP-1 converter](docs/history.md) or record [IBKR BidAsk updates](docs/data.md). Both use the same [quote format and execution rules](docs/execution.md). Each file must describe one dated contract. Never upload credentials to this project.
3. For real-time simulation, use `python -m quant paper --help` and the [local setup](docs/data.md). Set verified session intervals, including holidays and expiry, and keep the API read-only. The simulator cannot see a TWS session on a different machine. A new run resets local risk history. Treat each run independently.
4. To stop the paper process, press Ctrl+C or create the file `STOP` inside its run directory. Review unresolved positions before counting results.

The demo and quote replay default to the **book** strategy. The optional minute strategies are `--strategy reversal` and `--strategy ridge --forecast runs/pilot/forecast.json`. For a ridge replay, use only data after the model's training period. Real-time minute signals use quote midpoints, while the pilot used last trades. Results can differ.

## Code map

- `quant/engine.py`, `model.py`, `signals.py` handle simulated orders, controls and signals.
- `quant/ibkr.py`, `paper.py`, `databento.py` and `quotes.py` capture and validate market data.
- `quant/seconds.py`, `diagnostics.py`, `participation.py`, `bars.py` and `research.py` contain the historical studies and statistical checks.
- `quant/output.py` and `report.html` produce portable, network-free reports.
- `tests/` covers data quality, time zones, chronology, execution, accounting, model fitting and offline broker behavior.

The controls, one-contract size and dollar thresholds are experiment settings. They are independent of your savings, account permissions and margin limits. Futures are leveraged. Slippage, large moves and outages can exceed any modeled loss threshold.
