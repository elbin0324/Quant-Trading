# V20 · How could we distinguish a retest from the original swing?

**Synthetic demonstration only.** The [level tracker](../quant/m20_levels.py) keeps two invented ES resistance levels alive after their first visits. It records no orders, forecasts, gains or losses. It runs separately from the [unchanged first-return experiment](m20-journal.md).

A high can appear in its own history as a previous response. Counting that response as an earlier successful test would confuse the formation of the level with new evidence about its behavior. The demonstration starts every count at zero **after** the first confirming retreat.

## Walk through the two levels

The examples use integer quarter-point ticks and ending seconds from the prior 18:00 Eastern. Level A has a pivot at 24,000 ticks and becomes known at second 102. B has a pivot at 24,002 and becomes known at 104. Both have a two-tick band and require six ticks of separation. The two zones overlap.

| First observed band visit | Departure | Result | Reported contracts |
|---|---|---|---:|
| 103, A only | 104 | Price briefly rises two ticks above A, then rejects it. B is still forming. | 30 |
| 105, A and B | 106 | Ten prints include a narrow back-and-forth move before price retreats. | 21 |
| 107, A and B | 108 | The approach ends above both levels. | 90 |
| 109, A and B | 110 | A return from above holds on the far side of both levels. | 38 |
| 111, A and B | Unobserved | A expires that second. B loses observation at 112. Both episodes remain unresolved. | 6 |

The two records at 105 describe **the same transactions**. They do not provide 42 contracts or two independent tests. `concurrent_ids` links simultaneous arrivals without assigning a preferred price or a trade. The larger reported size on the invented break is illustrative. It provides no evidence that volume predicts a future response.

## Rules of the demonstration

1. Supply each synthetic level with its own session date, stable ID, direction, origin, pivot, confirmation, height, band and last eligible second. The tracker checks those references against observed second closes, including the first sufficient retreat. Earlier intra-second prints leave that closing geometry unchanged. Conflicting prices tied at the final receipt of a formation interval make its close ambiguous and invalidate the seed. This exercise takes the widths as inputs. It does not fit a detector.
2. Begin strictly after confirmation. The confirming retreat establishes the original approach side. Require an actual ES print inside the inclusive band to begin a visit. An observed jump completely across the band is recorded separately. Price must reach at least half the height, rounded up to a tick, before another visit can start. Oscillation inside the zone remains one episode.
3. From the original side, leaving by the same side records `rejection` and leaving by the opposite side records `break`. After an observed break, a return that leaves on the far side records `hold`. A return through to the original side records `failed_break`. A jump across the band clears the observed break history. Subsequent reactions from the far side receive `far_rejection` or `far_cross` until another observed break. The same rules apply in reverse to a low.
4. Inspect actual ES prints in receipt order. Separate receipts can resolve and start visits within one second. A tied group with different prices makes the chain ambiguous because the visit order, extreme or reported volume could depend on file ordering. Stop there. Equal-price ties contribute the entire batch's size. A stale packet, an unverified empty interval or a scheduled pause ends observation. The final eligible second is inclusive. An unfinished episode becomes `unresolved` at any terminal condition. Before that condition a prefix can still show `pending`.
5. The synthetic-only `verified_quiet` input illustrates a healthy interval without transactions. It advances time and expiry without adding prices or volume. Such a declaration would require independent evidence of stream health and completeness. The existing recorder cannot establish it from silence or activity on another contract.

Each episode contains its arrival and departure clocks, approach and departure signs, number of previously completed episodes, an OHLC candle, wick sizes, volume and printed excursions relative to the pivot. `arrival_us` and `departure_us` are offsets within their respective receipt intervals. The candle includes both arrival and departure batches. Its final shape, reaction and volume become available only at the end. Earlier records cannot use those fields as predictors of the same episode.

The example assumes observable receipt order across distinct batches. It has no exchange sequence, guaranteed decision availability or fill evidence. Any predictive test would need a preregistered future window, explicit level creation and replacement, sufficient distinct episodes and dates, independently verified clock coverage and an untouched comparison after execution costs.

Run the demonstration and its [synthetic checks](../tests/test_m20_levels.py) with the standard library.

```sh
python -S -c 'import json; from quant.m20_levels import example; print(json.dumps(example(), indent=2))'
python -S -m unittest tests.test_m20_levels
```
