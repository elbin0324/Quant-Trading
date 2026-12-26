# V19 · When has a rejection failed?

An approach to a prior high can turn down, reach a lower boundary, then start recovering toward the high. The [prospective test](m19-plan.md) stays flat through that entire sequence. A long only becomes eligible on the first partial recovery. Reverse every direction at a prior low. No trade can earn the move that identified its own recovery.

## Read the decision once

The [stream](m19-stream.md) supplies a frozen contact at session second s. P is the pivot, d is +1 approaching a high or −1 approaching a low, and B is half the swing excursion rounded up to a tick. The [signal](../quant/m19_signal.py) uses integer quarter-point ticks. The ES mark at contact must be strictly between P−B and P+B.

1. Follow the last fresh ES trade of each completed second. If the first boundary reached is P+dB, the opportunity ends. On a first adverse crossing at or beyond A = P−dB, start tracking the most adverse observed ES price, including the crossing itself.
2. Set z to one quarter of B rounded up to a whole tick. At the first **later** ES mark that reaches or passes R = A+dz in direction d, inspect the contemporaneous MES book exactly once. The latest permitted decision is s+575. This leaves more than two twelve-second delays before the deadline at s+600.
3. Both policies require ES still short of P and at least three ticks to P from the MES entry quote. That quote is the ask for a buy and the bid for a sale. Set the stop one tick beyond the most adverse ES price observed since crossing A. The side used to close the position must already be strictly safe of that stop.
4. The control accepts this recovery. The challenger also requires the MES **bid** at or above R for a long or the **ask** at or below R for a short. A later quote cannot rescue a failed confirmation. Both arms share the decision time, stop, pivot target and deadline. Risk approval and delayed execution happen separately.

The pivot is a plausible place for the recovery to encounter renewed selling or buying. It can also cut off a larger move. We keep this target fixed. Three ticks of room are worth $3.75, just three cents more than $1.22 of fees and two additional stress ticks. Prices can move during a delay, and reaching a target cannot guarantee a profitable settlement.

## A synthetic long

Suppose P is 5,000.00 and B is eight ticks, so A is 4,998.00 and R is 4,998.50. ES first trades down to 4,997.75, then 4,997.00, then recovers to 4,998.50. The stop is 4,996.75. At the decision, ES has already moved three ticks from the adverse crossing and six from the low. Neither move is earned.

| MES bid and ask at that recovery | Control | Challenger | Reason |
|---|---|---|---|
| 4,998.50 / 4,998.75 | Eligible | Eligible | The bid reached R and the ask leaves five ticks. |
| 4,998.25 / 4,998.50 | Eligible | Skip | Only the ask reached R. |
| 4,999.25 / 4,999.50 | Skip | Skip | Two ticks remain to P. |

**Confirmation also selects for wider swings.** Write w for the spread in ticks. The distance from A to P is B. Confirmation consumes at least z ticks from A to the liquidation side, then w ticks to the entry side, with at least three ticks left to P. Therefore B ≥ z+w+3 is necessary. Even with a one-tick spread, B below six ticks cannot qualify. An improvement over the control could reflect this mechanical filter. It would take further evidence to attribute it to information in the MES quote.

## What the ledger means

| Signal status | Disposition |
|---|---|
| `favorable` | The approach reached the favorable boundary first. |
| `expired` | The search clock ended without a timely recovery. |
| `missing` | A required ES second, the decision quote or the remaining search record was absent. |
| `overshoot` | ES already reached or passed P when it recovered. |
| `unsafe` | The liquidation side was at or beyond the stop or the stop price was invalid. |
| `room` | Fewer than three ticks remained from the displayed entry to P. |
| `ready` | Both arms passed the common checks. Only the challenger requires `confirmed` as well. |

Missing MES updates before the decision do not alter the ES path. Missing ES during the search ends the watch. A completed decision stands even if the recording ends immediately afterward. Missing evidence on a committed order is handled by the separate settlement and account rules. The decision clock is logged even on a rejected recovery. The stop is returned only on `ready`. An incomplete capture cannot establish daily participation.

Run `python -S -m unittest tests.test_m19_signal` from the project root. These [artificial tests](../tests/test_m19_signal.py) check both directions, rounding, the last admissible second, interruptions, malformed prices, confirmation geometry and invariance to later observations. They establish no trading result.
