# V26 · What can the overnight price sources confirm?

**The 90 paired long signals produced a combined move of −25 ticks in MES and −24 ticks in ES.** These are changes between two minute bars before costs. The sample covers only part of the study. It cannot establish profitability, the order of stop crossings or a price available for a trade.

[Plan](m26-plan.md) · [Evidence](../artifacts/model26/clock.json) · [Calculation](../quant/m26_clock.py) · [Synthetic checks](../tests/test_m26_clock.py)

## Same expiry during the two hours

Keep the original decision to buy when the previous afternoon's classified NQ buy volume is below its sell volume. Of the 930 eligible evaluation dates, 524 have this signal. Compare the first trade in the 01:30 Eastern minute with the last trade in the 03:29 minute. Use the [dated futures archive](m3-volume.md) and choose the [ES volume leader from the prior observed session](m18-passive.md), matching MES to its expiry. Convert UTC minute starts to Eastern time with daylight saving. No other minute or contract supplies a missing observation.

| Dated archive coverage | Count |
|---|---:|
| Dates with a registered expiry choice | 259 |
| Dates with an eligible V26 decision | 155 |
| Long signals among those dates | 91 |
| Signals with all four endpoints | 90 |
| Pairs with different changes in ES and MES | 44 |

The file ends before the required trades on November 20, 2024. Among the 90 complete pairs, the mean absolute difference is 51/90 or **0.57 tick**. The signed difference of one tick in the totals hides disagreements on almost half the observations. Matching dated contracts cannot identify the expiry behind the [coarser ES snapshots](m2-tape.md). This interval omits the simulated entry delay, stops and account limits.

## Prior price control

Separately compare the decision to buy after an ES decline. Use the previous session's own registered ES contract. Compare its 15:14 minute close with its 16:14 minute close, the last completed minutes at 15:15 and 16:15. The original snapshot rule uses the latest mark at or before 15:15 and the latest strictly before 16:15, each within six seconds. These timestamps can differ from the bar's last trade.

There are 156 registered previous dates. The November 20, 2024 cutoff removes one pair. The two buy flags agree on **154 of 155** comparable dates. The November 27, 2023 snapshot decline would trigger the price control for November 28, while the dated bar comparison would abstain. Neither reading changes the NQ decision. Agreement with a price control cannot identify signed ES trade volume.

## Delayed timestamps

The [36 dates with finer ES records](m21-clock.md) overlap 20 decisions and nine long signals. At each delay, require a trade in the exact second ending at the snapshot entry and another in the second ending at the uninterrupted, prequeued time exit. That exit uses the first observation at or after decision plus 7,200 seconds and ignores intervening stops. The [paired MES pilot](m3-sources.md) also requires an ES trade in both seconds.

**Zero of nine signals matched both endpoints** under either the six-second or twelve-second delay. The total change remains unknown. The minute comparison above uses different dates and timestamps. Neither archive supplies synchronized MES quotes or evidence of fills.

## Reproduction

Run `python -m tools.m25_study clock --overnight --dated /path/to/tednovak.zip` with the private sources and the V26 tables. The computation checks the ZIP's digest and uses the V18 contract calendar. The public verifier checks membership, original decision times and timed paths, side consistency and summary arithmetic. Reconstructing the alternative marks requires the private files. Run `python -m unittest tests.test_m26_clock` for synthetic coverage of daylight saving, expiry, missing endpoints, interruptions and changed inputs.
