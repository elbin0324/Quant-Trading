# V25 · Protect the position through the closing interval

The [closing-pressure hypothesis](m25-plan.md) concerns the move remaining until the cash close. An early profit target changes the time spent exposed to that move. V25's primary exit uses a fixed protective stop with no upside ceiling. A separate trailing account keeps the [earlier ratchet](m21-paths.md) and profit target.

## Price clocks

Each eligible date contributes one decision on the first recorded price from 15:29:40 through 15:29:49 ET. Both long and short are priced at each delay, including dates when either directional rule has a zero sign. A zero sign produces no position for that rule. The unconditional long control can still trade.

[The conversion](../quant/m25_paths.py) uses [recorded price changes](../artifacts/model25/traces.json.gz) and the [original alternatives](../artifacts/model25/paths.csv.gz). It preserves the actual delayed entry, the early sale alternative and the trailing alternative. In the [timed panel](../artifacts/model25/timed.csv.gz), the fields beginning with `static_` now describe a position with just two possible instructions on an uninterrupted path.

* Sell on the first observation at least R ticks adverse to the actual fill, waiting the full six or twelve seconds for order arrival. An earlier favorable move, even beyond +2R or +3R, leaves this stop unchanged.
* Exit on a clock fixed at 1,800 seconds from the decision. This order takes priority over any stop instruction due at or after that time. A late barrier observation remains recorded for audit.

For either instruction, settle at the first usable observed price at or after its due time. The existing [interruption convention](m21-paths.md#interruption-convention) remains in force for both committed entries and open positions. An unpriced commitment stays unknown. A gap after an already settled stop cannot undo that exit.

## Interpreting the endpoint

The `endpoint_s` and `endpoint` columns retain the first observed second and quarter-point tick price at or after the scheduled horizon only if the entire interval from decision through that mark is continuous. These fields agree across both directions and delays. The ten-second limit between samples implies that an uninterrupted endpoint occurs between 15:59:40 and 15:59:58. This is a sampled closing-window price, with no assumption of participation in a closing auction.

The raw signal study measures the change from the decision to this endpoint. The delayed unprotected change begins at the actual entry. The funded result additionally reflects any earlier protective exit, its execution delay, per-contract costs and funding constraints. When an interruption prevents measuring the endpoint, an earlier settled trade or a conditional gap liquidation can still have a recorded outcome.

**May 4, 2026 illustrates the distinction.** The sampled price reached the staleness limit at 15:58:59 ET. Emergency sales were due at 15:59:05 and 15:59:11 under the two latency assumptions. The first changed price did not appear until 16:30:50. Both primary positions use that later mark under the interruption convention, with net losses of $9.97 and $13.72 respectively. Both pure endpoints remain missing. The source cannot establish the price at which a real order would have filled.

[Execution tests](../tests/test_m25_paths.py) check both signs, zero-signal observations, an earlier target followed by reversal, deadline ties, the latest continuous sale before 16:00, late interruptions and unresolved exposures.
