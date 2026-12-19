# Models 10–12 · How much survives the delay and exit rules?

**Slower orders alone erased the exploratory model's one-MES gain.** Holding the 81 ordinary decisions and their costs fixed, doubling execution delays turned +$346.18 into −$58.82. The [exploratory model](m12-extension.md) followed an original V12 screen that never submitted an order. Neither result supports live trading.

## A common deadline for both entries

The [execution replay](../quant/m12_execution.py) prices a long and a short separately at every [first return](m12-swing.md) and usable recheck. These are alternative outcomes for one MES. Trading every recorded opportunity would require overlapping positions. The [account](../quant/m12_account.py) can hold only one at a time.

| Setting | Entry delay | Stop or target delay | Round trip per MES | Three round trips |
|---|---:|---:|---:|---:|
| Ordinary | 6 s | 3 s | $3.72 | $11.16 |
| Stress | 12 s | 6 s | $6.22 | $18.66 |

1. At the first return, second `s`, require 645 seconds left in the trading segment. Freeze the stop distance at twice the pivot's typical minute range, bounded to 3–20 ES points and rounded up to a quarter point. The later decision keeps this distance.
2. Enter at the first observed price at or after the actual decision plus the entry delay. Place the stop that distance below a long fill or above a short fill. One point is worth $5 per MES. Costs apply once per completed contract.
3. Both entries have a scheduled exit at **s + 600 seconds**. A recheck at second 120 followed by a six-second fill delay leaves at most 474 seconds before that deadline. A stop touch or breach strictly before the deadline submits an irrevocable market order. Execute at the first observation at or after the earlier of the delayed order time and the deadline. An exact tie goes to the order. A reversal before execution can leave a profitable stop or a losing target.
4. Also measure the delayed entry to the common deadline with no stop. The `fixed` fields report this result for a long. Reverse gross for a short and charge the same fee. The `n_` and `z_` fields contain ordinary and stressed outcomes. Only the stop distance `pts` is known before entry among the 51 execution fields.

An interval over ten seconds, a move exceeding 0.5% of the previous mark or 180 seconds without a price change interrupts execution. Count unchanged time back through the decision. An interruption overrides pending orders. After a freeze, wait for a changed mark. Use only prices inside the original segment, respecting the historic [16:15–16:30 Eastern pause](m5-quality.md).

| Outcome | Effect |
|---|---|
| Cancel | An order still awaiting entry earns zero with no cost. Release at the first usable return or segment end. |
| Gap | Liquidate an open trade at the first usable return, even past its deadline. Stop trading for the session. |
| Unresolved | If no usable return arrives before segment end, keep the exit price and net missing. Stop trading for the session. |

Stops limit planned exposure. Delays and interruptions can produce larger losses. The main [ES marks](m2-tape.md) typically arrive about three seconds apart. They can miss intervening prices and provide no evidence of available MES depth. The [one-second check](m12-seconds.md) has limited coverage.

## Why did the exploratory one-MES result reverse?

The [sensitivity calculation](../tools/m12_stress.py) holds the original decisions and sides fixed and changes only the modeled delay or fee. It uses the public [boosted ledger](../artifacts/model12/boost-ledger.csv.gz) and the [paired execution outcomes](../artifacts/model12/offers.csv.gz). All 81 ordinary trades also filled under stress.

| Replay | Trades | Net USD | Change from ordinary USD |
|---|---:|---:|---:|
| Ordinary | 81 | +346.18 | Reference |
| Higher fee only | 81 | +143.68 | −202.50 |
| Doubled delays only | 81 | −58.82 | −405.00 |
| Both changes on original decisions | 81 | −261.32 | −607.50 |
| Both changes with the account rerouted | 82 | −318.79 | −664.97 |

On the 81 matched trades, changes in entry prices cost $276.25 in aggregate and changes in exit prices cost another $128.75. These are signed price differences. A new entry price also moves the stop, so the exit term includes changes caused by entry timing. Seven trades that lasted until the deadline under ordinary timing stopped out under stress, reducing net by $315.00 including fees. Four changed from stop to deadline and gained $96.25 together.

The largest decline came on January 24, 2022. A long recheck filled at 4,293.50 and exited at 4,303.75 for +$47.53. Under stress the entry moved to 4,296.50 and the stop filled at 4,285.00 for −$63.72, a $111.25 decline. A short on May 23, 2025 lost $82.50 relative to ordinary execution. The largest improvement was $55.00 on April 12, 2023.

On April 16, 2025 the stressed account stopped out of a prior long 99 seconds earlier. It was free for another long while the ordinary account was still occupied. That extra trade lost $57.47, explaining the rest of the difference. Run `python -m tools.m12_stress` to reproduce the [breakdown](../artifacts/model12/stress.json) without the private tape.

## Three contracts and partial exits

The original [three-contract replay](../artifacts/model12/scale.json) provides no evidence about partial exits because it had no trades. Each [three-MES simulation](../tools/m12_scale.py) starts at $30,000 and carries equity across 1,482 scheduled dates from 2021 through December 11, 2026. The initial planned loss is three times the stop distance in dollars plus three fees. Require this amount to fit $240, $300 plus realized session net and remaining equity above $20,000. All contracts share the same entry.

* **Hold all three.** Keep the initial stop on each until it exits or time runs out.
* **Ladder.** Take one at half the initial stop distance in the profitable direction, rounded up to a tick, and another at the full distance. Keep one without a target.
* **Raise stops after sales.** Use the ladder. When the first target actually fills, move remaining stops into profit by the fee rounded up to ticks, 0.75 points ordinarily or 1.25 under stress. On the second target fill, move the last stop to the half-distance target. Check the new stop immediately, including on the fill mark. Previously submitted orders stay in force.

[Combined settlement](../quant/m9_three.py) freezes each leg's gain at its fill while continuing to mark the others. Marked drawdown tracks the peak-to-trough loss on this combined path with all round trips charged at entry. Settlement drawdown groups proceeds at each exit instant.

### Exploratory entries

The [boosted policy](../artifacts/model12/scale-research.json) proposed 84 entries. Each account below independently applied the risk and availability checks. The final column instead holds the original three-contract entries fixed in each setting and measures the change in total net from altering exits alone.

| Setting and exit | Trades | Net USD | Marked drawdown USD | Change on fixed entries USD |
|---|---:|---:|---:|---:|
| Ordinary, hold all three | 71 | +306.39 | 1,538.91 | Reference |
| Ordinary, ladder | 71 | +430.14 | 908.81 | +123.75 |
| Ordinary, raise stops | 73 | +470.32 | 872.47 | +101.25 |
| Stress, hold all three | 71 | −1,227.36 | 2,322.66 | Reference |
| Stress, ladder | 71 | −1,019.86 | 1,921.31 | +207.50 |
| Stress, raise stops | 71 | −1,122.36 | 2,108.81 | +105.00 |

With ordinary execution, raising stops admitted two extra trades worth $62.68 together. That explains why the raised-stop account earned more than the ladder even though the ladder earned more on the original 71 entries. The paired 95% intervals on the ordinary change per scheduled day were −$0.79 to +$1.02 for the ladder and −$1.44 to +$1.55 for raised stops on fixed entries. Both stressed intervals also include zero. These descriptive comparisons resample the same 72 calendar months together 5,000 times with seed 4017. They cannot establish a repeatable improvement.

The [forced-direction control](../artifacts/model12/scale-control.json) always proposed the original immediate model's preferred side. All six three-contract accounts depleted their available trading budget in 2021. Holding all three lost $9,991.92 on 812 ordinary trades, including $9,061.92 in expenses. Each exit alternative also lost over $9,900 at both execution settings.

## Independent execution checks

Run the [controlled execution tests](../tests/test_m12_execution.py) and [sizing tests](../tests/test_m12_scale.py) with the research dependencies. The last command additionally requires the archive dependencies, private tapes, rebuilt yearly and one-second panels and the published ledgers.

```sh
python -m unittest tests.test_m12_execution tests.test_m12_scale tests.test_m12_stress
python -m tools.m12_path_check
```

An [independent replay](../tools/m12_path_check.py) processes one mark at a time. Sample up to two rows per date and stage using seed 12026, then add every cancellation, gap or unresolved case from any path. All 51 execution fields matched on 7,669 of 509,157 main decisions across all 1,531 represented dates, including 1,573 disrupted rows. All 1,302 decisions from the separate one-second tape also matched. The replay checked every dispatched one-MES order in the original and exploratory ledgers, 21,957 and 4,774 respectively, including times, prices, net, expenses, planned risk and marked excursions. This checks implementation against the supplied observations. Actual fills remain unknown.
