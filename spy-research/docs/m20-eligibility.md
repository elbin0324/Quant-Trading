# V20 · How often did the ES clock reach a possible decision?

**29 of 203 reserved contacts reached an ES recovery still short of the pivot, on 16 of 36 recorded dates.** This is an upper bound on inspections of the MES book for these contacts. The count includes no MES check, order, fill, or return. Missing parts of a day could contain other opportunities.

[Summary](../artifacts/model20/eligibility.json) · [Contacts](../artifacts/model20/contacts.csv) · [Dates](../artifacts/model20/sessions.csv) · [Source](../tools/m20_eligibility.py)

| ES sample | Recorded dates | Contacts | Reserved | Interrupted | Possible inspections | Dates with one or more |
|---|---:|---:|---:|---:|---:|---:|
| March–April 2026 | 20 | 83 | 72 | 49 | 10 | 7 |
| December 2023 | 4 | 21 | 20 | 17 | 1 | 1 |
| July 2026 | 12 | 117 | 111 | 81 | 18 | 8 |
| All three | 36 | 221 | 203 | 147 | 29 | 16 |

The first eligible watch on each date reserves ten minutes regardless of its outcome. Counting all overlapping watches as well would give 35 possible inspections on 18 dates. Even this count falls short of one per recorded date on average and one to three on a strict majority of those dates. July alone has more potential inspections per date. The different clocks, partial coverage and few dates preclude generalizing these rates.

The historical check uses the exact eligible dates of the [original pilot](m18-hold.md) and [two repetitions](m18-repeat.md). Within December 1–8, 2023, March 9–April 16, 2026, and July 1–17, 2026, the research calendar includes 46 full sessions, seven of them excluded by the quarterly roll rule. The [one-second source](m3-sources.md) lacks eligible recordings for March 11, 19 and 20. The 36 dates above are the remainder. The [additional tick samples](m18-ticks.md) use provider and event clocks. None supplies verified paired subscriber receipts for this test.

## What ended the watches?

The detector rebuilt the original 221 ES visits and matched every [V18 reservation](m18-results.md). A search may use the contact through 575 seconds later. The first missing ES second ends it. This happened 140 times before either boundary and seven times after an adverse crossing. Another 24 watches crossed favorably, and three expired. No observed recovery in the reserved set had already reached or passed its pivot.

Of the 147 first interruptions, **134 lasted one second**, eleven lasted two and two lasted three. `first_missing_s` uses seconds from the prior 18:00 Eastern. `gap_seconds` measures missing slots until the next recorded ES second, using subsequent presence for this duration only. No search resumes. If recording ends first, the duration is unknown. The instrument might have been quiet or a record could be absent. This data cannot prove that a quote remained executable, or that no trades occurred.

## What could the chart show?

Of 29 potential decision clocks, 23 had a full 60-second candle, nine a five-minute moving average, seven the volume comparison with five preceding minutes, three a 15-minute moving average and one the pre-contact 15-minute high and low. These fields require consecutive ES observations. A missing field indicates insufficient support. It is unsafe to interpret it as no resistance, no volume or no prior test.

The pivot fell within the contiguous pre-contact history four times and the swing origin once. **All four recorded prior responses included the pivot itself.** The diagnostic approach radius equaled the original detector radius on all 203 reservations. A first return consumes that level. Earlier responses in this history do not establish repeated independent post-confirmation retests.

At 20 of 29 clocks ES had recovered exactly to the threshold. Six were one tick farther along the approach and three farther still. `recovery_excess_ticks` measures this displacement. At zero excess, [MES confirmation](m20-economics.md) requires the liquidation side to match or lead the observed ES trade. No assumption about actual quote availability or trade direction enters this count.

## Verification

Use `python3 -S -m tools.m20_eligibility --check` from the extracted project root. This standard-library check compares visit keys, reservation flags and dates against the supplied V18 derivatives and reconciles both CSVs with the JSON. It cannot establish the accuracy of the underlying tape. Run `python3 -S -m unittest tests.test_m20_eligibility` for artificial interruptions and release count checks.

A full reconstruction needs research dependencies, the V18 derivatives and authorized ES arrays in `data/m3_second/` and `data/m18_ticks/{tbbo,july}/`. Run `python -m tools.m20_eligibility` on a private working copy. This regenerates the three V20 derivatives. Only the clock, ES Last and ES volume columns are used. All MES fields stay absent.
