# Model 8 · What changes if we risk more?

**Keep the one-MES limit for research and leave trading disabled.** Widening Model 8’s stop by 50% reduced its recent loss by $1,140.83. It still lost $2,232.80, with a $3,946.77 drawdown. Doubling size at the original stop increased the loss to $5,683.32. No profile met the [Model 8 requirements](m8-plan.md).

The [Model 7 comparison](../artifacts/model8/risk.json) covers 48 historical accounts. **After seeing Model 8’s primary result**, we applied exactly the same four profiles to its reaction forecasts in [24 additional accounts](../artifacts/model8/current-risk.json). That follow-up sits outside the original Model 8 evaluation. Neither test revised the forecasts.

## How much did wider stops help Model 8?

On the original 754 entries from January 2025 through December 11, 2026, the wider stop improved 90 outcomes by a combined $7,611.25. Of those, 35 went from losses to wins. Another 179 trades got worse by a combined $6,651.25. That left a **$960.00** improvement on the same entries.

When we accounted for time in the market and available budget, the strategy skipped 22 original entries and added eight others. That was worth another **$180.83**. The paired 95% interval for the total daily improvement was −$1.97 to +$7.23. There is too much uncertainty to count on that improvement.

The wider one-contract account lost $761.25 in 2025 and $1,471.55 in 2026. It traded on 81.4% and 78.1% of scheduled sessions respectively. Its worst trade increased from a $129.97 loss to a $173.72 loss, and the worst day finished $301.19 down. Taking both risks together cost 32 active days.

## What drove the apparent gain in Model 7?

Wider stops reduced net earnings on the same recent entries for both Model 7 forecasts. Doubling size improved the adaptive refit’s recent net to $4,973.44, but it traded on only 321 of 484 scheduled days, lost $5,624.04 in 2024 and crossed the $300 session loss budget three times in 2025–26.

Taking two contracts on all 531 recent adaptive entries would have doubled $1,885.93 to $3,771.86. The session budget changed which offers the account could accept. It dropped 64 entries that would have lost $1,191.16 at double size and took seven new entries worth $10.42. That accounts for the remaining **$1,201.58**. Selecting fewer trades after losses happened to help in this period. In 2021–23 the same change in access cost $743.48.

Two dates, November 5, 2026 and October 10, 2025, earned $3,892.74 at double size. Excluding them leaves $1,080.70 ordinary and **−$792.04 stressed**. Excluding each adaptive account’s two best dates leaves the following totals, with all other orders fixed.

| Adaptive refit | Ordinary | Stressed |
| --- | ---: | ---: |
| Base | −$60.44 | −$1,431.72 |
| Wide | −$86.99 | −$1,583.30 |
| Double | +$1,080.70 | −$792.04 |
| Wide and double | +$203.04 | −$2,582.74 |

## How much did each account earn?

All figures below are net USD. Each cell lists ordinary and stressed results in that order. Stress doubles the entry and barrier delays and increases round-trip cost from $3.72 to $6.22 **per contract**. It leaves the signal screen unchanged.

| Forecast and profile | 2021–23 | 2024 | 2025–26 |
| --- | ---: | ---: | ---: |
| Model 8 · Base | −2,943.29 / −6,619.63 | −2,094.75 / −2,786.00 | −3,373.63 / −3,864.85 |
| Model 8 · Wide | −2,473.80 / −5,322.55 | −2,197.58 / −2,877.61* | −2,232.80 / −2,630.33 |
| Model 8 · Double | −4,663.84 / −10,042.78 | −4,801.30 / −5,216.84 | −5,683.32 / −6,743.56 |
| Model 8 · Wide and double | −5,048.66 / −10,125.90 | −2,509.42 / −5,267.52* | −3,914.74 / −5,700.76 |
| Original · Base | −3,427.01 / −6,714.57 | +202.51 / −691.24 | −3,626.68 / −4,901.65 |
| Original · Wide | −2,993.71 / −5,855.02 | +809.86 / −317.67* | −3,871.15 / −4,763.77 |
| Original · Double | −6,207.28 / −10,105.76 | −666.72 / −2,052.08 | −6,553.24 / −8,900.86 |
| Original · Wide and double | −6,402.10 / −10,027.18 | −246.62 / −3,124.36* | −3,818.46 / −4,549.42 |
| Adaptive · Base | −1,477.29 / −4,693.54 | −3,246.63 / −4,060.38 | +1,885.93 / +542.15 |
| Adaptive · Wide | −2,755.06 / −5,951.28 | −3,611.66 / −4,637.91 | +1,859.38 / +390.57 |
| Adaptive · Double | −3,698.06 / −10,011.50 | −5,624.04 / −6,464.28 | +4,973.44 / +3,155.70 |
| Adaptive · Wide and double | −10,019.52 / −10,031.24 | −5,443.40 / −5,763.58 | +4,095.78 / +1,365.00 |

\* Both amounts in each marked cell omit one unresolved January 19, 2024 trade. The source tape ended at 15:23:58 Eastern before the wider-stop trade could close. The eight affected accounts locked that session and carried forward realized cash. All other orders resolved. In 2021–23 all six two-contract stress accounts and the ordinary adaptive wide-and-double account fell below the $20,000 suspension threshold.

## What did the risk buy?

Recent ordinary results include all 484 scheduled days. The risk column is cents of net for each dollar of summed planned loss on completed trades, including costs. Drawdowns in USD are measured first at closed trades and then across all observed marks while holding trades, reserving the round trip at entry. Breaches count sessions ending below −$300.

| Forecast and profile | Trades | Per day | Active days | Net ¢ per $1 risk | Closed / marked drawdown | Breaches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model 8 · Base | 754 | 1.56 | 386 (79.8%) | −5.24 | 4,227.69 / 4,327.24 | 0 |
| Model 8 · Wide | 740 | 1.53 | 386 (79.8%) | −2.39 | 3,946.77 / 3,979.24 | 1 |
| Model 8 · Double | 653 | 1.35 | 386 (79.8%) | −5.21 | 6,701.84 / 6,946.84 | 1 |
| Model 8 · Wide and double | 546 | 1.13 | 354 (73.1%) | −3.07 | 6,255.82 / 6,468.32 | 1 |
| Original · Base | 819 | 1.69 | 386 (79.8%) | −5.39 | 3,874.27 / 3,974.54 | 0 |
| Original · Wide | 795 | 1.64 | 386 (79.8%) | −4.04 | 4,256.13 / 4,286.16 | 0 |
| Original · Double | 696 | 1.44 | 386 (79.8%) | −5.93 | 7,048.42 / 7,188.48 | 1 |
| Original · Wide and double | 609 | 1.26 | 363 (75.0%) | −2.82 | 5,143.34 / 5,203.40 | 4 |
| Adaptive · Base | 531 | 1.10 | 321 (66.3%) | +4.12 | 1,540.26 / 1,652.76 | 0 |
| Adaptive · Wide | 521 | 1.08 | 321 (66.3%) | +2.82 | 3,268.08 / 3,411.83 | 1 |
| Adaptive · Double | 474 | 0.98 | 321 (66.3%) | +6.18 | 2,708.52 / 2,923.44 | 3 |
| Adaptive · Wide and double | 388 | 0.80 | 272 (56.2%) | +4.68 | 4,236.46 / 4,626.40 | 4 |

The adaptive refit with wider stops had fewer losses beyond its own plan, 70 versus 117. Its worst trade more than doubled from −$131.22 to −$272.47. With two contracts and wider stops, seven days crossed the budget at observed marks and four finished below it.

**One jump illustrates the exposure.** On March 26, 2026 at 15:55:14 Eastern, the adaptive wide-and-double simulation sold two MES at an ES mark of 6,523.25. The stop was 6,545.50 and planned risk including fees was $229.94. From 16:11:49 to 16:11:52 the mark jumped from 6,538.25 to 6,577.00. The interruption rule closed at the latter mark, a **$544.94 loss**. We cannot observe which MES prices were executable between those snapshots.

## Wider stops at identical entries

For the original Model 7 forecast, wider stops improved 93 of 819 outcomes, worsened 199 and left the rest unchanged. For the adaptive refit, 62 improved and 142 worsened. Recoveries after individual stops do not by themselves tell us whether to stay in the market.

The first three numeric columns show changes in total USD relative to each forecast’s base account in 2025–26. The last column gives a 95% interval in **USD per scheduled day** from 5,000 paired resamples of whole calendar months. Every interval includes zero.

| Change from base | Same entries | Different entries | Total | Daily change interval |
| --- | ---: | ---: | ---: | ---: |
| Model 8 · Wide | +960.00 | +180.83 | +1,140.83 | −1.97 to +7.23 |
| Model 8 · Double | −3,373.63 | +1,063.94 | −2,309.69 | −13.44 to +4.17 |
| Model 8 · Wide and double | −1,453.63 | +912.52 | −541.11 | −12.39 to +9.29 |
| Original · Wide | −170.00 | −74.47 | −244.47 | −4.91 to +3.77 |
| Original · Double | −3,626.68 | +700.12 | −2,926.56 | −16.24 to +4.19 |
| Original · Wide and double | −3,966.68 | +3,774.90 | −191.78 | −10.81 to +10.07 |
| Adaptive · Wide | −671.25 | +644.70 | −26.55 | −5.63 to +5.67 |
| Adaptive · Double | +1,885.93 | +1,201.58 | +3,087.51 | −2.91 to +16.24 |
| Adaptive · Wide and double | +543.43 | +1,666.42 | +2,209.85 | −10.80 to +20.64 |

## Test fixed before the Model 7 risk replay

This is a historical sensitivity check of [Model 7](m7-results.md). Its results were already known. We will report all four profiles for the original linear forecast and the exploratory adaptive refit. Keep the forecasts, directions, selection thresholds, profit targets and clocks fixed. Make no new fit or choice from these comparisons.

| Profile | MES | Stop distance | Planned position cap |
| --- | ---: | ---: | ---: |
| Base | 1 | Existing | $120 |
| Wide | 1 | 1.5× | $180 |
| Double | 2 | Existing | $240 |
| Wide and double | 2 | 1.5× | $360 |

Round a wider stop out to the next quarter point. The original setup and Model 8 both use a 6–20 point stop, an equal target and a 90-minute clock. The adaptive refit uses a rounded half-width stop and target with ten minutes for rejection and sweep, and the original stop with 90 minutes and no target for break and retest. On fast trades apply the multiplier to the already rounded half width.

The position cap scales in proportion to size and width. Keep the same session constraint of $300 plus realized session net. Check the smaller cap against the cost of the stop and round trip on all contracts before entry. Suspend new orders below $20,000 in realized equity. Restart each account at $30,000 for 2021–23, 2024 and 2025 through December 11, 2026. A delayed exit can exceed planned loss. This is a simulation with no broker connection.

Include idle scheduled sessions. Compare coverage, drawdown, realized loss overruns, net per dollar of planned risk, net excluding each account’s two best days and paired daily net. Separately apply the altered exits and quantity to every base entry, even when those entries would overlap or exceed budget. That diagnostic measures the direct payoff change. Subtract it from the total change to measure the effect of the account taking different trades.

## Audit and reproduce

The [replay](../tools/m8_risk.py) checked all 96,865 Model 7 offers against the original and adaptive forecasts. There were 12,894 and 7,482 qualifying signals respectively, before accounting for availability. Model 8 had 95,535 offers and 10,358 qualifying signals. The replay priced both stops in the direction chosen by the forecast, with the first eligible mark at least six seconds after the signal and at least three after a barrier trigger. Each account used one position, one fill per window, a five-minute cooldown and a fresh contact. The two-contract model assumes both fill together with no extra price impact. Irregular ES snapshots are a proxy for MES and miss intrabar extremes.

All 18 base accounts matched the published order identities, risk, timing, exit prices and cash to the cent. The aggregate files include annual counts, paired intervals and skipped offers by profile. The fields `risk_skips` and `risk_skip_days` count otherwise available offers and distinct dates blocked by the loss budget. Multiple offers may occur on the same day. A session can have a skipped offer and still trade.

Run the synthetic tests from the project root. Replaying the studies also requires the corresponding published files in [artifacts/model7](m7-run.md#files-in-artifactsmodel7) or `artifacts/model8` and the same private `data/m2` session tapes.

```sh
python -m unittest discover -s tests -p 'test_m8_risk.py'
python -m tools.m8_risk --output artifacts/model8/risk.json
python -m tools.m8_risk --model8 artifacts/model8 --output artifacts/model8/current-risk.json
```
