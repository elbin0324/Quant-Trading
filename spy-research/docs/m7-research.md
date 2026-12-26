# Model 7 · Can the same price move mean different things at different hours?

The [trading study](m7-plan.md) waits for a reaction at a level. Earlier research suggests that an afternoon trend can continue as hedgers rebalance, while pressure near the US close can reverse overnight as liquidity providers shed inventory. The new daily inputs describe what investors paid for risk before the session. They supply context for that test. They cannot identify who must trade next.

## Evidence behind the test

* **Closing pressure.** [Gao et al., working paper abstract](https://api.crossref.org/works/10.2139/ssrn.2440866) found that the return from the previous close through 10:00 Eastern predicted the final half hour of an S&P 500 ETF over 1993–2013, especially on volatile or high-volume days. [Baltussen et al., Tables 7 and 12](https://academicweb.nd.edu/~zda/intramom.pdf) report that using the entire move from the previous close through 15:30 raised adjusted R² from 0.96% to 3.28% for the S&P 500 cash index in their historical sample. They found little evidence of the effect in futures from 16:00 to 16:15. A hedger short gamma may need to buy after a rise and sell after a fall. Their estimated gamma sign mattered. An entry at a level with a timed exit and barriers has a different payoff than their fixed closing interval.
* **Overnight reversal.** [Boyarchenko, Larsen and Whelan, pp. 3–5 and Table IX](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr917.pdf) found stronger overnight rebounds after heavier net selling in ES during 15:15–16:15, especially when VIX was high. They measured signed volume. The [sampled ES counter](m3-volume.md) lacks trade direction. A price decline on high volume is an imperfect substitute. For the simple 02:00–03:00 Eastern long, crossing the spread took the reported Sharpe ratio from 1.10 to −0.54.
* **What the options data can show.** The [Options Industry Council](https://www.optionseducation.org/referencelibrary/faq/general-information) explains that each outstanding contract has both a buyer and a seller. Even the largest [lagged SPY put concentration](m6-levels.md) leaves the dealer's exposure unknown. Repricing the old book changes gamma without a trade. Only 17 dates in the 2026 sample have any such map.

These studies motivate conditioning on the clock, pressure and risk. They do not establish a profitable level strategy. With one MES, a $3.72 round trip consumes 0.744 index points. For example, a perfectly symmetric ten-point win or loss with no overshoot would require a win rate above 53.72% to earn a positive average after costs. Actual exits can occur at different distances.

## New daily inputs

[The loader](../tools/m7_context.py) reads four additional Cboe series and a fresh copy of VIX to cover the 2019 warmup period. [Cboe's definitions](https://cdn.cboe.com/api/global/us_indices/definitions/all_indices.json) describe the underlying markets. The daily files contain index observations. They supply no strikes, customer classifications or executable MES quotes.

| Predictor | Meaning |
| --- | --- |
| `m_vix`, `m_vix_z` | Prior VIX close and its standardized value. Higher values indicate more implied S&P 500 volatility. |
| `m_skew_z` | Standardized SKEW, an SPX option measure of left-tail risk. |
| `m_vvix_z` | Standardized VVIX, the volatility implied by VIX options. |
| `m_vxn_ratio`, `m_vxn_ratio_z` | Nasdaq-100 implied volatility divided by VIX and the standardized ratio. |
| `m_rvx_ratio`, `m_rvx_ratio_z` | Russell 2000 implied volatility divided by VIX and the standardized ratio. |
| `m_known` | One when the block is available and zero otherwise. |

For example, when VXN is unusually high relative to VIX, a larger NQ move may reflect higher expected volatility of that index. It need not imply that ES will catch up. Neither ratio counts advancing S&P 500 members.

### Which close is usable?

For each session date take the immediately preceding NYSE session, including early closes. Ignore any holiday-only prints. A missing close in any of the five series suppresses the whole block. There is no fallback to another date. Compute each standardized value using the latest 60 complete observations from the 65 NYSE sessions **before** the prior close. Subtract their mean, divide by their population standard deviation and clip to ±4. A zero standard deviation gives a zero score. Insufficient history suppresses the block. Unknown blocks contain nine zeros, including the availability flag.

There are 1,731 complete dates among the 1,733 [scheduled full sessions](../quant/m2_sim.py) from January 2, 2020 through December 11, 2026. RVX lacks October 16, 2020, so October 19 has no block. SKEW lacks Friday, November 29, 2024, an early close, so Monday, December 2 has no block. VIX agrees with [Model 4](m4-data.md) on all complete dates.

**Time of use matters.** The date-level loader returns a candidate block. The caller masks it for the first 8,100 seconds after the 18:00 Eastern futures open, including after weekends. At 20:15 Eastern it may use the block. This conservative assumption uses the latest calculation end time in the Cboe definitions for these series (19:00 Chicago) plus 15 minutes. Individual indices can publish earlier. For example, the [VIX methodology, section 4](https://cdn.cboe.com/resources/indices/governance/Volatility_Index_Methodology_Cboe_Volatility_Index.pdf) lists regular dissemination through 16:15 Eastern. The CSVs contain neither historical receipt timestamps nor unrevised vintages. A forward test should record actual arrival times.

## Reproduce the cache

From the repository root with the research dependencies installed, use the first command only to retrieve missing inputs. The second command reads the existing cache offline and prints row counts, date bounds and SHA-256 digests. The third runs the [checks](../tests/test_m7_context.py). Use `from tools.m7_context import features` and pass an iterable of ISO session dates to `features(days)`. The function never downloads data.

```sh
python -m tools.m7_context --fetch
python -m tools.m7_context --verify
python -m unittest tests.test_m7_context
```

All five private originals in `data/m7daily/` end on December 17, 2026. The model's last candidate date uses December 10. The public histories change as observations are added or revised, so a later fetch can produce different hashes. Keep the cached originals private.

The `--verify` check separately fingerprints the 1,733 date-level rows before masking by trigger time. It compares session dates and all nine values rounded to ten decimal places. Later appends alone should preserve this SHA-256 digest, `15720c25292b28c1c62d8f8c0c32da2cf502e81bf1f3b8a935c92df9b63d53ad`.

| Series | Rows | SHA-256 of original CSV |
| --- | ---: | --- |
| [VIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv) | 9,340 | `b26d29df34e815becf4af0c5f76b59673a90dbffe0f8c8f0afb148dd0cbfc482` |
| [SKEW](https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv) | 9,293 | `58429dd82a29cbdeda284d472daf367c55dd61a26106cac5b815480da0d5984a` |
| [VVIX](https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv) | 5,170 | `6ccbc905b70f76eb3679c4e6c4b942a6f2f7d282e6a7610857945fd0d7e4c469` |
| [VXN](https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv) | 4,345 | `f674ba341ebc5503bdca7dc8f73a255fe30df043f393a98cdf1abb793b242fb5` |
| [RVX](https://cdn.cboe.com/api/global/us_indices/daily_prices/RVX_History.csv) | 4,336 | `b6589a00985a5553242f5c386b5120704800796ae2f35bec4d894824348e5934` |
