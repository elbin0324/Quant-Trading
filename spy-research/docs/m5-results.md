# Model 5 · The trading decision

**Keep the strategy offline.** The original combination lost $2,290.26 on 408 simulated trades. The corrected version took none. The evidence gives no reason to trust either with capital. No IBKR session or live orders were used.

[Interactive report](../artifacts/model5/report.html) · [What the features added](m5-ablation.md) · [Forecast accuracy](m5-accuracy.md) · [Same-entry exit study](m5-fixed.md) · [Verify or reproduce](m5-run.md)

## What changed

1. At a confirmed level contact, the model compares a long and a short with the same planned risk and delayed fill. It can follow the observed reaction, fade it, or stand aside. The [level rules](m4-touch.md) rank nearby references, including moving averages, and freeze the contact band. Model 5 uses the [historical session schedule](m5-quality.md). Decisions arrive on fresh marks between candle closes.
2. The [level model](m5-structure.md) estimates the size and direction of a move using earlier visits, compression, candle structure and activity before and after contact. A [market model](m5-market.md) learns from 406,261 pairs sampled across the session. Shallow boosted trees model interactions among reaction, zone, volatility, price, flow, peer and options features. The option concentrations are unsigned proxies. We lack reliable signed dealer positions or live GEX.
3. A regularized combination learns from forecasts made in earlier half-years. The models refit each January and July. The [development debate](m5-revision.md) found a bias in how historical examples were weighted. A breakout followed by a quiet half-hour could get a bigger vote than a similar signal followed by more tests. In development the apparent slope of actual versus forecast direction in units of risk was 1.35 with the old weighting, 0.04 using only earlier signal counts, and −0.11 without weighting. The [correction](../quant/m5_revision.py) uses the horizons eligible at the decision and removes dependence on subsequent arrivals.
4. The account trades one simulated MES at $5 per ES point. The ordinary round trip includes $1.22 in modeled fees plus two ticks of slippage. The [exit replay](m5-exits.md) anchors a protective stop at the delayed entry with a distance based on earlier volatility. Profits can run until the 10- or 30-minute deadline. A stop is checked on each received observation. Entry waits at least six seconds and execution after a stop trigger normally waits at least three. Missing observations can hide the actual order of events.

## Selection and results

No candidate passed the [predefined checks](m5-plan.md) on 2021–23 development and 2024 validation. The [frozen record](m5-selection.json) retained the original combination for comparison. The corrected combination also made no entries in development or validation. A separate USD 30,000 account started in January 2025. Earlier versions had already studied the final dates. This is retrospective research.

| Period | Original combination | Closed trades |
| --- | ---: | ---: |
| 2021–23 development | −$691.37 | 371 |
| 2024 validation | −$2,269.48 | 184 |
| 2025 | −$758.96 | 243 |
| 2026 through December 11 | −$1,531.30 | 165 |
| **Combined final period** | **−$2,290.26** | **408** |

The original account ended at $27,709.74 with a 43.14% win rate and a 30-minute median hold. Trading occurred on 222 of 484 scheduled dates, averaging 0.84 fills per scheduled day or 1.84 per active day. The largest drawdown measured at closed trades was $2,970.24. The worst day lost $304.91. The $300 daily risk allowance constrains new entries and cannot guarantee a maximum loss. A version designed for more activity lost $3,409.94 on 627 trades.

| Execution conditions | Closed | Net |
| --- | ---: | ---: |
| Ordinary | 408 | −$2,290.26 |
| One more tick each way | 407 | −$3,241.54 |
| Double entry and stop delays | 407 | −$2,076.54 |
| Both changes | 407 | −$3,094.04 |

The stresses rerun the whole account, including risk limits. The ordinary daily average was −$4.73, with a whole-month bootstrap 95% interval of −$11.46 to +$2.15. Model 4 gained $612.45 under ordinary assumptions but failed its own cost stress. Model 5 trailed by $2,902.71. The paired daily difference interval was −$18.18 to +$4.27. The calendars and filters also changed. The comparison cannot isolate a specific model change.

## Two decisions to inspect

**A short that failed.** On January 2, 2025 at 09:35:45 Eastern the original model followed a break below the previous value-area high of 5,949.50. It expected about $5.43 gross. ES was 5,946 at confirmation. The simulated short entered six seconds later at 5,945.25. Its stop was 5,957.75. The simulated exit printed at 5,958.25 for a $65 gross loss or $68.72 after costs. [Replay the trade](../artifacts/model5/report.html#trade=2025-01-02/56145/30/-1&policy=stack).

**The strongest skipped signal.** On November 18, 2026 at 09:58:50 Eastern a 10-minute long after an upward break of the overnight low produced component estimates of $3.28, $0.70 and $4.82. The corrected mix gave the components only 4.49%, 8.40% and 15.72% weight. The unused weight shrinks the prediction toward zero. After a $0.057 common allowance the forecast was $0.906 gross, or about −$2.81 net. This maximum across all 30,894 final opportunities was below the $3.72 entry requirement. The price feed on that date lacked independent minute verification.

## Why it lost and what to measure next

The original combination followed 397 breakouts and faded 11 rejections. It took no retests. Its selected direction lost $552.50 and the common effect of the two exit paths lost $220.00 before $1,517.76 in costs. [Shorter holds and reversed positions](m5-fixed.md) still lost money after modeled costs on matched entries. The [separate study](m5-ablation.md) found no consistent improvement from adding previous probes, current interaction features, candles and volume or external context. All of those tests start at a known level reaction.

The main archive contains 45,774,763 ES observations on 1,668 of 1,733 scheduled dates in 2020–26. The usual gap is about three seconds. Minute bars from 2019 contribute earlier context. The detector found 107,537 confirmations, of which 95,589 passed the checks. These comprise 49,205 rejections, 35,634 breakouts and 10,750 retests. There were 188,756 eligible event and horizon pairs. Of the usable confirmations, 6,983 lacked an independent ES minute cross-check.

In a separate one-second sample covering 22 partial dates, only five original trades could be compared. They earned $248.90 using ES and $250.15 using matched MES marks. Those five trades establish very little. A [separate order book check](m5-book.md) found evidence of possible stale timestamps on one evening. No price or clock was shifted to improve results.

The next useful measurement is a fresh, timestamped record of ES trades and MES bid and ask quotes on identified contracts around **every** confirmed contact. Preserve the skipped contacts too. The [read-only recorder](m4-capture.md) can collect a sample with appropriate paper data permissions. Use it to test actual spreads, quote age, adverse movement just after entry and price changes during stop latency. Treat fresh data as a new evaluation period. Another search over the same historical years cannot establish forward performance.
