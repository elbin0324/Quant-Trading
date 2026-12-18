# Model 6 · From first contact to exit

The [contact sampler](../quant/m6_panel.py) freezes a price band, its primary reference and a typical one-minute range A. The [replay](../quant/m6_exit.py) prices six alternatives at that **same decision time**. The [account](../quant/m6_account.py) can reserve one plan or stay flat. A watch that never submits still occupies the account until release. Measuring only the fills would conceal the cost of waiting and the contacts the plan passes up.

## An example of execution risk

Suppose ES approaches resistance from below. The frozen band covers 4,999.75 through 5,000.25, centered at 5,000.00. A is one point. The planned stop distance D is therefore three points. These synthetic marks come from the [sweep test](../tests/test_m6_exit.py).

| Seconds after contact | ES mark | Sweep plan |
| ---: | ---: | --- |
| 0 | 5,000.00 | Start watching the band. |
| 3 | 5,000.50 | First observation above the far edge. |
| 6 | 5,001.25 | Record a deeper probe. |
| 9 | 5,000.50 | Still above the band. |
| 12 | 4,999.50 | A return below the near edge triggers a short. |
| 15 | 4,999.75 | The entry is pending. |
| 18 | 4,999.25 | Enter short. Set the stop at 5,001.50 and the target at 4,994.75. |
| 21 | 4,994.75 | The target triggers a market exit. |
| 24 | 4,999.00 | Exit at the observed price after the three-second delay. |

The 4.50-point favorable move shrinks to 0.25 points by the exit. One hypothetical MES earns $1.25 gross and loses $2.47 after the $3.72 round trip. A target touch cannot guarantee a fill at the target. The same latency can take a stop loss beyond the planned distance.

## What changes between plans

An upward approach encounters the low edge first and the high edge last. For a downward approach, reverse those edges and all directions. A fade opposes the approach. A continuation follows it. Every deadline below runs **from first contact**, including time spent watching and waiting for a fill.

| Plan | Submission | Protective stop | Profit trigger | Deadline |
| --- | --- | --- | --- | ---: |
| Touch | Fade immediately | D from fill | None | 10 min |
| Delay | Fade at the first fresh mark at least 30 seconds later | D from fill | None | 10 min |
| Reject | Fade a sustained rejection within four minutes | D from fill | None | 10 min |
| Sweep | Fade the first return strictly beyond the near edge after a strict far-edge breach, before acceptance | One tick beyond the deepest probe through submission | 1.5 D | 15 min |
| Break | Follow sustained acceptance beyond the far edge | One tick back from the far edge, then a trailing stop | 3 D | 30 min |
| Retest | Follow renewed acceptance after a release and sampled return | One tick beyond the deepest pullback from return through submission | 2 D | 30 min |

Compute D as the larger of three points or twice A, rounded up to a quarter point. Exclude the entire contact if D exceeds 20 points. At the fill, tighten any structural stop to keep its planned risk within D. A fill already across that stop triggers an exit immediately. All targets use the displayed multiple of the original D, rounded up to a tick in distance from the actual fill. Once a break gains at least D, its stop trails the best observed price by D and never loosens.

The first three plans hold direction, risk rule and deadline fixed. Reject also changes which contacts fill. Interpret its difference from touch or delay across **all eligible contacts**. The other three plans change both entry and exit rules. Their results test complete strategies.

## How a reaction qualifies

The [single-band detector](../quant/m4_touch.py) consumes every fresh mark, including repeated prices. A hold requires five or more consecutive observations strictly outside one edge over at least 18 seconds. The final extension must reach the larger of 0.50 points or half of A. An otherwise eligible hold more than the larger of 1.50 points or 1.75 A outside the edge ends the watch. A return to the edge resets the hold.

* A rejection requires a sampled touch or crossing of the primary price, then a hold back on the incoming side. A failed acceptance can qualify within the original four minutes.
* The first qualifying hold beyond the far edge establishes acceptance and ends the sweep watch. The sweep can trigger earlier without a sustained hold.
* A retest needs a departure at least the larger of 0.75 points or A beyond the far edge on or after acceptance. Then a mark must land inside the band, including either boundary, followed by a new hold beyond the far edge. A jump over the entire band cannot establish the return. The acceptance mark can itself establish the departure.
* The initial watch includes second 240. Acceptance extends the retest watch alone through 720 seconds after acceptance. A terminal rejection, retest or disqualifying hold ends remaining reaction watches. Model 5 suppresses a hold-based submission after 30 seconds without a price change. Internal acceptance can still arm a retest.

## Timing, interruptions and accounting

Use the [Model 5 calendar](m5-exits.md) and require 1,845 seconds left in the trading segment at contact. The pre-June 28, 2021 afternoon pause separates segments. A later segment can never supply a missing fill.

1. Fill an entry at the first observation at least six seconds after submission. The latency stress uses twelve. Once triggered, the entry stays pending even if price reverses.
2. The first stop or target touch strictly before the deadline submits one irrevocable market exit. Fill it at the first mark at least three seconds later, or six under stress. If the deadline comes first, take its first available mark. An exact tie goes to the barrier order. Keep any earlier trigger timestamp for audit.
3. An interval over ten seconds, an absolute change above 0.5% of the previous price or at least 180 seconds without a change interrupts the path. Include precontact flat time. For a frozen quote, wait for a changed mark. A returning mark takes priority over a pending fill or deadline.
4. An untriggered reaction watch releases at its expiry or earlier invalidation with reason `skip`. An interruption returning by that time cancels it. Pending entries and the fixed-delay wait cancel on interruption. Both `skip` and `cancel` earn zero gross. The accounting time for a cancellation is the returning observation or segment end if none arrives.
5. An open position exits at the returning mark with reason `gap`. If no usable mark returns, record `unresolved` at segment end and leave price and gross missing. For a completed trade, gross dollars equal signed ES points times $5. The account applies costs once per round trip under the [study protocol](m6-plan.md).

The stored stop is the initial stop. Separate entry, stop and target trigger times distinguish signal timing from simulated fills. These paths use ES observations as a proxy for MES. They cannot recover missed intraperiod extremes, executable spreads, actual latency or queue position.

## Reproduction

Run `python -m unittest tests.test_m6_exit` with the research dependencies. The tests include mirrored examples and 1,728 plan and latency combinations on 144 randomized paths. An [independent scalar replay](../tools/m6_paths.py) advances one plan one observation at a time. It reconstructs the reactions, risk, order timing and exits without calling the production detector or replay.

With private session arrays, generated panels and the archive dependencies available, run `python -m tools.m6_paths --years 2020 2021 2022 2023 2024 --workers 2`. The checker compares contact alignment, distance, row counts and all twelve path fields for each stored plan at each latency. Specify additional years or `seconds` explicitly for separate checks. Agreement verifies implementation against the sampled prices. It cannot validate the market data or the assumed execution costs.

For 2020–24, the independent replay matched all stored fields. The main panel carries six plans at two latencies. The static controls carry only the touch plan at both latencies.

| Panel | Contacts | Paths | Fields checked | Mismatches |
| --- | ---: | ---: | ---: | ---: |
| Main | 77,419 | 929,028 | 11,148,336 | 0 |
| Controls | 1,916 | 3,832 | 45,984 | 0 |
| Combined | 79,335 | 932,860 | 11,194,320 | 0 |
