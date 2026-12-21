# Why the V24 exit rule changed 442 later entries

**Available capital explained most of the extra trades.** In the six-second replay, the account that kept its original trailing exit rejected 380 of those 442 proposals at the $20,000 floor. Only 62 arrived while it was still in a position. The revised account earned $272.50 gross on the 442 additions and paid $1,644.24 in modeled costs.

This audit uses the [published V24 decisions](m24-funding.md) on 1,482 scheduled sessions, January 4, 2021 through December 11, 2026. Each account starts at USD 30,000. Both propose one MES in the direction of the same 3,745 range breaches. The **hold** account keeps the trailing exit. The **review** account may send a liquidation order after one minute. Each order waits at least six or twelve seconds. These are [sampled ES prices](m2-tape.md) with modeled MES costs, without executable quotes.

## From the same trades to the full account

First apply the review exits to every trade admitted by hold. This isolates the exit price change and keeps costs fixed. Then let the review account fund its own orders. Add the value of newly admitted trades and subtract the value of displaced ones, both measured with review exits.

| USD unless counted | 6 seconds, $3.72 round trip | 12 seconds, $6.22 round trip |
|---|---:|---:|
| Hold trades | 2,660 | 1,684 |
| Hold net | −9,991.45 | −9,986.98 |
| Change from review exits on those trades | +1,367.50 | +232.50 |
| Added while hold was occupied | 62 for −208.14 | 36 for −288.92 |
| Added when hold lacked capital | 380 for −1,163.60 | 0 |
| Displaced because review lacked capital | 0 | 8 worth −61.01 |
| Change from membership alone | −1,371.74 | −227.91 |
| **Change in funded net** | **−4.24** | **+4.59** |
| Review trades | 3,102 | 1,712 |
| Review net | −9,995.69 | −9,982.39 |

The eight displaced trades lost $123.51 under the original trailing exits. The $232.50 repricing already includes their improvement to a $61.01 loss. Removing that loss adds $61.01 to the comparison. Subtracting the original loss would count the improvement twice.

The blocker is the first binding check recorded by the declining account at each decision. A pending position takes precedence over a halt, the capital floor and the loss budget. The check identifies what blocked the order at that instant. Earlier decisions can affect several constraints at once.

## Timing and capital

At six seconds, hold first failed the floor check on August 20, 2025. Review first failed it on April 7, 2026. Of the 380 additions classified under the floor, 220 came in 2025 and lost $370.90. The other 160 came in 2026 and lost $792.70. At twelve seconds, review hit the check on November 14, 2023 and hold on November 17. Neither took another position during 2024–26.

| Comparison through the day before either account first failed the floor check | Sessions | Hold net | Review net | Review minus hold |
|---|---:|---:|---:|---:|
| Six seconds | 1,154 | −$9,936.54 | −$8,805.93 | +$1,130.61 |
| Twelve seconds | 718 | −$9,839.75 | −$9,958.67 | −$118.92 |

These cutoffs depend on past losses. The original V24 comparison across four policies ends four sessions earlier at twelve seconds because a third account first failed on November 8. Its 714-session review minus hold difference was −$125.20. The six-second cutoff is unchanged.

## What if each day begins with the same capital?

Restart both accounts at $30,000 for each session. Retain the $120 position risk check, $300 daily loss allowance, trading costs, delayed fills, interruptions and one-position limit. This removes the effect of capital carried from earlier days. The sums below cover **separate experiments**. They cannot describe a single funded account.

| Delay | Hold trades and net | Repricing on hold trades | Extra trades and net | Review net | Change |
|---|---:|---:|---:|---:|---:|
| Six seconds | 3,398 for −$10,625.56 | +$130.00 | 91 for −$214.77 | −$10,710.33 | −$84.77 |
| Twelve seconds | 3,394 for −$20,340.68 | +$572.50 | 65 for −$433.05 | −$20,201.23 | +$139.45 |

Every extra trade here arrived while hold was occupied. Neither case displaced a trade. At six seconds, repricing improved the wider set by just $130.00. The $1,367.50 estimate in the continuous comparison depended heavily on which trades the depleted hold account could still afford. A joint test needs to show both the continuous outcome and how results change when each session starts with equal capital.

## Reproduce the comparison

From the release root with the [research dependencies](m26-run.md) and archived V24 tables, run

```sh
python -m quant.m27_origin
python -m unittest tests.test_m27_origin
```

The [audit](../quant/m27_origin.py) reads the V24 review signals and both delayed price paths. It checks every proposal's funding decision, reserve, release, settlement and cash against the two ledgers, then matches all daily balances and the published fixed-list comparison. Its JSON uses integer cents. In each group, `eligible` and `flatten` count potential reviews and calls to close under the review rule. The hold account ignores those calls. The annual groups preserve continuous funding across year boundaries. The audit checks attribution on recorded observations and fits no new model.
