# One-minute MNQ replay

[The research protocol](protocol.md) fixes the contract, dates, strategies and evaluation split. The replay estimates fills for one contract using historical trade prices. A one-minute high and low cannot tell us which price traded first or what the bid and ask were. **These data cannot validate a seconds-level strategy.**

## Input and session selection

Use one unadjusted MNQ expiry per file. The [FirstRate Data sample](https://firstratedata.com/i/futures/MNQ) uses six CSV fields. The header is optional. This example uses invented prices.

```csv
timestamp,open,high,low,close,volume
2026-10-30 09:30:00,20000.25,20001.00,20000.00,20000.50,12
```

- Interpret timestamps as minute **starts** in `America/New_York`, with no offset in the file. The example covers 09:30 inclusive to 09:31 exclusive. Internally all timestamps use UTC and all prices use integer 0.25-point ticks. One tick is USD 0.50 for one MNQ.
- The reader checks the entire file, even outside the requested dates. It rejects ambiguous or nonexistent local times, duplicate or decreasing timestamps, off-grid or nonpositive prices, open or close outside the range, and nonpositive or fractional volume. The CSV carries no contract identifier. Verify the expiry, interval, time zone and timestamp convention with the supplier.
- Both date bounds are inclusive. The research window is 09:30–16:00 Eastern on weekdays, with exactly one bar per minute from 09:30 through 15:59. The reader warns about incomplete or absent weekdays and omits them without filling gaps. It does not consult an exchange calendar.
- The September 14 through December 11, 2026 sample contained 63 complete days. November 26 and 27 had 210 and 225 minutes respectively. **Full-day selection uses hindsight.** Excluding shortened sessions, halts, outages or illiquid days can bias performance and understate execution risk. A live system cannot know at the open whether every minute will be present. Check [exchange hours and contract dates](markets.md) separately.

## Event order

Each day starts flat with fresh signal history, loss counters and a trade budget. Each completed close updates the signal, including while a position or entry is pending. An eligible signal can schedule one entry. Opposing signals cannot reverse a position or replace a pending entry.

1. **Enter at the next open.** The 09:30 close becomes available at 09:31. A zero-delay signal uses the open labelled 09:31. The timestamps coincide because they share a minute boundary. A one-bar delay moves the entry to the 09:32 open. With `flip=True`, the simulator trades the opposite side. No entry can fill at or after 15:55.
2. **Set stop and target distances from the executed entry.** The levels apply immediately, including in the entry minute. At each open a gap through the stop executes at the open. A favorable gap through the target is capped at the target. Both incur exit costs.
3. **Close on schedule.** If neither level triggered at the open, flatten at the 15:59 open or at the first open when the holding period has elapsed, whichever comes first. The session exit takes priority on a tie. Holding limits must be whole minutes. Later extremes in that bar cannot change a scheduled exit.
4. **Check the intraminute range.** A touch counts as a fill. If both levels trade in one minute and the open resolves neither, the base case uses the stop. The target-first stress test gives the alternative sequence. The recorded exit time is the minute end for these range-based fills. This can overstate duration and delay the next entry through the cooldown. Changing the sequence also changes later trades and risk limits, so the two results need not bound actual P&L.

## Costs and loss controls

Each buy adds `bar_cost_ticks` to the reference price. Each sell subtracts the same amount. This spread and slippage allowance applies to **every** execution, including targets. A target is a trigger for a simulated exit with adverse costs. The model has no order book, queue priority, partial fills or latency within the minute. Assuming execution at a touch or the next open can be optimistic.

The defaults charge two ticks per execution and USD 0.61 per side in fees. An entry and timed exit at equal reference prices lose four ticks plus fees, or **USD 3.22**. A 48-tick stop from the executed entry costs 48 ticks plus two exit ticks and USD 1.22, or **USD 26.22**, before gaps. A 72-tick target nets **USD 33.78** with those costs.

The simulator checks limits at signal time and again before entry. It requires enough room for the stop, exit costs and both fees against realized daily P&L. The defaults allow three minutes per position, a maximum of 20 trades per day and a USD 150 daily loss budget. A 60-second cooldown follows each recorded exit. Four consecutive net losses halt new entries for the day.

A gap can exceed the loss budget. Closed-trade P&L also omits intratrade drawdowns, financing, tax and account currency conversion. Use timestamped two-sided quotes and a separate forward paper trial to evaluate execution.
