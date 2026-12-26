# SPY exit prices from one-minute bars

Each decision gets a separate hypothetical outcome for every direction and [exit rule](v1-protocol.md#compare-the-exit-along-with-the-side). These outcomes may overlap. Their gross price changes supply the training labels. The simulator selects at most one position at a time using the expected value after costs and charges trading costs once on each realized trade.

## Clock and order of events

Minute zero starts at 09:30 New York time. At cutoff `t`, only bars through `t - 1` are available. Fix the side, stop distance, target distance and holding period then. Wait one complete minute and enter at the open of `e = t + 1`. The delay check uses `e = t + 2`. A move during the wait cannot cancel the decision. Each distance is a whole number of cents measured from the actual reference open, preserving sub-cent precision. For a long, place the stop below entry and the target above. Reverse these directions for a short.

Apply the following sequence from the entry minute onward. The first exit ends the trade.

1. Check the open. If the price has reached or crossed the stop, take the open, including the full gap. If it has moved at least one cent through the target, take the target price, with no improvement for a larger move.
2. At the scheduled exit minute `e + horizon`, take the open if neither opening rule fired. An open less than a cent through the target still counts as a timed exit and receives at most the target price in the favorable direction. Ignore that minute's later prices. A time-only action disables both barriers.
3. On earlier bars, including the entry bar, check the range. A stop touch triggers at the stop price. A target requires at least one cent of penetration and fills at the target. If both qualify and the open resolved neither, record a stop and flag the ambiguous bar. Only the target-first diagnostic substitutes the target.

For example, a 10:05 decision with a three-minute hold enters at 10:06 and expires at the 10:09 open. Suppose a long enters at USD 100.00 with a five-cent stop and a ten-cent target. A low of 99.95 and high of 100.10 trigger only the stop. A high of 100.11 makes the bar ambiguous if its open lies between the triggers. An open of 99.80 on a later bar while still exposed would exit at 99.80 even if the high then reached 100.11.

## Reading the labels

[`mark_exits`](../quant/v1_exits.py) takes one uninterrupted OHLCV session prefix from [the SPY reader](../quant/sp_setup.py). Supply `t[:, None]` for a column of decision minutes, a vector of sides (+1 long or −1 short), and compatible arrays of distances and horizons. Use `np.inf` to disable a barrier. Each result has the broadcast shape of the inputs.

| Field | Meaning |
| --- | --- |
| `entry_px`, `exit_px` | Reference prices in dollars per share, before fees and price friction |
| `entry_at`, `exit_at` | Index of the actual entry or exit candle |
| `reason` | 0 missing, 1 stop, 2 target, 3 time |
| `intrabar` | The range triggered the exit. The result is known by minute end, but the exact instant remains unknown. |
| `both`, `favorable_px` | Unresolved ordering flag and the target-first reference price. Otherwise the price equals `exit_px`. |
| `valid` | Both reference prices are available |

A missing minute ends the usable session. An earlier completed trade keeps its outcome. Each unknown leg has price `NaN` and index `-1`. Use validity to identify missing labels and flag unresolved selected trades. Filtering candidate entries by future coverage would introduce lookahead.

Minute bars provide trade ranges. They reveal neither the quote spread nor the queue, route, latency or fill size. A one-cent penetration rule cannot guarantee a fill. An intrabar stop can slip past its trigger. The target-first diagnostic holds every entry and side fixed. It isolates ambiguous ordering and cannot bound the returns of a live policy, whose subsequent decisions could change after different realized losses.
