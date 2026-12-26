# Research execution engine

This simulator reads arrays and computes hypothetical SPY fills in USD. It has no broker connection. Both minute prints and the denser sample series can be stale or untradeable. Historical snapshots leave actual bid and ask prices, depth, short availability, regulatory restrictions and order acknowledgments unknown.

## Quick start

Import from `..execution` in a sibling subpackage. The Python wrapper calls small C++17 kernels using NumPy arrays and ctypes. A local C++ compiler (`c++` or set `CXX` to its executable path) builds shared objects in the package's writable `__pycache__` on first use. Use a fresh Python process after editing source. The loader keys binaries to native source and processor architecture. Account code verifies array widths before trading.

```python
from dataclasses import replace
import numpy as np
import pandas as pd
from ..execution import Config, expected_cost, paired_labels, simulate, matched

# data["dates"] is strictly increasing YYYYMMDD, shape (D,).
# data["bars"] is (D,390,5) open/high/low/close/volume, prices in USD/share.
# data["valid"] is (D,390) boolean. The row indices are full-session dates.
cfg = Config()
orders = pd.DataFrame([dict(day=0, t=29, side=1, risk=1.0, hold=90)])
base = simulate(data, orders, config=cfg)
stress = simulate(data, orders, config=replace(cfg, slip=0.02, delay=3))
cost = expected_cost(500.0, 0.75, parts=3, config=cfg)
labels = paired_labels(data, times=np.arange(14, 360, 5), risk=1.0, hold=90)
alternate = matched(data, base.trades.assign(trail=1.25), config=cfg)
```

## Decisions, clocks and orders

One proposal per `day,t` in a DataFrame. The simulator sorts proposals chronologically and retains the zero-based input row position as `order_id`. Supply finite values throughout any named input column. Omitted optional columns receive defaults. Additional caller metadata is ignored.

* Required fields are `day` (row in the array), `t` (minute index starting at 09:30 ET), `side` (+1 long or −1 short) and `risk` (positive frozen USD/share stop distance). The decision observes the close of minute t. The default delay of 2 fills at the opening print of t+2, leaving the whole intervening minute for computation and routing. Delay 3 leaves two minutes.
* `hold=45` schedules an exit at the open of the entry index plus hold, clamped to `cutoff=389` (15:59). Reject entries at or after cutoff. A scheduled deadline has priority over other instructions on the same open. One pending or open position at a time. By the close of a settlement minute the account may act again. Default `cooldown=0` and no daily count rule.
* `parts=1` through 3 divides whole shares evenly, extra shares in the last part. Positive `first`, `second`, `third` targets are increasing favorable USD distances from the raw entry. Omitted targets default to zero, leaving all remaining shares for later management or timeout. For example, three parts and targets of .30 and .60 leave the final third running. A common stop or deadline closes remaining shares in one ticket.
* `trail=0` disables automatic ratcheting. A positive USD/share distance activates after any partial sale or the first completed close at least `activate` (default risk) in favor. Request protection at the best favorable close less the trail distance, floored at gross break-even and rounded toward profit. Requests at close t become effective at t+delay. The old stop protects the position while waiting. A new stop can only tighten.
* Optional `controls` maps names to dense (D,390) arrays known at each minute close. Boolean `exit_long`, `exit_short`, `trim_long`, `trim_short` request a sale/cover of all or one slice. Full exit takes priority. A trim requires a remaining runner and references a specific slice, so an intervening target cannot double-sell it. Only one such request may be pending. Numeric `stop_long` and `stop_short` propose absolute amended stop prices. Ignore nonpositive, nonfinite or already violated levels. Use a full-exit signal for a violated level. Round custom levels away from the current close. Choose the tighter automatic or custom ratchet at arrival.
* A future management flag `review_exit` is available **only** at the original t plus `review_after` (default 45 if flag supplied). Generate it without any information following that review close. Exclude it from entry scoring or selection. If still open with no pending request and time to act before the deadline, a true flag requests a full close with normal delay. Earlier stops remain binding. The engine omits the raw flag from its output and records `review_event` as 1 for an observed exit request, 0 for an observed hold and blank for no review. Serialization requires the flag as a boolean or 0/1. A review request may be preempted by later protection.

## Pricing and samples

Stops and profit triggers use the raw entry plus or minus the planned distance rounded outward to a cent. Ordinary protective stops trigger on touch, including the entry minute. A worse opening gap receives the opening print. Favorable targets require a full penny of trade-through and credit only the trigger, even on a favorable gap. A separate adverse fill penalty applies to every ticket. This is a conservative transaction-cost convention. The simulator assumes standing protection immediately after entry. Known opening events precede unordered intrabar moves. If both sides of the bracket qualify within the rest of a minute, `mode="stop_first"` gives the stop priority. The diagnostic `"target_first"` reverses that order. In `"close_only"`, crossed barriers at a completed close request a delayed market exit instead. This diagnostic can exceed planned risk. A wick flag counts monitored bars with a high above 101% of both open and close or a low below 99% of both.

The first invalid minute disables further entries that day. A pending order encountering a gap cancels. A carried position exits at the first returning valid opening price, even after its deadline. If no same-day price returns, the ledger retains available fills, marks the position unresolved, leaves cash totals unknown and freezes subsequent days.

Pass `samples` to `simulate` or `matched` for ordered observations. Keys `offset` (D+1 cumulative row counts), `sec` (strictly increasing seconds within each day from 09:30) and `price` (positive SPY prices) form one contiguous tape. The proposal and discretionary control clocks remain minute based. Orders receive the first observed sample on or after arrival within six seconds. Stops take the observed adverse price even if worse than the trigger. An interval over six seconds or a run of unchanged prices lasting 60 seconds interrupts the tape. A fresh price at exactly 60 seconds is accepted. Empty days receive no entries. On interruption, lock the day and flatten at the first returning sample, requiring a price change if stale. An invalid underlying minute is known by its end. Missing through session end causes unresolved exposure. Keeping the same proposals allows subsequent admissions and sizes to change with the replay. Sampling can miss stop touches between observations.

## Funding and fees

One continuous account starts at `cash=30000`. At the decision close, reserve at most the minimum of `position_risk=75` times `weight`, `daily_risk=225` reduced by any net realized day loss, and equity above `floor=25000`. Reserve the initial price distance plus one cent for outward rounding, both sides of friction, planned tickets and any extra stop penalty. Take the largest affordable whole quantity, at least one share per part. Both `weight` and `notional_weight` default to 1 and must be in (0,1]. The gross opening cap equals equity times both weights. Only the first weight scales the position risk allowance.

Allow 50 basis points of price headroom plus impact and opening fees at commitment. At the scheduled arrival, veto the committed order if simulated opening consideration plus fees exceeds the approved cap. No resizing from a future print. This assumes a broker-side notional check in both directions. A simple short sale limit cannot enforce a maximum sale value. The gross cap applies at entry. Open market value may subsequently move. Use `long_only=True` to suppress short entries. Assume a USD margin account with reusable proceeds, excluding financing, borrow, currency conversion, tax and broker restrictions.

Default `slip=.01` per share per fill covers spread and adverse execution combined. Optional `stop_slip` adds an adverse penalty to stop, trail and interruption exits only. The fixed-fee proxy follows the [IBKR Canada US stocks schedule](https://www.interactivebrokers.ca/en/pricing/commissions-stocks.php) as recorded in the earlier SPY market notes. Use the larger of USD 1 or USD .005 per share, capped at 1% of order value. Add .000003 per share each way, plus .0002 per sold share and .0000206 of sale value. Shorts pay sale charges on opening. `fee="tiered"` uses max(.35,.0035 per share) under the same 1% cap plus an illustrative .0032 per share in routing and clearing charges. These constant scenarios can differ from historical invoices. Set `fee="none"`, `slip=0` and `stop_slip=0` together for the zero-cost control.

`expected_cost(price,risk,parts=1,config=Config(),weight=1.,notional_weight=1.)` broadcasts the price, risk and weights. Approximate normal round-trip USD/share using starting cash, all planned tickets, the same price both ways and the larger directional cost. Return infinity if unfundable. Optional stop impact affects the reserve. The normal cost estimate excludes that contingent charge.

## Results and matched controls

* `.decisions` includes admission reasons and suppressed cash fields while occupied. `.trades` adds settled or unresolved trade outcomes. `.fills` records signed direction, quantity, reference, adverse price, fees and net change. Gross P&L is based on references. Impact and fees are deducted once. Cash components round to the nearest cent per ticket. `.stops` records each effective amendment and its earlier request. `.daily` includes every supplied date, including zero-trade dates. Select the evaluation range before reporting annualized metrics.
* Mark drawdown using the cash-equivalent liquidation value of unsold shares plus realized legs, at observed openings, surviving closes and fills or at ordered samples. Intrabar price extremes outside fills are unordered and excluded. A sampled or settled breach of daily loss or equity floor blocks further admission for the day or permanently, respectively. A standing stop, stale feed or gap can overshoot any reserve. `over_risk` counts settlement beyond the initial reserve.
* `paired_labels` supplies independent one-stop hypothetical paths for learning. Risk is a scalar, (D,390) or (D,len(times)) matrix. Nine output arrays of shape (D,len(times)) contain `entry`, `long`, `short` (signed gross USD/share), plus `_peak`, `_trough`, `_end` for each side. The latter are favorable and adverse excursion and exit index. On a stop bar the favorable excursion includes only the open. If an interruption precedes settlement, that path is missing. No accounts or fees are used.
* `matched(data, positions, config, controls, samples)` takes a copy of the reference trades with amended exit inputs. Retain original tape, clock, side, quantity and identifier. For a new review, assign `review_after=45` and align raw flags by original `order_id`. The output has `.paths`, `.fills` and `.stops`. Independent paths may overlap, so no funded equity is reported. Re-run `simulate` on the original full proposal stream to measure admission and size changes.
