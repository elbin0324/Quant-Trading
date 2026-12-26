# V20 · Which batches can enter a capture?

The [read-only recorder](../quant/m4_capture.py) still requires the [local paper safeguards](m4-capture.md), matched CME contracts and `ib_async==3.1.0`. Its default ES Last and MES BidAsk CSV format is unchanged. The same guard applies to `--both-books`, which lacks the ES trades needed for the [V19 observation clock](m19-stream.md).

## Why check individual messages?

One TCP batch can contain multiple status changes. In the pinned adapter, the ticker visible to a batch listener shows the final market data type and halt status. During offline tests, a halt followed by a resumption or a freeze followed by live status allowed an intervening quote into the previous recorder. The decoder also counted a malformed message and continued with the other ticks. In all three synthetic cases, five of five observation boundaries still appeared paired. Their frequency on a real feed is unknown.

The recorder now installs status checks on its own wrapper before connecting. It retains the first failure, discards the **entire affected batch** from both symbols and stops. A subsequent live message cannot clear the failure. Previously flushed batches stay in the file.

| Input | Recorder behavior |
|---|---|
| Waiting for live status 1 on both instruments | Skip ticks before the second confirmation, including earlier ticks in that same batch. Preserve later ticks and their order within each symbol. |
| Any explicit frozen, delayed, unknown or empty market data type | Stop, even if the final ticker shows live. |
| A general or volatility halt on either instrument | Stop, even if a resumption arrives before publication. |
| A reported unavailable or invalid halt code, or a delayed halt field | Stop as unverified. An absent halt message alone cannot establish whether trading is open. |
| A nonzero `decodeFailures` or `unknownMessages` counter | Stop even if no ticker changed. An unsupported message on this dedicated connection may be unrelated to price data. The guard cannot establish that safely. |
| Missing decoder, counters or required callbacks | Refuse capture. |

The decoder counters are checked at startup, after each decoded batch and before writing ticks. This depends on the pinned adapter's dispatch order. Keep the existing 30-second timeout on each required stream and all clock, contract, market and size checks. No reconnect or trading action follows a failure.

The recorder and [V20 reader](m20-calendar.md) share the same allowable price range of 1,000 to 100,000 index points inclusive, in quarter-point increments. This prevents a manually edited one-tick bid from becoming a zero-price stressed liquidation in the replay.

## Handling an interruption

For an authorized paper recording, keep the CLI's standard error in a separate, new private log for each CSV. The CLI suppresses raw adapter logs and reports a short reason on a guard failure. Preserve the exit status and record the stop time separately. A failed capture can leave a header alone or a partial final second. Investigate the interruption and use a new filename for any restart. Keep the original segments separate.

CSV rows carry no authenticated status history. Old captures cannot be certified retroactively. Even a clean run cannot prove that every exchange event reached the decoder, distinguish an unchanged market from missing updates, or establish a fill. The final receipt interval in each segment remains incomplete. One-second replay requires fresh observations on its own clock. A successful recorder check or broad quote-coverage percentage cannot establish that every simulated exposure was observable.

## Was a receipt available to the decision?

The adapter stamps a batch before decoding begins. The [contact journal](../quant/m20_journal.py) reports `decision_slack_us`, the time between the later of the two selected receipts and the decision boundary. It does not observe when decoding and validation finished.

In a synthetic long example, the recovery threshold is 24,022 ticks. A bid of 24,021 fails confirmation and a bid of 24,022 passes. Each book is one tick wide and leaves six or five ticks to the pivot. The second batch arrives 100 microseconds before the decision, with its ES and MES timestamps tied. With a hypothetical 50-microsecond processing delay it is available. With 150 microseconds only the first book is available. Confirmation reverses while the control stays ready. This also holds for reversed quote order and reflected short prices. All 2,200 recorded seconds in each example have paired receipts. The two delays illustrate uncertainty and do not estimate real latency.

A prospective timing check would need the actual batch release and decision timestamps, with synchronized clocks and the identifiers of consumed batches. Compare the contemporaneous decisions with a replay limited to batches validated before each decision. An unexplained disagreement means the receipt clock cannot reproduce that decision reliably.

## Offline verification

With the optional IBKR dependency installed, run the following from the project root.

```sh
python -m unittest tests.test_m4_capture tests.test_m20_guard
```

The [guard tests](../tests/test_m20_guard.py) pass invented protobuf messages through the pinned decoder, wrapper and CSV recorder. They replace outbound requests and assert zero connection attempts. They cover both symbols, reverted statuses, malformed and unknown frames with and without ticks, split startup, repeated observations and the two-book mode. The timing example also requires the optional research dependencies. These checks do not verify connectivity, data rights or economic performance.
