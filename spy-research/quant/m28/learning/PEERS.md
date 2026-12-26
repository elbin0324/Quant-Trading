# Lagged peer prices in the V29 forecast

V29 keeps the prior-year stopped-path forecast and adds a small, daily updated estimate of its directional error. Index futures can reflect different leadership within equities. This branch measures relative price movement. It has no order-book imbalance, breadth count, dealer inventory or transaction signing.

## Availability and timing

Archive files in `quant/data/m2/YYYY-MM-DD.npy` provide elapsed seconds since the preceding 18:00 Eastern and positive observations of ES, NQ, RTY and VIX where available. For clock `t` the SPY bar finishes at 09:30 plus `t+1` minutes. The freshest eligible futures sample is through the end of minute `t-1`, at least 61 seconds before the decision. A quote is missing if the last sample at that minute end is over nine seconds old, or no price change was observed in 90 seconds. These rules screen stale values. They cannot establish exact trade timestamps, sequence, exchange receipt or the absence of backfills.

The files lack explicit contract months. Exclude all futures marks from eight calendar days before each March, June, September or December third Friday through that Friday inclusive. The exclusion applies to the forecast, beta estimates and daily error update. The adjustment is then zero, leaving the SPY model available. Contract switches could occur outside the window. VIX remains a diagnostic only. Its since-first-minute feature is pinned to zero because no fresh opening anchor was available through 2024.

## Forecast

For NQ and RTY separately, use overlapping coverage with ES in the preceding 40 regular full sessions. Estimate return beta and residual scale from nonoverlapping five-minute log changes clipped at ±2%. Require at least 770 paired changes and nondegenerate variation. Compute the last 10 and 30 minutes and the change since 09:30:59, removing the corresponding ES move times that beta. Divide by the residual scale adjusted by elapsed square-root time and clip at three standard deviations. Missing evidence maps to zero.

Scale the six features by 0.02. Ridge regression predicts the residual in `(long − short)/2` in R after the original H90 directional forecast. The target uses the original outcomes clipped to ±4 R. Apply the coefficient fit **before** each day's observations. At session end decay accumulated moments by a 504-session half-life and add that day's average cross-products over eligible observations through 15:30. Use an identity penalty of 0.25. Add the predicted change times R to the long score and subtract it from the short score. The two long and short forecasts share an unchanged common component.

The account tests the higher gross USD/share forecast against the existing $75 position-risk cost estimate. A qualifying same-side vote five or ten minutes earlier is necessary for entry. A single contrary qualifying vote may exit an existing position, with the same full-minute embargo. Model and peer updates never depend on the simulated account or its fills.

## Reproducible development checks

Run from the repository root in the research environment. The input replay requires the private archive. It checks the locked forecasts and proposals against the saved account inputs.

```sh
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PREP="$PWD/data/m29"
python -m unittest quant.m28.learning.test_peers
python -m quant.m28.independent.v29_inputs "$PREP" data artifacts/model29 "$(mktemp -d)/input_check.json"
```

The original development audit also checked the 2021-to-2022 JSON restart against uninterrupted history through 2024, matched both proposal lists and reversal flags, and scored the first resumed date without labels. The snapshot contains only sufficient statistics and version fields. The packaged `quant.m29.forward` CLI adds calendar continuity checks for a [single-day replay](../../../docs/m29-forward.md).

The ETF control uses simultaneous SPY, QQQ and IWM minute closes from the public [pinned dataset](https://huggingface.co/datasets/valtermedeiros/ohlcv/tree/3224b4902ebc9444f8b4a1852ba2564251d1593a/1m/stocks). The source labels include pitrading and IEX. Only within-session returns are used because price adjustments may have occurred. Same-minute return correlations under the assumed Eastern convention were 0.985 for SPY across archives, 0.942 for SPY–ES, 0.935 for QQQ–NQ and 0.922 for IWM–RTY. Adjacent-minute correlations were under 0.06 in magnitude. This supports broad alignment but leaves publication delays and timestamp provenance uncertain.

## Results used during development

Each period starts with its own $30,000. Position and session risk are $150 and $300. All rows use the same confirmation and reversal rule. Stress adds one minute to market decisions and one more adverse cent per share on each fill. Values are cumulative simulated net USD, rounded to the nearest dollar.

| Inputs | 2015–21 | Stress | 2022–24 | Stress |
| --- | ---: | ---: | ---: | ---: |
| Base model | 11,031 | 8,707 | 3,640 | 3,522 |
| Futures, no roll exclusion | 7,359 | 6,371 | 8,824 | 6,909 |
| Futures, quarterly exclusion | 12,822 | 10,478 | 11,165 | 9,235 |
| Same exclusion, five-minute wait | 10,650 | 9,254 | 12,429 | 10,756 |
| Shift exclusion to first month of quarter | 7,940 | 5,580 | 4,588 | 3,256 |
| Shift exclusion to second month of quarter | 8,047 | 6,311 | 6,180 | 2,992 |
| ETFs only | 8,871 | 5,592 | 5,535 | 4,749 |
| ETFs before 2020, then unmasked futures | 6,490 | 4,013 | 7,980 | 4,938 |

The exact 78-row comparison is in `artifacts/model29/peers_audit.csv`. Peer history begins in 2020, reducing the effective development sample. Both periods influenced design. The quarterly exclusion was studied after discovering a favorable effect, and the 2022 result alone supplied $7,401 of $11,165 for the masked model in 2022–24. The 2023 masked result was a $322 loss. Multiple comparisons, source differences and changing exposure weaken causal attribution. Use the separate locked evaluation for any subsequent assessment.
