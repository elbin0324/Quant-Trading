# Model 6 · Do the published levels matter?

The [level study](../quant/m6_levels.py) compares a first visit to a reference price with a first visit to a nearby alternative on the same date. The [plan](m6-plan.md) assigns the same immediate fade to both. The cash and options studies run separately from the main detector. A put wall can qualify even when no other chart level is nearby.

## Which prices enter the comparison?

| Pair | Published in New York | Reference | Alternative |
| --- | --- | --- | --- |
| Cash high | 09:30 | Previous full cash high, approach from below | High shifted by five ES points up or down |
| Cash low | 09:30 | Previous full cash low, approach from above | Low shifted by five ES points up or down |
| Put wall | 09:45 | Strongest eligible downside SPY put strike, approach from above | Another eligible strike separated by a whole number of SPY dollars, excluding the largest call concentration |

The two prices must lie on the intended side of the latest ES mark strictly before publication. Both distances from that mark must fall in the same 20-point interval, such as [0, 20) or [20, 40). A cash alternative must also stay at least five points from either real cash extreme. Choose the nearest valid alternative to the reference. Equal distances favor the alternative farther from ES on odd calendar ordinals and nearer on even ordinals. Retain unmatched references for coverage counts only.

**Matching does not guarantee equal reachability.** Suppose ES is at 5,004.25 and the projected put wall is 4,990.25. A valid 5,000.25 control lies four points away from ES, compared with fourteen for the wall. The matching rule allows this difference. Distance, round numbers and overlap with other levels can all influence the results. The diagnostic records which member is closer and how frequently each receives a qualifying visit.

## Cash sources

Use the immediately preceding scheduled full session on the [joint calendar](../quant/m2_sim.py), skipping scheduled short dates. A missing predecessor cannot be replaced by an older observation. Exclude current roll-window dates and withhold the cash levels when their source falls in the [roll window](m5-quality.md). The pre-open ES mark must be at most ten seconds old.

Require all 390 cash minutes from 09:30 through 15:59 in the previous ES minute file. If the file is absent, use the ES snapshots from the same window only when timestamps advance, gaps including the window edges are at most ten seconds, price changes are at most 0.5% per sample and no unchanged run lasts 180 seconds. An existing incomplete minute file fails the check. Snapshot highs and lows can miss intervening trades. The menu records the source and date.

## Put walls and changing gamma

The [private cache builder](../tools/m6_walls.py) uses the two previous scheduled full SPY sessions and the immediately preceding complete SPY close. [Model 3](../quant/m3_context.py) supplies a fresh five-minute map only after checks on the preceding minute of synchronized ES and SPY samples. The last sample must be strictly before the boundary and at most six seconds old. The builder checks both peak strikes and the put concentration against the published map.

[Surface.prepare](../quant/sp_gamma.py) uses expiries from zero through 30 calendar days and strikes within 7% of the previous SPY close. Keep the earlier option book fixed through the session. Reprice at each valid clock using observed SPY, time left until expiration and lagged implied volatility. Sum estimated unsigned put gamma by strike across expiries. With a 100-share multiplier, dollar gamma in millions for a 1% move is the sum of option gamma × open interest × SPY squared divided by one million.

At 09:45 require a positive put value, a strike strictly below SPY and a projected ES price strictly below the ES mark. Project strike K to the nearest ES tick using 10 × K plus the rounded Model 3 basis, recovered from its published ES put price minus ten times its SPY put strike. The highest eligible value wins, with ties going to the lower strike. A missing 09:45 map means no put pair that day. Both projected ES prices and both SPY strikes stay fixed through the day, even if the basis moves or another strike takes the lead.

| Field at a visit | Calculation |
| --- | --- |
| `gamma`, `share` | Current value at the frozen strike and its fraction of total put value across all strikes |
| `growth` | Natural log of the current value divided by its value one scheduled five-minute slot earlier, at that same strike |
| `open_growth` | Same comparison with the frozen strike's value at 09:45 |
| `rotated`, `shift` | Whether the strongest eligible downside strike changed over five minutes and the new strike minus the prior strike in SPY dollars |
| `still_wall` | Whether the tracked strike is the current downside leader, including a control that has become the leader |

Use the latest scheduled five-minute slot available at the visit. A missing slot stays missing. Use `gamma_ok`, `growth_ok` and `rotation_ok` to distinguish unavailable values from measured zero changes. A strike can gain gamma while a different strike becomes the largest. Simply moving closer to a strike can raise its estimated gamma. These estimates cannot identify intraday trading, changes in open interest or the sign of a dealer's exposure.

The main detector has a separate option input. It can use the unrestricted Model 3 put peak at a contact and revalue that strike against the immediately previous map. The independent 09:45 comparison always follows the initially chosen downside strike.

The [2014–25 archive](sp-chains.md) and [November 2026 sample](v1-chains.md) have uncertain availability and revision histories. The cache contains 106,385 valid clocks on 1,389 dates before the roll and 09:45 screens. Only 17 dates have any map in 2026. Keep the cache and converted inputs private.

## What counts as a visit?

The [panel](../quant/m6_panel.py) watches each matched price independently from publication until just before 16:00. A changed ES mark must enter its symmetric band from the prescribed side. The immediately preceding mark must lie outside that band. Use the current Model 3 band radius of 20% of trimmed minute true range rounded to the nearest tick, with a one-tick minimum. Require 20 completed minutes, the Model 5 quality and risk checks, time for the longest plan and second 02 or later in the minute. These comparisons need no additional approach excursion. Keep the first qualifying entry per date, book and reference, allowing only one per book at a given second.

The [diagnostic](../tools/m6_controls.py) counts pairs with neither, one or both eligible visits. It evaluates the touch plan independently before portfolio limits. Charge $3.72 per completed trade, count a cancellation as zero and leave totals unknown when a fill is unresolved. Net per published pair includes zeros for no visit. Net per contact conditions on reaching the band. The five-minute growth breakdown is also conditional, with missing observations shown separately. Paths can overlap. Use the separate portfolio comparisons for account performance.

From the repository root, build the cache once in a fresh output directory after Model 3 data preparation. Run the diagnostic after the yearly Model 6 panels exist. Year bounds are inclusive. Add `--menus-only` to inspect matching without reading outcomes.

```sh
python -m tools.m6_walls
python -m unittest tests.test_m6_levels
python -m tools.m6_controls --start 2020 --end 2026 --by-year
```
