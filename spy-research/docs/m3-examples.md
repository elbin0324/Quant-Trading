# Two rejections with different outcomes

Both examples come from the rank-only diagnostic. The positive-forecast rule declined both. These are the first two rejection entries in that ledger with at least three measured prior visits, an average in the zone, and relative volume on the latest three test candles and the last complete minute. The choices illustrate behavior, not the effect of a feature on returns. All times are Eastern.

## May 12, 2021 · The stronger-looking test lost

[Replay the 04:34:13 signal](../artifacts/model3/report.html#trade=2021-05-12/38053/structure)

The engine watched **4,134.00–4,134.50** from above. The prior 60-minute low, 20-minute low, a local low and the 50-period five-minute EMA met at 4,134.25. The 200-period one-minute SMA sat at 4,134.00. The three low references shared one vote and the two averages shared one vote. The 60-minute low anchored the zone. A moving average alone at 4,134.75 had lower priority.

The previous 90 minutes contained three independent visits to this same price area. Volume uses each visit's own completed minute divided by the trailing median. Penetration starts at the near edge. The lower wick is a fraction of the candle range. A reclaim here means moving a quarter of the current typical range back above the near edge. A prior visit can be a failure.

| Touch ET | Relative volume | Lower wick | Penetration | Seconds inside | Time to reclaim | Close after two more minutes vs anchor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 03:12:49 | 1.11× | 13% | 2.75 | 57 | No reclaim | −2.50 |
| 04:18:10 | 1.80× | 33% | 0.00 | 0 | 12 seconds | +3.00 |
| 04:28:07 | 1.50× | 56% | 0.00 | 0 | 9 seconds | +2.50 |

Zero seconds means no observed elapsed time inside after contact. A gap between snapshots can hide a short stay. The current moving averages may have been elsewhere on earlier visits.

On the next approach ES pushed 1.50 points into the area from the near edge and spent 21 observed seconds inside. It recovered to 4,136.00. The prior completed minute had 1.63× typical volume. The partial minute was running at 1.66× pace. This qualified as a failed break and a rejection. The forecast was **−$5.04**.

The simulated long filled at 4,136.00 at 04:34:19. Price advanced 1.25 points in 24 seconds, one tick short of the 4,137.50 target. The wider plan eventually stopped at 4,132.50 for **−$21.22**. The quick plan would have timed out for **−$6.22**. The latest two reclaims had looked fast and convincing. After the actual entry, little space remained for the trade to pay.

## January 7, 2021 · The wider stop helped

[Replay the 07:13:12 signal](../artifacts/model3/report.html#trade=2021-01-07/47592/structure)

The prior week's high at 3,753.00 had priority over a local low and a nine-period five-minute EMA at 3,753.25. The 3,752.75–3,753.25 area had five earlier visits from both directions. On this approach price spent 85 seconds inside, penetrated 1.50 points and then recovered 2.25 points from its lowest observed price. Prior completed volume was only 0.52× typical. Partial activity was missing. The forecast was **−$4.67**.

The simulated long filled at 3,754.25. It moved two points against the position before reaching the target at 3,755.75. The structural plan made **$3.78**. A tighter stop would have lost **$12.47**.

The different outcomes illustrate why stop geometry should be tested on identical entries. See [all matched exits](m3-results.md#would-the-other-exit-plan-have-helped) and [the reaction forecast study](m3-reaction.md).
