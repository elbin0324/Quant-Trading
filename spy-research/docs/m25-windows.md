# V23–V25 · What if the account had started later?

**Changing the start month did not rescue V23 or V24.** Every complete twelve-month window lost money under every tested size and latency for those two strategies. V25 had some profitable periods. All began between February 2021 and March 2022. The best V25 period was December 2021 through November 2022 for all four policies at both delays.

[Response trades](../artifacts/model25/windows23.json) · [First sweeps](../artifacts/model25/windows24.json) · [Closing trades](../artifacts/model25/windows25.json) · [Continuous account](m25-funding.md)

## Sixty complete twelve-month periods

Each month from January 2021 through December 2025 starts a separate $30,000 simulation. Adjacent periods share eleven months. Counts describe sensitivity to starting dates. They cannot be read as independent trials or estimated probabilities of profit. A separate January 2026 start ends on December 11, 2026 and stays outside these summaries.

Median net results below are rounded to whole USD. The number in parentheses is the count of profitable periods out of 60. Each position uses one MES or up to three contracts as indicated.

| Rule | Position limit | Six seconds | Twelve seconds |
|---|---|---:|---:|
| V23 response | One MES | −$1,628 (0) | −$2,745 (0) |
| V23 response | $120 | −$4,812 (0) | −$7,383 (0) |
| V23 response | $240 | −$4,911 (0) | −$8,026 (0) |
| V23 split | $240 | −$4,936 (0) | −$7,952 (0) |
| V24 review | One MES | −$1,930 (0) | −$3,547 (0) |
| V24 review | $120 | −$5,462 (0) | −$9,666 (0) |
| V24 review | $240 | −$5,837 (0) | −$9,989 (0) |
| V24 split | $240 | −$5,932 (0) | −$9,983 (0) |
| V25 timed | One MES | −$860 (12) | −$1,322 (1) |
| V25 timed | $120 | −$1,233 (4) | −$1,694 (0) |
| V25 timed | $240 | −$2,238 (8) | −$3,293 (1) |
| V25 split | $240 | −$2,128 (5) | −$3,317 (0) |

The best V25 one-lot result was +$626.80 at six seconds and +$127.99 at twelve. The $240 timed alternative peaked at +$1,398.42 and +$240.65. Its worst marked drawdowns reached $6,036.82 and $6,837.24. No V25 rolling account had a floor rejection. In V24, 44 of 60 stressed $240 accounts without a partial sale had a floor rejection. Their largest peak-to-trough marked loss was $11,397.75. A $20,000 admission floor limits new commitments, while drawdown also reflects earlier gains and losses that overshoot reserves.

## Six January starts, one MES

These periods share no trading dates. The last one ends early. They use the same previously fitted forecasts and observed price series.

| Start | V23 six seconds | V24 six seconds | V25 six seconds | V25 twelve seconds |
|---|---:|---:|---:|---:|
| 2021 | −$1,259.45 | −$1,333.08 | −$811.44 | −$1,290.19 |
| 2022 | −$770.72 | −$2,144.11 | +$279.36 | −$208.20 |
| 2023 | −$1,255.67 | −$2,492.21 | −$1,078.73 | −$1,494.98 |
| 2024 | −$1,759.81 | −$1,945.99 | −$643.76 | −$1,195.01 |
| 2025 | −$2,469.24 | −$1,287.60 | −$1,721.24 | −$1,981.30 |
| 2026 partial | −$2,423.03 | −$1,507.34 | −$1,861.75 | −$2,048.12 |

## How each period was reconstructed

The [replay](../quant/m25_windows.py) keeps every dated proposal, including orders a continuous account could no longer afford. It rechecks quantities, occupied time, losses, interruptions and remaining capital from each new start. It never replenishes the account during a period. V23 uses the prescribed response and trailing exit. V24 uses its original learned review. V25 uses the timed exit with an emergency stop. V25's split comparison also changes the remaining contracts to a trailing exit, so it combines two management changes.

Each date begins flat. When opening cash is at least $20,300, headroom above the floor is at least the $300 daily allowance. Both move dollar for dollar with realized cash. The replay can reuse that date's path for those starts, while recalculating the priority of funding denials at each actual balance. Below $20,300 it prices the date at each exact opening balance. Drawdown includes observed marks between fills and realized payments on any early sale. Missing committed prices make the window unavailable and suppress complete-period summaries if a required period is affected.

Run `python -m tools.m25_risk` to reproduce the tables. The [independent verifier](../tools/m25_window_audit.py) rebuilds 1,464 accounts from the proposal and price records, without the portfolio simulator or its caching. Run `python -m tools.m25_window_audit` and `python -m unittest tests.test_m25_windows` to check the archives and synthetic cases.
