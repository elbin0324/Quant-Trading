# Quant Trading

Backtest a daily trading rule on one stock or ETF, inspect every fill, and compare the result with buying and holding the same instrument. Runs locally with **Python 3.11+** and the standard library. No account, broker connection, API key, or network access is needed for the demo or CSV backtests.

## SPY intraday research

The [SPY project](spy-research/) contains the intraday simulator, source code, tests, trade ledgers and [V29 review](spy-research/artifacts/model29/review.pdf). Both strategies lost money in the recent test. The [handoff](spy-research/HANDOFF.md) explains the results and the proposed next experiment.

Run `cd spy-research` before following the intraday project’s instructions. Use `python3 tools/resume.py` there to verify the saved results. Raw market archives stay local. The daily backtester below runs from the top-level directory.

## Run the demo

From the repository root, run

```sh
python -m quant_trading demo
```

Open `runs/demo/report.html` in a browser. Switch between equity and drawdown, inspect dates with the arrow keys, and review each trade and walk-forward period. The HTML works offline. The example uses deterministic synthetic weekdays with overnight gaps. It does not represent a security or follow an exchange holiday calendar.

Each run creates a new folder. The next demo will use `runs/demo-2/`. Supply `--out runs/my-study` to choose a new directory.

![Synthetic walk-forward report with strategy and buy-and-hold equity curves](docs/demo.png)

## Test your own prices

Create `data/prices.csv` with one instrument and one row per trading session, oldest first. A minimal CSV looks like this.

```csv
date,open,close
2024-01-02,100.10,101.25
2024-01-03,101.40,100.50
2024-01-04,100.90,102.75
2024-01-05,103.00,102.50
```

```sh
python -m quant_trading check data/prices.csv
python -m quant_trading backtest data/prices.csv --fast 1 --slow 2
```

The `check` command validates the input without writing files. It reports an unused adjusted close column, absolute close-to-open moves of at least 30%, gaps longer than seven calendar days, and zero reported volume. These are review prompts. The backtester preserves all valid bars and includes warnings in the HTML and JSON. For adjusted OHLC, whole-share rounding refers to adjusted units and may differ from historical share counts.

For a longer series, try these examples.

```sh
# Trend following, with 50% of cash invested on entry
python -m quant_trading backtest data/prices.csv --fast 20 --slow 100 --allocation 0.5

# New closing highs and lows, whole shares, 5 bp adverse slippage
python -m quant_trading backtest data/prices.csv --strategy breakout --entry 55 --exit 20 --whole-shares --slippage-bps 5

# Refit an SMA rule every 126 sessions using the preceding 504 sessions
python -m quant_trading walk-forward data/prices.csv --train 504 --test 126 --grid 5:20 10:50 20:100 50:200
```

- Headers are case-insensitive. Optional `High`, `Low`, `Volume`, `Ticker` or `Symbol` fields are validated when present. Prices must be positive and finite. Dates must be unique and strictly increasing. Missing sessions are never filled.
- Use `--adjust` when your file has raw OHLC and an `Adj Close` or `adj_close` column. It rescales each session's OHLC using adjusted close divided by raw close. Omit it if prices are already adjusted. Raw input with splits or dividends can give misleading results.
- `--start YYYY-MM-DD` and `--end YYYY-MM-DD` limit fixed-rule execution dates. Include the earlier warm-up rows in the CSV. Without a start date, the first eligible open follows the initial signal.
- `python -m quant_trading backtest --help` lists every option. Installing with `python -m pip install .` also adds the `quant-trading` command.

## Compare strategies over the same dates

```sh
python -m quant_trading compare data/first.csv data/second.csv --adjust
```

Supply one or more CSV files with unique filenames. Omit `--adjust` for already-adjusted prices. The command compares the default SMA crossover, breakout, walk-forward SMA and buy-and-hold separately for each instrument. It trims unmatched history at either end and rejects missing sessions inside the shared range. All files need at least 705 sessions in common.

Open `runs/compare/index.html` to inspect the results or use `comparison.csv` for analysis. Each rule links to a detailed backtest. The [four-stock historical check](docs/historical-check.md) includes exact reproduction commands, returns, drawdowns and cost sensitivity.

## Reproduce a historical check

The optional [Bokeh sample data](https://pypi.org/project/bokeh-sampledata/2026.3/) contains archived Quandl WIKI daily data ending March 1, 2013. To extract an example locally, run

```sh
python -m pip install bokeh_sampledata==2026.3
python examples/historical.py MSFT
python -m quant_trading walk-forward data/MSFT.csv --adjust
```

With the defaults, 3,270 bars yield 2,566 out-of-sample sessions from December 19, 2002 through March 1, 2013. The walk-forward strategy returned **29.61%** with a **−28.11%** maximum drawdown. Buy-and-hold returned **39.23%** with a **−57.94%** maximum drawdown. These cumulative historical results are a reproducibility check on a single surviving stock. They do not establish a trading edge.

## Use the Python API

This example works in a notebook opened at the repository root or after installing the package.

```python
from quant_trading import Settings, SmaCross, backtest, benchmark, summarize, synthetic_bars

bars = synthetic_bars()
settings = Settings(initial_cash=10_000, commission_bps=1.5, allocation=0.8)
run = backtest(bars, SmaCross(20, 100), settings)
hold = benchmark(bars, run)

for account in (run, hold):
    result = summarize(account)
    print(account.name, f"{result.total_return:+.2%}", f"{result.max_drawdown:.2%}")
```

For a file, import `load_history`, use `history = load_history("data/MSFT.csv", adjust=True)` and check `history.warnings` before passing `history.bars` to the engine. Filenames can be strings or paths. Bar prices and account settings accept integers, floats and `Decimal` values. The cash ledger uses decimal arithmetic.

## What happens in a run

| Rule | Decision after the close |
| --- | --- |
| SMA crossover | Hold while the fast simple moving average exceeds the slow average. Ties go to cash. |
| Breakout | Enter above the highest of the previous entry-window closes. Exit below the lowest of the previous exit-window closes. Otherwise keep the prior target. |
| Walk-forward SMA | Choose the highest training Sharpe from the grid, then use that rule on the next block of sessions. |
| Buy and hold | Enter at the first eligible execution open, using the same capital, allocation, rounding, and costs. |

**Timing.** A decision made after session *t* closes can first fill at the open of session *t + 1*. The last close cannot trigger a fill inside the test. Positions remaining at the end are valued at that close. Closing trades pay costs on both sides.

**Sizing and costs.** The default account starts with 100,000 cash, invests up to 100% on entry, holds long or flat, and earns zero on cash. Slippage moves the fill against the trader by 2 basis points per side. Commission is 1 basis point of filled notional per side. The engine rounds quantities down to eight decimals or whole shares, including commission in the entry budget. It does not rebalance an existing position. One basis point equals 0.01%.

**Walk-forward selection.** All candidates share a common warm-up and trading window. Each training run starts in cash. Only returns through the final training close enter the selection. The next open uses the selected rule's last signal. The out-of-sample account carries positions and cash across refits, including a short final block. Undefined Sharpes are skipped. Ties follow grid order. If all are undefined, the target is cash. The highest defined score can be negative. The default grid needs at least 705 bars.

**Risk measures.** Daily returns use net closing equity relative to the previous close, starting from initial cash. Drawdown includes initial capital in the running peak. Volatility uses the sample standard deviation and 252 sessions per year. Sharpe assumes a zero risk-free rate. Annualized geometric return appears only after 252 sessions. Exposure counts invested closes. Win rate counts profitable round trips after costs.

## Check how stable the comparison is

The report and its JSON summary include four additional checks.

* **Trading costs** replays the original targets at zero and twice the configured rates. Each replay resizes the position with the available cash. A change in affordability can change the fill count. Walk-forward selections stay fixed. For a zero-cost run the alternative adds 5 basis points of slippage. Double rates are omitted if either would reach 100%.
* **Calendar returns** compound from the preceding year-end close, or from initial cash in the first year. Each row shows its actual dates, including partial years.
* **Rolling comparisons** count overlapping 252-session windows. A lead or deficit smaller than one basis point counts as a tie. Differences are in percentage points. The windows share observations and cannot be treated as independent trials.
* **Paired block bootstraps** show how sensitive the annualized return gap is to resampling consecutive strategy and benchmark returns together. Reports with at least 252 sessions include 2,000 draws each for 5-, 20- and 60-session blocks with seed 42. The middle 95% of these paths describes the historical sample under the fixed decisions. It cannot establish future profitability.

## Inspect the evidence

| File | Contents |
| --- | --- |
| `report.html` | Offline interactive chart, benchmark comparison, fills, and walk-forward selections |
| `summary.json` | Run settings, performance, training scores, and a SHA-256 fingerprint of the effective date, open, and close series |
| `equity.csv` | Daily targets from the previous close, holdings, cash, equity, returns, and drawdowns alongside the benchmark |
| `fills.csv` | Both portfolios' signal dates, fill dates, prices, quantities, fees, slippage, and realized profit or loss |
| `folds.csv` | Training and testing dates, chosen rules, and all training scores for walk-forward runs |
| `prices.csv` | Reusable synthetic prices for demo runs |

The `data/` and `runs/` folders are ignored by Git. Reports contain derived price and trading data. Check data redistribution rights before sharing them.

## Development

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q
ruff check .
ruff format --check .
mypy quant_trading
```

To add a rule, implement the `Strategy` protocol in [strategies.py](quant_trading/strategies.py). Pass a fresh instance to `backtest`. Keep all state inside the rule and only use the completed bars provided to `on_close`. Test that appending future prices never changes earlier results.

## Research limits

This is a single-instrument historical simulator. It assumes liquidity at the modeled fill, has no shorting, leverage, intraday stops, taxes, borrow fees, or separate corporate-action ledger, and cannot place orders. It treats each supplied row as a session. Check missing sessions, data revisions, adjusted-price methodology, and survivorship bias. Keep an untouched evaluation period when comparing many rules or revising a grid.
