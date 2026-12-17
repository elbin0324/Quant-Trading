# Model 3 • Does the test candle alone predict the next five minutes?

**Both simple rules lost money after a one-minute wait.** Across 1,805 full scheduled sessions from May 6, 2019 through July 31, 2026, a rejection averaged **−USD 3.83** and a close through the zone averaged **−USD 3.98** per completed trial. Both averages were slightly negative before trading costs. This check uses a fixed rule on ES minute bars. The main seconds model, its training and its portfolio decisions are separate.

| Signal | Completed trials | Gross USD | Costs USD | Net USD | Net per trial USD |
|---|---:|---:|---:|---:|---:|
| Rejection | 156,327 | −17,011.25 | 581,536.44 | −598,547.69 | −3.83 |
| Acceptance by one close | 36,442 | −9,403.75 | 135,564.24 | −144,967.99 | −3.98 |
| Combined | 192,769 | −26,415.00 | 717,100.68 | −743,515.68 | −3.86 |

The combined total reflects roughly 107 trials per scheduled session without a daily trade cap. Repeated visits can generate additional trials. Market conditions and visits on the same day are related. These counts cannot be treated as independent bets or as the turnover of the main strategy.

## Rule fixed before the replay

1. Use [annual ES minute bars](m3-volume.md) during full CMES and XNYS days on the [Model 2 calendar](../quant/m2_sim.py). Observe 18:00–16:15 and 16:30–17:00 Eastern. Start a fresh [level map](m3-levels.md) at each segment and after a missing minute. Warm up on 20 consecutive closed bars. This check uses intraday levels, including moving averages and minute-volume VWAP estimates. It excludes options and prior-day or prior-week levels.
2. **Choose the focus before the test candle opens.** Look on both sides of the most recent close. The nearest edge must be at least one tick and at most 1.5 trimmed average true ranges away. Take one zone with the highest strength of at least 3. Break ties by shorter distance to its near edge, then ascending source name and price. Freeze it for the next minute.
3. The next open must remain strictly outside the band on the prior close's side. Require the candle to reach the near edge. A close back outside on the original side is a rejection. A close strictly beyond the opposite edge is one-close acceptance. A close inside or on the band generates no signal. Go long for a close above the zone and short for a close below. A single close gives limited evidence of lasting acceptance.
4. For signal minute m, use the close of m + 1 for entry and the close of m + 6 for exit. For example, a 09:45–09:46 test can enter at 09:47 and exit at 09:52. Skip signals that cannot finish before or at a known segment boundary. Keep a single pending or open trial. The exit candle can supply the next map and the next candle can supply a new signal. Use no price barriers, discretionary exit, forecast threshold or daily quota.
5. Price the ES change at USD 5 per point for one simulated MES. Charge USD 3.72 per round trip, including one adverse tick each way. The 2,461,524 eligible bars generated 192,939 requests. Missing data cancelled 33 before entry and left 137 open trials unresolved. The table excludes both groups. Actual exposure on unresolved trades is unknown.

## Results by session year

| Year | Full days | Rejections | USD per rejection | Acceptances | USD per acceptance | Unresolved |
|---|---:|---:|---:|---:|---:|---:|
| 2019 from May 6 | 164 | 13,607 | −3.84 | 1,736 | −4.42 | 40 |
| 2020 | 251 | 22,034 | −4.06 | 5,523 | −4.49 | 8 |
| 2021 | 251 | 21,824 | −3.81 | 4,366 | −3.77 | 11 |
| 2022 | 250 | 21,903 | −3.69 | 6,573 | −4.42 | 1 |
| 2023 | 248 | 21,279 | −3.86 | 4,211 | −3.37 | 32 |
| 2024 | 249 | 21,215 | −3.76 | 4,351 | −3.83 | 35 |
| 2025 | 247 | 21,632 | −3.77 | 5,781 | −3.80 | 10 |
| 2026 through July 31 | 145 | 12,833 | −3.86 | 3,901 | −3.63 | 0 |

## Replication with a dated ES contract

The [second 2019 export](m3-sources.md) selects the most active eligible contract using the preceding observed session's volume. It ends December 30, one scheduled day before the annual series' 2019 endpoint. On the 163 common scheduled dates beginning May 6, the annual series averaged −USD 3.9059 on 15,273 completed trials. The dated contracts averaged −USD 3.9075 on 15,269. Both sources had seven cancellations and 39 unresolved trials.

There were 14,981 completed trials with the same date, minute, signal type and direction. Among those, 14,935 shared the same primary level name and price, and 14,926 shared the same net payoff. The exports can differ around contract rolls and could share upstream data. This comparison checks sensitivity to the input series. Neither source establishes second-by-second price order or a fill in MES.

## Reproduce

Build `data/m3bars` and `data/m3_2019` using the two guides above. From the repository root run the following with an unused output path.

```sh
python -m unittest tests.test_m3_levels tests.test_m3_minute
python -m tools.m3_minute --data data --out artifacts/m3minute.json
```

The [replay code](../tools/m3_minute.py) writes [full counts and annual totals](../artifacts/m3minute.json). Each input hash uses the eligible date in ASCII followed by that day's unmodified NumPy matrix bytes in C order, concatenated chronologically over observed dates.
