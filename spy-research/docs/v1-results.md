# SPY Model 1 review

**Decision — keep the model offline.** The primary strategy lost **USD 384.32** after costs on 180 trades. Four simulated profitable exits depended on highs or lows that two comparison feeds did not confirm. This makes the original result too optimistic for a deployment decision.

[Interactive review](../artifacts/v1-feed/report.html) · [Primary ledger](../artifacts/model1/trades.csv) · [Feed investigation](v1-alternate.md) · [Frozen design](v1-protocol.md) · [Research sources](v1-research.md)

## What the model learned

Every two minutes from 10:05 through 15:45 Eastern, the model forecasts the payoff of six actions. It can buy or sell short with a three-minute bracket, an eight-minute bracket or a five-minute time exit. At each clock it estimates the return of every action on the same price path. The resulting training labels capture the consequence of hitting a stop before the price moves back. The system stays flat unless the best forecast clears estimated costs plus one dollar on 100 shares.

- **Chart information.** The 52 chart inputs include multi-horizon moves, pivots confirmed by completed bars, opening and prior ranges, distance to VWAP, volume relative to the same clock, trend, pressure, sweeps, failed breaks, pushes and retests. See the [rules](v1-chart.md). They cannot reveal individual stop orders.
- **Options information.** A second expert adds 36 measurements of strike concentration, open interest, unsigned dollar gamma, proximity, repricing, wall changes, expirations and interactions with chart features. A five-minute rejection is evaluated against the wall fixed at the start of the window. Market-wide dealer positioning and intraday changes in contracts held are unknown.
- **Payoff estimation.** For each bracket, half the difference between long and short outcomes estimates direction. Half their sum estimates the payoff the two sides have in common due to the shape of the price path. Each expert combines a multi-output ridge regression with 48 randomized trees. Directional estimates shrink toward the average across exits. Chart and options forecasts receive equal weight where both are available. Without qualifying lagged books, the chart model and its own calibration apply.
- **Out-of-year calibration.** Train from 2014, using 2013 as warmup. Generate annual forecasts from 2017 onward using only earlier years. Estimate one slope for each policy from its previous years’ predictions for the highest gross forecast at each clock. The combination is calibrated on all prior eligible decisions, including fallback clocks. This limits the upward bias from choosing among six noisy predictions. It cannot eliminate that bias. The ledger forecast total for the 180 selected trades was +589.77 net, versus −384.32 realized in simulation.
- **Timing and risk.** The decision sees only completed bars. Allow one full minute before the entry open. Stop gaps fill at the adverse open, and a target needs a further cent of penetration. If a single bar reaches both, charge the stop first. At most eight attempts per day. The realized loss limit of USD 150 can only prevent subsequent trades. The worst trade lost USD 304.88 and the worst day lost USD 323.27. [Detailed conventions](v1-exits.md) include commissions, regulatory reserves and price friction in conjunction with the [SPY cost study](sp-markets.md).

The teams committed the protocol before fitting, in Git commit `09256b4`. The evaluation spans January 2, 2020 through December 16, 2026. Each test year is scored by an earlier fit. The study is exploratory because previous projects inspected overlapping dates and instruments. The data providers do not supply complete publication and correction histories. No results in this document are from an actual brokerage account.

## What happened each year

P&L in USD is based on 100 shares and includes zero-trade days. These simulations use scheduled full US stock sessions. They exclude half-days, overnight trading, financing, currency conversion, taxes, stock borrow and account-specific restrictions. Short availability was assumed.

| Period | Scheduled full days | Days with eligible clocks | Days with usable options | Trades | Net USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2020 | 251 | 248 | 242 | 39 | −2,130.19 |
| 2021 | 251 | 250 | 248 | 1 | −131.98 |
| 2022 | 250 | 250 | 250 | 78 | +292.84 |
| 2023 | 248 | 248 | 248 | 8 | +80.54 |
| 2024 | 249 | 249 | 249 | 6 | +401.55 |
| 2025 | 247 | 247 | 215 | 31 | +877.41 |
| 2026 through Dec 16 | 240 | 240 | 17 | 17 | +225.51 |
| **Total** | **1,736** | **1,732** | **1,469** | **180** | **−384.32** |

All 93,810 scheduled 2026 regular-hours minutes were obtained, including the early close omitted from the strategy. November is the only month of 2026 with a verified daily options sample. Eligibility also depends on prior books and data quality. The first session of 2026 can use December 2025 history. Across the test period, 158 trades had options context. **The 2026 result cannot validate year-round gamma signals.** Excluding December 14–16, which have questionable volume, leaves the primary total unchanged. Earlier coverage gaps include March 2020 trading halts. Partial sessions stop at the first unusable minute. No primary position was unresolved.

Of 295,959 eligible decisions, 1,000 met the one-dollar net hurdle before position, cooldown and daily limits. The model traded on 89 days across 36 months. That falls short of a frequent trading strategy. Forcing an attempt every 30 minutes subject to risk controls produced 12,738 simulated trades and lost USD 55,424.79. The cost of extra turnover is material.

Gross P&L was +499.47. Modeled costs totaled 883.79. Win rate was 45.6%, profit factor 0.96 and peak-to-trough loss measured at session closes 3,377.54. Doubling per-fill friction lost 641.78 and delaying entry by an additional minute lost 1,147.57. The daily net 95% block interval was −3.38 to +2.52. Relative to the chart-only policy it was −2.12 to +0.52 per day. Removing the best month leaves −1,155.06. Four of ten deployment checks passed.

## Which exits helped?

R is a price range estimated at the signal, 70% current ten-minute mean true range and 30% of the same-clock median over 20 prior full sessions. It has a four-cent floor. The following rows apply each exit to **the same 180 entry times and directions**. Positions can overlap when an alternative exit extends the holding time. These totals isolate exit effects and do not describe three deployable portfolios.

| Exit | Stop | Target | Stops | Targets | Time exits | Original bars net | Three-second net on 123 matched paths |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Quick, 3 min | 1.25 R | 1.75 R | 49 | 23 | 108 | +455.69 | −1,440.89 |
| Runner, 8 min | 1.80 R | 3 R | 59 | 24 | 97 | +616.54 | +66.59 |
| Timed, 5 min | None | None | 0 | 0 | 180 | −3,248.76 | −2,102.58 |

The primary selector actually chose 100 runners and 80 timed trades. It never ranked the quick bracket highest on an executed trade. Restricting the model to Quick alone changed entries and direction choices. It generated 70 trades for +2,518.85, with a 95% daily interval from −0.09 to +3.88. Skipping calibration entirely produced 460 trades for +3,503.59, with an interval from −1.71 to +5.43. Neither comparison qualifies as a substitute for the frozen primary result. Tests share the same observations and were not adjusted for selecting a winner.

## Why the data check matters

On the 123 primary trades with acceptable three-second coverage in 2021–25, last-price replay changed net from +1,741.46 to −817.59. Of 124 trades in those five years, one had a stale entry. A three-second snapshot can miss short-lived prices and has no bid or ask. [The comparison](v1-snapshot.md) prompted a second investigation, added after the primary results were known.

On 51 fixed entries from January 2023 through September 2026, a second minute archive changed net from +1,134.74 to **−1,152.21**. Four disputed exits explain the difference. The original archive credited +2,039.32 on those four. Alpaca recorded −247.63. The snapshot replay recorded −260.63. Three happened on April 23, 2025. The [price comparison](v1-alternate.md) documents each high, low and target.

Replacing the actual signal inputs as well, with no coefficient or threshold changes, produced 32 trades and **−1,408.63** over that shorter period. Quick alone dropped from +2,111.52 to +194.56. The uncalibrated version fell from +1,827.11 to −1,726.75. The archives share a source after April 9, 2026. The annual training data were left unchanged. This is a sensitivity exercise, not an independent forward test.

## Review and reproduce

The ZIP includes portable models, forecasts, ledgers and a standalone HTML report. Keep it private. No broker login, original history or installed packages are required to check the published accounting with Python 3.11 or higher.

```sh
python3 -m quant.v1_verify artifacts/model1
```

The [recording replay](v1-watch.md) reconstructs the latest session from an ascending CSV of completed minutes. The [read-only IBKR paper recorder](spy-ibkr.md) can supply those bars. The options expert requires compatible complete daily books. A partial intraday IBKR chain cannot reproduce historical features. See the [Canadian account guide](sp-markets.md). Never provide brokerage credentials to this project.

For a full rebuild, set up the environment and obtain the inputs according to these guides. Raw data are excluded from Git and the ZIP. Rolling archive snapshots can change. Check the recorded hashes.

- [Minute sources](sp-source.md) and [2026 extension](v1-bars.md) supply `data/spy.csv.gz` and `data/spy-2026.csv.gz`.
- [Historical chains](sp-chains.md) and the [Marilux November sample](v1-chains.md) supply `data/spy-options.csv.gz` and `data/spy-options-2026.csv.gz`.
- [SPY snapshots](snapshots.md) supply `data/spy-seconds.csv`. The secondary test also reads `data/spy-2026-sources/alpaca.parquet`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[research,archive,ibkr]"
python -m unittest discover -s tests -q
python -m quant.v1 --data data --out runs/model1
python -m quant.v1_sensitivity runs/model1 --data data --out runs/feeds
python -m quant.v1_verify runs/model1
```

A credible next test needs time-stamped consolidated SPY bid and ask updates with sizes, condition-filtered trades, complete daily option books with known publication times and a new observation period. Reconcile the disputed prices before trusting a stop or target. There is no live trading path.
