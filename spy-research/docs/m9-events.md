# Model 9 · When can a failed reaction change the trade?

**A rejection at resistance permits a short. Buying through that resistance requires a later observation.** The [detector](../quant/m9_events.py) records both decisions at their own times. The [account](../quant/m9_account.py) can pass on the first and take the second. If it took the first, it requires a fresh contact after the position closes and the five-minute cooldown expires. The same contact cannot trigger a second trade.

Consider a hypothetical approach from below to 5,000 with a 4,999.50–5,000.50 band and a one-point average true range (ATR). ES touches 5,000. Starting three seconds later, seven consecutive observations three seconds apart show 4,999. The seventh observation confirms a rejection 21 seconds after contact. If the next seven observations show 5,001, a failed rejection qualifies at 42 seconds. The original rejection remains a short opportunity at second 21 even if the second move never occurs.

## Five decisions a trader could observe

The [Model 8 panel](m8-panel.md) supplies contacts with at least one eligible price reaction. Each contact freezes the reference price, band, approach direction and ATR. All added decisions require an earlier signal, so a contact with no Model 8 signal cannot generate one. The original [quality screens](m5-quality.md) apply at contact. There are no option levels or option overlays.

For an approach from below, the near edge is the bottom of the band and the far edge is the top. Reverse the directions and edges for an approach from above.

| Family | Evidence required at resistance approached from below | Side |
| --- | --- | --- |
| Rejection | Price reaches at least the reference and establishes itself below the near edge. A fast sweep also qualifies on the first observed return below the near edge after crossing above the far edge before acceptance. | Short |
| Failed rejection | After a sustained rejection, a new run establishes price above the far edge. | Long |
| Breakout continuation | Price establishes itself above the far edge. A prior fast sweep alone still allows this interpretation. | Long |
| Failed breakout | After an accepted break, a new run establishes price below the near edge before any successful retest. | Short |
| Successful retest | At or after acceptance, price clears the far edge by at least the larger of 0.75 points and one ATR. A later observation lands inside the band, including its edges. Price then establishes itself above the far edge again. | Long |

A sustained move requires **at least five consecutive observations spanning at least 18 seconds** strictly outside the same edge. A sample on that edge resets the run. At confirmation the extension beyond that edge must be at least the larger of 0.5 points and half an ATR, and at most the larger of 1.5 points and 1.75 ATRs. A qualifying run already beyond the upper limit ends the watch. A fast sweep requires the two observed crossings and has no duration or extension test. It cannot arm a failed rejection.

* The initial watch lasts through 240 seconds after contact. A sustained rejection or accepted break starts a further 720-second watch. A break can lead to one retest or one failed breakout, whichever qualifies first. A failed reaction ends the sequence. The clock alone never signals an entry.
* Require at least 1,845 seconds remaining in the trading segment. A gap over ten seconds, a price jump over 0.5% from the preceding mark, or a wait of at least 180 seconds since the last price change interrupts the sequence. A sustained signal requires fewer than 30 seconds since the last price change.
* The original detector can recognize acceptance internally while suppressing submission after 30 unchanged seconds. Model 9 preserves any original retest or early reversal in this case and flags the missing submission. Only a submitted confirmation arms an added failure watch. Every secondary signal observed in both archives had an earlier submitted confirmation.

## How many distinct decisions?

| Session year | Contacts | Rejection incl. sweep | Failed rejection | Break | Failed break | Retest | Decisions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020 | 9,063 | 6,856 | 1,761 | 4,142 | 1,392 | 1,192 | 15,343 |
| 2021 | 9,945 | 7,415 | 1,913 | 4,452 | 1,498 | 1,359 | 16,637 |
| 2022 | 13,200 | 10,130 | 2,571 | 6,200 | 2,129 | 1,782 | 22,812 |
| 2023 | 9,441 | 7,107 | 1,790 | 4,188 | 1,413 | 1,259 | 15,757 |
| 2024 | 10,132 | 7,884 | 1,931 | 4,438 | 1,449 | 1,439 | 17,141 |
| 2025 | 11,744 | 8,960 | 2,289 | 5,504 | 1,916 | 1,667 | 20,336 |
| 2026 through December 11 | 13,041 | 10,023 | 2,569 | 6,210 | 2,286 | 1,858 | 22,946 |
| **Main archive** | **76,566** | **58,375** | **14,824** | **35,134** | **12,083** | **10,556** | **130,972** |
| Separate one-second sample | 166 | 151 | 38 | 65 | 31 | 16 | 301 |

The main archive spans 1,531 dates with signals, including 2020 for training. All **108,179 original decisions** remain. Of these, 4,114 rejections already followed a break within the initial 240 seconds. Their original `plan=reject` keys stay intact and their `family=fail_break` records the prior acceptance. The 22,793 added decisions comprise 14,824 failed rejections and 7,969 later failed breakouts. The rejection family includes 22,000 fast sweeps.

Of the 76,566 contacts, 30,427 produced one decision, 37,872 produced two and 8,267 produced three. Different contacts also triggered simultaneously on 1,063 occasions. These opportunities share future price paths. Adding their simulated profits would count positions that a single account could never hold together. The separate one-second sample overlaps the main dates and is evaluated separately.

## Audit and reproduction

The [builder](../tools/m9_events.py) reads the original identities and predictors without fills, exits or profits. It replays unique contacts against the same local ES and peer observations. The [reaction measurements](../quant/m6_reaction.py) span contact through decision, inclusive. The [market features](../quant/m7_state.py) use observations available by the decision, prior closes and [lagged volatility data](../tools/m7_context.py). Each old key and predictor matched the original exactly except `z_recent`, recomputed across the expanded stream. It counts all triggers in the preceding 1,800 seconds, excluding the left endpoint and including the entire simultaneous group.

* A row is unique by `date, s, plan, trigger` and also by `date, s, trigger`. Times are seconds since 18:00 Eastern on the prior evening. Use `family` for the five setups, `sweep` for fast returns and `side` for the allowed trade, +1 long or −1 short. `d` is the approach direction.
* A secondary decision identifies its previous confirmation using `parent_plan`, `parent_trigger` and `parent_submitted`. Joining on those original keys within each contact matched all 37,463 main and 85 one-second secondary decisions to earlier signals with identical geometry. Median elapsed times in the main sample were 274 seconds for failed rejections, 214 for failed breakouts and 255 for retests.
* `r_parent_age` measures that elapsed time. `r_parent_excursion` measures the greatest extension beyond the original confirmation edge in its direction, in ATRs, from confirmation through this decision. Both are zero on initial signals. The two new plans use the old 30-minute breakout reference for `r_deadline_left`. Actual exit deadlines come from the [exit plan](m9-plan.md). `z_pts` retains the Model 8 baseline stop width.

From the repository root with the research and archive dependencies, the original private [Model 8 inputs and panels](m8-panel.md#reproduce-the-private-panels) and the separate seconds tape, run the following commands.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m unittest tests.test_m9_events
python -m tools.m9_events --workers 2
```

Annual files go to `artifacts/m9_private/`. Use `tools.m9_events.load([2020, 2021])` for decision order and `load(["seconds"])` separately. The [synthetic tests](../tests/test_m9_events.py) also run without the private archives. They cover mirrored directions, expired and interrupted watches, stale internal acceptance, randomized original-clock parity and invariance of earlier signals and features when later observations change or disappear.
