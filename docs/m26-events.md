# V26 · What could be known at 01:30 Eastern?

The [overnight study](m26-plan.md) compares a long position following net classified selling in Nasdaq futures with two other rules on the same dates. One buys after a decline in S&P futures during the preceding closing hour. The other buys on every eligible date. None uses a price after the decision to select a date.

[Detector](../quant/m26_events.py) · [Decision records](../artifacts/model26/events.csv.gz) · [Calendar and input hashes](../artifacts/model26/coverage.json) · [Synthetic cases](../tests/test_m26_events.py)

## Which preceding hour counts?

Use the immediately previous NYSE session, even when finding it requires crossing a weekend or holiday. Both sessions must be full dates on the [common calendars](m5-quality.md) and outside the quarterly roll window. If the previous session was shortened or its tape is missing, skip the decision. The roll exclusion cannot establish the expiry of the contract in the snapshot series.

On that previous date, take the last ES observation at or before 15:15 and the last strictly before 16:15. Both must be at most six seconds old, with a passing [quality assessment](m5-quality.md) at each instant and no interruption between them. The ES control buys if the second price is lower. Its flag is `open_side`. The fields `open_s` and `prev_s` are seconds from 18:00 Eastern on the calendar date before that previous session. Their prices `open_mark` and `prev_mark` are quarter-point ticks. The end excludes the start of the historical 16:15 trading pause.

The [NQ source](https://github.com/AllenHegmann999/nq-futures-stats-research/blob/cdd8dd41c6369b8aa4f7a819a28a96587764cb34/DATA.md) labels a minute by its opening time. Use all 60 minutes from 15:15 through 16:14 inclusive, converted by the [checked importer](../tools/m4_flow.py). All are complete hours before the next decision. Each must have at least one classified contract. The reported buy and sell volumes must be nonnegative integers whose sum is at most total volume and whose difference equals reported delta. Reject gaps, duplicate minutes and any minute flagged as a price-change estimate. The final NQ minute close must be within 0.3% of the NQ snapshot at the ES endpoint, following the [earlier comparison](m4-run.md). Both NQ prices are recorded in quarter-point ticks.

Sum the 60 buy and sell counts. Buy if `nq_delta = nq_buy − nq_sell` is negative. This gives the primary flag `d`. Both rules abstain on their respective ties. Keep zero flags in the sample so the other policies can still act.

The original study examined signed ES volume. NQ may experience different demand. The source also leaves some NQ volume unclassified. This happened on 13 of 930 evaluation dates. Allocating the residual entirely to the opposite side could change the sign on January 4, 2021, October 25, 2023 and January 2, 2025. All three dates had positive observed delta and the primary rule abstained. Classification errors in the assigned volume remain unknown.

## How is the stop distance chosen?

Use the first ES observation from 01:30:00 through 01:30:09 Eastern on the current date. Apply the same quality assessment there. If the first observation fails, skip the date. The fields `s` and `mark` give the time and price in seconds from the current session's 18:00 origin and in quarter-point ticks.

Starting at midnight, record the last ES mark at or before every five-minute boundary through 01:25. Each mark may precede its boundary by up to nine seconds. Use all 18 pairs of `grid_s` and `grid_tick` fields. From the first observation through the decision, reject any gap over ten seconds, price jump over 0.5% or 180-second freeze. The same interruption rule covers the preceding closing hour. Neither check uses later trading to accept a record.

Let Q be the sum of the 17 squared changes in the grid prices. Scale 85 minutes of realized variation to the intended two-hour holding period, giving σ = √(120 Q / 85) ticks. The planned stop R is 1.5σ rounded up, with a twelve-tick minimum. For example, 17 changes of six ticks imply Q = 612 and R = 45 ticks. This assumes variance scales with elapsed time. A burst in trading around European openings or an interruption can make the realized risk larger.

## Coverage

| First exclusion or retained date | 2020 seed | 2021 through December 11, 2026 |
|---|---:|---:|
| Scheduled full dates | 235 | 1,482 |
| Current date in roll window | 20 | 116 |
| Missing current tape outside roll | 15 | 26 |
| Predecessor outside full calendar | 2 | 11 |
| Predecessor in roll window | 4 | 22 |
| Missing preceding tape | 4 | 5 |
| Missing or stale preceding endpoint | 0 | 2 |
| Preceding ES quality failed | 16 | 12 |
| Interrupted closing hour | 13 | 0 |
| Missing NQ file | 0 | 7 |
| Incomplete NQ hour | 0 | 2 |
| Estimated NQ classification | 0 | 126 |
| No timely decision mark | 0 | 6 |
| Current ES quality failed | 7 | 116 |
| Missing or late grid observation | 0 | 2 |
| Interrupted grid history | 7 | 99 |
| **Retained dates** | **147** | **930** |

The last eligible decision was April 30, 2026, using April 29 volume. The source switches to estimated classification on April 30. All later scheduled dates remain in the account calendar. Every retained evaluation record passed the external minute comparison at all three ES endpoints. Agreement on price cannot verify actual quote availability or fills.

| Evaluation decisions | ES declined | ES flat or higher | Total |
|---|---:|---:|---:|
| NQ selling exceeded buying | 318 | 206 | **524** |
| NQ selling ≤ buying | 152 | 254 | **406** |
| **Total** | **470** | **460** | **930** |

The median R was 29 ticks across the 930 decisions and 31 among the 524 proposed primary entries. Of those 524, 503 had a planned stop and ordinary one-unit costs within $120 before account checks. Neither the risk cap nor the future price path determined which dates entered this table.

## Reproduction checks

The public `verify` routine reconstructs calendar adjacency, both flags, NQ totals and price agreement, all grid ages, Q, σ and R. Determining whether the preceding observations really were the last available requires the source files. The private replay independently located each timestamp and recomputed both signals and risk. It retained only previously published ES bars, the prior tape through the end reference, the 60 relevant NQ minutes and the current tape through the decision. All 1,077 rows matched exactly, including 19,386 grid observations and 64,620 minutes of classified volume.

Run `python -m unittest tests.test_m26_events` to check the clock boundaries, ties, interruption rules, missing and malformed volume, publication timing and altered public evidence.
