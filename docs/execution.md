# Quote engine

A quote carries an ISO timestamp with an explicit offset, bid and ask in decimal index points, and positive integer sizes. Prices must be positive, uncrossed and on the 0.25 grid. The parser preserves ties in original order. Each row describes one update. A quote file has one contract and no roll. Out-of-order data stop the run.

```csv
timestamp,bid,ask,bid_size,ask_size
2026-10-05T14:00:00.100000Z,20000.00,20000.25,10,6
2026-10-05T14:00:00.400000Z,20000.25,20000.50,7,3
```

## Hypothesis

A move beyond the recent trading range may continue when nearby liquidity is heavier on the supporting side. This is an unvalidated hypothesis. Displayed orders can disappear, price moves may already incorporate that information and top-of-book sizes omit deeper liquidity.

The book rule takes the first observation, then the next at least one second after each sample. The last 31 samples must span a continuous run with gaps no larger than five seconds between incoming quotes. Midpoint changes are in ticks.

1. Require an absolute displacement of at least eight ticks and at least 35% of the total distance traveled across the 30 steps. This rejects many up-and-down moves.
2. Require at least three ticks in the same direction in the last five steps, and a break of at least one tick above the previous 30 midpoints or below them for a short.
3. Average the last five normalized size differences, each computed as (bid size − ask size) / (bid size + ask size). Require at least 0.10 for a long or at most −0.10 for a short. This measures displayed imbalance. Executed order flow remains unknown.
4. Block entries when the spread exceeds two ticks, the position is occupied, an order is outstanding or a risk control is active. One simulated contract is the maximum.

The simulated market order waits at least 250 ms. Its fill uses the next observed ask for buys or bid for sells plus one adverse tick per fill. An order already sent accepts a wider spread. The engine charges USD 0.61 per side. A round trip at an unchanged one-tick spread therefore costs USD 2.72. The observed spread is included in each fill. Offline replay repeats the same stream with two ticks of slippage and with one second of latency in separate scenarios.

For the book strategy, the exit triggers at a 16-tick loss, 28-tick gain or 90 seconds. Use the executable side of the book relative to the actual entry fill. Each exit also waits for a later quote after latency and can move beyond its trigger. Wait 15 seconds after closing before reentry. The minute strategies use 48 and 72 ticks, 180 seconds and 60 seconds of cooldown. A minute signal runs when the first quote arrives in the next minute. The earlier minute's last midpoint supplies its close. This discretization differs from exchange trade bars.

## Controls and failures

- The shared entry controls estimate room for the stop, exit slippage and fees against a USD 150 realized-loss budget. Halt after four consecutive net losses, 20 completed trades, or a marked loss reaching the daily limit. The marked value assumes immediate liquidation, including both fees. These controls cannot guarantee a maximum loss.
- Weekly windows use Chicago time with a conservative extra 15:15–15:30 pause. A session CSV narrows the windows and is mandatory for paper mode. Avoid entries in the final five minutes, request an exit in the last minute, and reset the signal across windows. Minute strategies also observe US regular equity hours. Supply correct holidays and expiry cutoffs. A partial day can still produce partial minute features.
- A gap over five seconds in offline replay clears pending entries and signal history. Open exposure across a gap or a session boundary triggers an exit and locks further entries for the returning trade date. The result is marked incomplete. In real-time mode a stale feed stops the process. Unexecuted orders and open positions remain visible and cannot be counted as closed profits.
- Limits are per running process and Chicago trade date. No restart recovery, live account reconciliation, server-side protection, queue modeling or partial fills are implemented. Do not combine several same-day runs to bypass limits. There are no automated restarts, account logins, capital transfers or broker orders.

## Next evidence to collect

Keep the rule fixed. Check one short licensed [MBP-1 export](history.md) or [IBKR capture](data.md) first. Verify timestamps, session windows, prices and size changes by hand against the source. Then evaluate multiple fresh days and dated contracts separately, with all zero days retained. Flag data gaps, skipped days, time outside the session and incomplete positions. Compare latency and slippage scenarios on the same tape. A bid/ask backtest still cannot prove execution quality.
