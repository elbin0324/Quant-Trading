# V20 · What can happen between sampled quotes?

The [execution audit](../quant/m20_execution.py) checks the [V19 boundary simulation](m19-fill.md) against individual MES receipts. It preserves each commitment, trigger, price and cash result. The audit asks two separate questions. Did a liquidation quote touch a barrier during exposure before that touch appeared in the sampled record? How different was the first displayed price received after each scheduled arrival?

## Reading one order

The `execution.orders` list includes a submitted order once per delay. `event` is the zero-based index into `baseline.events` and `arms` identifies the participating books. The two delays can produce different trades. Do not count a shared order twice or pool the two delays as independent evidence.

Each reference in `samples` identifies the last fresh quote for the decision, entry, trigger or settlement boundary. The audit independently checks the entry and exit sides, stress adjustment, first sampled trigger, deadline priority and worst sampled liquidation loss. It rejects an inconsistent path. Money and budget reconciliation appear separately in the [economic checks](m20-economics.md).

| Field | Meaning |
|---|---|
| `index` | Zero-based packet position in that day's ordered completed intervals, including ES and stale packets. |
| `s`, `us` | Whole-second ending boundary and microseconds from the start of that interval. |
| `receipt_us` | Microseconds from the prior 18:00 Eastern. A receipt exactly at boundary s enters interval s + 1. |
| `age` | Ending boundary minus the whole-second broker stamp. Zero through two seconds qualifies. |
| `boundary_age_us` | Time from receipt to the interval's ending boundary. Batch decoding and validation may finish later. |
| `bid`, `ask`, `bid_size`, `ask_size` | Original displayed sides in quarter-point ticks and sizes in contracts, before any synthetic adjustment. |

Receipt time indicates when data reached the subscriber. It cannot establish exchange order, queue position, when a batch finished processing or which price a broker could execute.

## Stops and targets on the receipt clock

Start with the first fresh MES packet at or after the simulated entry time. Scan **every fresh MES packet strictly before the simulated exit**, including the delay after a trigger. End earlier on an unpriced exposure, at the start of the first missing interval. Use the bid for a long and the ask for a short. `packet_touch` records the first observed stop or target. `worst_liquidation` records the least favorable quote within that same interval. Further price changes cannot change the original order.

* `same` identifies the same trigger packet. `earlier` and `later` compare receipts of the first packet touch and the sampled trigger quote. `tied` means distinct rows with identical receipt time. File order determines the recorded sequence within a tie.
* `packet_only`, `sample_only` and `none` describe a priced interval with one or both triggers absent. A sampled trigger at arrival uses a packet already received before entry. `prearrival_trigger` flags that case.
* `changed_barrier` indicates that the first packet touch and sampled trigger selected different barriers. `vanished_by_close` indicates that the final quote in the first touch interval no longer met that barrier. `opposing_touch_tie` flags both stop and target touches at the first touch receipt time. The recording alone cannot establish exchange order within such a tie.
* `unknown` marks an unpriced order. If both trigger packets are already observed the audit can still compare those receipts. Otherwise `comparison` stays unknown. The observed prefix cannot certify a full path.

## Holding the order clocks fixed

For scheduled arrival at second t, `first_after` takes the **first fresh** quote received from t inclusive to t + 1 exclusive. Use the first eligible row of a tied batch. There is no search into later intervals. The two `wire_before_arrival` flags report whether the broker stamp is strictly earlier than that leg's scheduled arrival. A false flag cannot resolve ordering within a whole second. A null flag means no comparison was made for that leg.

Entry cost in ticks is the approach direction times the change from the sampled entry side to the subsequent entry side. Exit cost is the direction times the change from the subsequent liquidation side back to its sampled value. Their sum, `adverse_ticks`, is positive when subsequent quotes are worse. Stress adjustments and commission cancel in this difference. An unchanged delay or exit trigger could be unrealistic under a different execution convention, so no revised profit or loss is booked.

If fresh quotes with the first receipt timestamp disagree on the relevant side, `entry_price_tie` or `exit_price_tie` flags the conflict. `adverse_ticks_range` reports the minimum and maximum combined difference using all fresh quotes tied at those two timestamps. In a [synthetic test](../tests/test_m20_execution.py), the first rows suggest a seven-tick cost while other rows with identical receipt times imply a three-tick improvement. This range describes the recorded quotes only. The summary counts better and worse pairs using the first eligible row in file order.

For example, an artificial market with a buy ask of 6,006.25 before arrival and 6,007.25 one microsecond afterward differs by four ticks. The after-arrival receipt can also have an earlier broker stamp. Neither observation proves the exchange would have filled an order there.

The audit withholds the comparison across any missing MES interval after the decision through settlement, even during the entry delay. A gap in transit alone leaves V19's commitment intact. `first_gap` identifies the first interruption. `missing_s` marks the specific missing quote that made a committed position unpriceable. Missing evidence may mean stale packets only, absence on an unverified stream or the end of a recording segment. Missing only the subsequent exit quote leaves the original settlement intact and the paired tick difference unknown.

Run `python -S -m unittest tests.test_m20_execution` for [invented long and short scenarios](../tests/test_m20_execution.py). These checks exercise the accounting and packet clocks. They provide no evidence of trading performance.
