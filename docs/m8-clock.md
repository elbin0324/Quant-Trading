# Model 8 · Were the losses concentrated at a particular time?

This is an exploratory follow-up. We saw that trades triggered in the last of the three original windows lost money in every evaluation year. We also saw a poor recent result on entries with a forecast of $1 net or less. We will keep these as separate views of the same account. They overlap. Report the original three windows, the $0–1, $1–3 and over $3 score ranges, and whether the market had a separate price check. No optimization.

Test just one change in a full account. Skip the last window, starting at 12:30 Eastern. Use every earlier trigger that passes the original rules, the same forecasts, thresholds and chronological order constraints. Report all periods and all four standard execution scenarios. Include every scheduled date in participation. Check whether the resulting trades match the first two windows on the original ledger. No historical result from this exercise can qualify the rule for use.

## Results

Because the account allows at most one trade per window, removing the final window cannot open another slot that day. It could still affect later days if cash fell below the suspension threshold. The [replay](../tools/m8_clock.py) found identical earlier trade identities, sides, entry and exit times and results under all twelve period and execution combinations.

| Standard execution, USD | 18:00–09:30 | 09:30–12:30 | 12:30 onward |
| --- | ---: | ---: | ---: |
| 2021 | −427.79 | −982.58 | −632.58 |
| 2022 | −1,201.60 | −371.12 | −403.44 |
| 2023 | +51.53 | +1,156.58 | −132.29 |
| 2024 | −628.58 | −1,006.27 | −459.90 |
| 2025 | +181.39 | −9.07 | −1,253.42 |
| 2026 through Dec 11 | +213.12 | −236.75 | −2,268.90 |

Times are Eastern, assigned at decision. In the recent period 220 of 256 afternoon trades went long. The 220 lost $2,957.15. The other 36 lost $565.17. The forecast anticipated +$252.54 net across all 256. Actual gross was −$2,570.00 and net was −$3,522.32. In both earlier periods gross was positive in this window but insufficient to cover costs.

| Skipping afternoon entries | Trades | Active days | Net | Higher costs | Doubled delays | Both | Net excluding two best days |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021–23 | 834 | 75.0% | −$1,774.98 | −$3,859.98 | −$2,282.48 | −$4,367.48 | −$2,162.60 |
| 2024 | 255 | 71.9% | −$1,634.85 | −$2,272.35 | −$1,402.35 | −$2,039.85 | −$1,982.47 |
| 2025–26 | 498 | 72.1% | +$148.69 | −$1,096.31 | +$792.44 | −$452.56 | −$251.43 |

This cut reduced losses in every period. It left **$0.30 per completed trade** recently. Removing just the best day flips the sign. The recent 95% interval for mean daily net ran from −$6.06 to +$7.14. Model selection, calendar effects and data availability could all affect this pattern. The result gives no evidence that the earlier windows are reliably profitable.

## Were small forecasts the problem?

Of 754 recent trades, 399 had a forecast of at most $1 net. They lost $3,026.78 including $1,484.28 in costs. The same group made $78.97 in development. The 61 recent forecasts above $3 made $158.08 but lost money as a group in both earlier periods. These are fixed-fill comparisons. A minimum forecast rule could accept later orders and produce different results.

The independent price comparison was available on 628 recent fills, which lost $3,131.16. The other 126 lost $242.47. The [quality screen](m5-quality.md) still checked those 126 for local price and clock problems. Removing them cannot explain away the loss. With the original panels, run `python -m tools.m8_clock` to reproduce [the tables](../artifacts/model8/clock.json).
