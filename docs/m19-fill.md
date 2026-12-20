# V19 · What price can a delayed order use?

**The paper order commits before its fill price is known.** Once the account admits a recovery, a move through the stop or target before the fill cannot cancel the entry. A missing quote can leave a real exposure unresolved in the simulation. This component never submits an order.

[Fill calculation](../quant/m19_fill.py) · [Shared records](../quant/m19.py) · [Account replay](../quant/m19_account.py) · [Artificial tests](../tests/test_m19_fill.py)

## Price, time and risk

One MES tick is a quarter index point worth 125 cents. Prices in the replay are whole ticks. All money fields are cents. The input carries ES transactions and MES best bid and ask from matching contract months. A frame at second s represents observations received strictly before that boundary.

For a long, the entry quote is the ask and the liquidation quote is the bid. Reverse both for a short. The first eligible decision must have a valid MES book, at least three ticks between the entry quote and the pivot, and a liquidation quote strictly on the safe side of the protective stop. The stop is already fixed by the ES response. The price of a later fill cannot change this decision.

The [account](../quant/m19_account.py) calls `reserve(watch, signal, frames)` at commitment. Its allowance in cents is

    125 × (signed ticks from stop to current entry quote + 2) + 122.

Here signed ticks means the approach sign times entry quote minus that same sign times stop. Both runs reserve the extra two ticks before seeing the delayed price. The account enforces its planned limits using that amount. Actual losses can exceed it.

| Simulation | Delay on each leg | Entry price | Exit price | Additional round-trip charge |
|---|---:|---|---|---:|
| Ordinary | 6 seconds | Current opposite quote | Current liquidation quote | $1.22 |
| Stress | 12 seconds | One tick worse than opposite quote | One tick worse than liquidation quote | $1.22 |

The trade pays the spread through the prices. The two stressed ticks cost $2.50 in total on top of the $1.22 charge. Stress also changes the entry and exit clocks, so its realized net may be higher or lower than ordinary net.

## What happens after commitment?

1. At exactly the decision second plus delay, price the entry. Missing quotes between the commitment and that instant cannot reverse the order. A missing MES quote at entry makes the outcome unknown.
2. Starting at the entry second, inspect the MES liquidation quote every second. On a long, a bid at or below the stop triggers protection and a bid at or above the pivot triggers profit-taking. On a short, compare the ask to the reversed thresholds. Stress uses the displayed quote for these tests.
3. The first touch schedules the exit one delay later. A touch at entry still incurs that delay. A later reversal cannot replace the first trigger. A time exit is already scheduled at the original contact plus 600 seconds. If the touch order would arrive at or after that deadline, the time exit wins. The first observed touch is still recorded.
4. Require the MES book at every second from entry through exit, even during an exit delay. One missing pair, including a truncated recording, returns `reason="unknown"`, `missing_s` and no net. No later quote is substituted. The account disables subsequent entries after an unresolved commitment. Missing ES trades after commitment do not affect the MES stop or settlement.

For example, suppose a synthetic long fills at 4,996.50 and its stop is 4,994.25. The bid hits 4,994.25. Six seconds later the bid is 4,992.00. The simulated exit is 4,992.00. At $5 per point the loss is $22.50 before the $1.22 charge. The recorded stop cannot guarantee a fill at its threshold.

## Reading the ledger

* `entry_s` is the committed entry second, including when its quote is unavailable. A priced entry and exit use `entry`, `exit_s` and `exit`. The filled prices already include stress adjustments.
* `trigger_s` and `trigger_reason` identify the first observed barrier touch. `reason` names the actual settlement as stop, target, time or unknown. A target tag can still end in a loss during the delay.
* `gross_cents` is 125 times the signed difference between adjusted exit and entry. `net` is gross less `fee_cents`. The fee field specifies the charge and an unresolved position has no booked result.
* `unearned_ticks` is the signed ES change from the adverse crossing to the first recovery. `entry_slippage_ticks` compares the adjusted fill with the decision's entry quote. `exit_slippage_ticks` compares the adjusted exit with the liquidation quote one delay before settlement. Positive slippage numbers mean a cost.
* `mae_ticks` is the largest observed adverse distance from the adjusted entry to the displayed liquidation quote. `mae_cents` adds a hypothetical stressed exit tick when appropriate, converts to cents and includes the commission. If a quote is lost, any reported excursion covers only the observed prefix. Movement inside a second, available size at the exchange and actual position in a queue remain unknown.

Run `python -m unittest tests.test_m19_fill` for mirrored long and short examples, missing frames, commitment through an adverse jump, trigger ordering and the scheduled deadline. These artificial examples check the bookkeeping only.
