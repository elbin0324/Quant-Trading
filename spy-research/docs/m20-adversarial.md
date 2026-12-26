# V20 · Can an apparent improvement come from measurement alone?

Yes. The [integration tests](../tests/test_m20_adversarial.py) feed invented trade and quote packets through the [offline replay](../quant/m20.py). They compare the ledger, contact history, event audit and costs on the same inputs. None of these examples estimates a market return.

## A confirmation gain with no price movement

The long example has a pivot at 24,028 ticks and a recovery threshold at 24,022. Freeze the market at 24,022 bid and 24,023 ask throughout the delayed trade. The midpoint earns nothing. Both accounts pay one tick of spread and $1.22 in fees. Stress adds two ticks. Now change only the bid at the decision, leaving the displayed entry price and all later quotes unchanged.

| Decision bid / ask in ticks | Room to pivot | Result for the two accounts | Challenger minus control, ordinary / stress |
|---|---:|---|---:|
| 24,022 / 24,023 | 5 | Both commit | $0 / $0 |
| 24,021 / 24,023 | 5 | Only control commits | +$2.47 / +$4.97 |
| 24,022 / 24,026 | 2 | Both decline for insufficient room | $0 / $0 |

The second case improves the comparison solely by avoiding costs. The challenger matches idle cash. Reflecting the path for a short gives the same result. At fixed swing size and spread, confirmation bounds the remaining room to the pivot. A comparison can test the value of that acceptance rule. It cannot identify extra predictive information independent of the variables that determine acceptance.

## The same coverage can conceal different risks

* **A missed stop.** Two tapes have identical packet counts, coverage, sampled prices, risk and cash. On one, the bid touches the stop exactly at simulated entry and recovers before the next close. The event audit detects it. A worse quote one microsecond before entry and another exactly at settlement sit outside the monitored holding interval. The first receipt from settlement onward can enter the price comparison only.
* **An old source stamp.** Quotes arrive 125 milliseconds after each simulated fill clock. Moving their source stamps back to the preceding second leaves both coverage and measured price differences unchanged. The quotes still meet the two-second freshness test. The audit flags both prior stamps. Even a stamp in the arrival second leaves timing within that second unresolved.
* **An interruption.** One quote becomes three seconds old at its boundary. The six-second account has already entered, loses valuation and stays locked on the next date. The twelve-second order is still in transit and can settle under V19. V20 withholds the comparison of prices after arrival for both. A separate test restarts the recorder after twelve empty boundaries. A later file cannot complete the first file's final interval or restore a missing valuation.
* **A hidden ES crossing.** A favorable print precedes an adverse close with the same receipt time. The sampled rule sees the adverse boundary. The audit retains the conflicting order within ES and a subsequent hidden recovery. Cutting the tape immediately after the decision gives the same contact history, even though there are then no settlement prices.

The [reader](../quant/m4_quotes.py) also rejects off-grid decimal prices and fractional sizes exactly. Previously, a sufficiently small positive quantity could round to zero during conversion, or a fraction of a tick could disappear.

## How much precision would the historical result need?

The three positive stressed books in the [joint V16–17 comparison](../artifacts/model20/selection.json) each earned less than one tick per settled trade. Divide the recorded net by the settlement count and $1.25 per tick.

| Stressed book | Settlements | Net | Net ticks per trade |
|---|---:|---:|---:|
| `v15_veto` | 249 | $241.22 | 0.775 |
| `v15_wide` | 509 | $406.52 | 0.639 |
| `wide_full` | 297 | $7.66 | 0.021 |

At fixed decisions, one additional adverse tick per round trip would exceed each total. This sensitivity says nothing about the actual size or sign of execution error. The historical prices are transaction proxies. The one-sided simultaneous lower bounds on mean dollars per scheduled date were below zero for every active series.

## What would make a future test informative?

Record trades and quote changes continuously. Check stream health every second. A second with no ES trade can count as quiet only with independent evidence of uninterrupted delivery. Require a matching dated contract, sequence continuity or verified recovery, clock error bounds and a record of when each complete batch became available to the strategy. Reconstruct the book from an initial snapshot and subsequent updates. Record a gap whenever that reconstruction becomes ambiguous. A heartbeat alone cannot rule out dropped messages.

On a new, unscored pilot, compare the same decision clocks under the sampled and event feeds. Count disagreements in the first crossing, side, time, available price and worst observed liquidation. Keep incomplete attempts in the denominator. A source that cannot resolve the order of material events cannot establish an executable price. Even a synchronized complete book gives a displayed-price estimate. A claim about actual paper execution requires matching order acknowledgments, fills and fees.

Before evaluating a separate untouched period, freeze rules, costs, session dates and uncertainty criteria. Require positive net over idle cash and a positive paired improvement over the control under stress. Test whether one to three trades on most scheduled days is feasible before fitting more predictors. An unresolved position prevents an account verdict.

Run `python -m unittest tests.test_m4_quotes tests.test_m20_adversarial` with the research dependencies to reproduce the artificial checks.
