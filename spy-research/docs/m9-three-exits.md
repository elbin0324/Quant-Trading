# Model 9 · Accounting for three MES contracts

The [settlement engine](../quant/m9_three.py) starts three whole contracts together at the same observed ES price, in the same direction, with the same initial [stop distance](m9-exits.md). Each contract has exactly one exit. Two or three contracts can follow the same instruction. The engine sorts the fills by time and charges a round trip for each contract.

## How risk and gains add up

For each contract reserve $5 times the stop distance in points plus the round-trip cost. A four-point stop on three contracts reserves $71.16 using $3.72 per contract, or $78.66 at $6.22. A gap or a delayed fill can cause larger losses.

Before the first exit, multiply the gain or loss from entry by three. Once the first contract exits, freeze its gain at that fill and keep marking the other two. After the next fill only one contract changes value. The position ends at its last fill. The highest and lowest observed gross values and the greatest drop from an earlier peak come from this combined path. Adding the three individual drawdowns would assume all their peaks and troughs coincided.

For realized drawdown, record each contract's proceeds after costs when it exits. Group simultaneous exits into one cash change and reconcile the sum to the position net in cents. A partial exit may establish a new realized peak before the position closes.

## Worked example

Use the [synthetic two-contract path](m9-runner.md), adding a third contract that keeps its original stop. The long entry is 5,000.00. One contract takes the first profit, one trails, and one holds. All times are seconds from the entry signal.

| Second | ES price | What happened | Open contracts after mark | Position gross | Realized net so far |
| ---: | ---: | --- | ---: | ---: | ---: |
| 6 | 5,000.00 | All three enter | 3 | $0 | $0 |
| 12 | 5,004.00 | First target fills | 2 | +$60 | +$16.28 |
| 15 | 5,006.00 | Highest observed position value | 2 | +$80 | +$16.28 |
| 24 | 5,003.00 | Trailing stop fills | 1 | +$50 | +$27.56 |
| 33 | 4,994.00 | Last stop fills | 0 | +$5 | −$6.16 |

The three contracts grossed $20, $15 and −$30. The position lost **$6.16** after $11.16 in costs. Its realized drawdown was **$33.72** from the second settlement to the third, and its largest observed decline while open was **$75**.

## Interruptions and checks

A cancelled entry leaves all three contracts flat with no cost. After entry, a gap closes every remaining contract on the first usable return. If even one contract lacks an exit, the position remains unresolved, the account cannot trade again that session and the position contributes no reported profit. An unresolved result cannot establish performance.

The [tests](../tests/test_m9_three.py) check both sides, simultaneous and staggered fills, higher costs, incomplete observations and inconsistent records. They compare the combined path with independent contract-by-contract accounting on 80 irregular synthetic tapes. Run `python -m unittest tests.test_m9_three` with the research dependencies. ES observations provide a simulated price for all three contracts. Actual MES quotes, available depth and market impact are unknown.
