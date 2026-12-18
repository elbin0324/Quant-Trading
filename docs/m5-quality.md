# Model 5 · ES feed and timing checks

The [quality check](../quant/m5_quality.py) applies the same rules at candidate
entries and regular training times. Each assessment ends at the requested ES
observation. A later gap can affect the [execution replay](m5-exits.md) without
changing eligibility at the signal. Keep the full scheduled calendar when
reporting account results, including days with no coverage or no eligible times.

## Session and contract checks

Use full [CMES and XNYS sessions](../quant/m2_sim.py) dated by the day the
futures session ends. The clock starts at 18:00 Eastern the previous day and
ends before 17:00. Through June 25, 2021 there is a 16:15–16:30 pause. [CME
removed it](https://www.cmegroup.com/notices/electronic-trading/2021/06/20210621.html)
on June 28. In the [ES minute archive](m3-volume.md), that is the first session
with more than ten observed minutes in that interval. The archive records at
least eleven on every full session in 2022–25.

The [snapshot series](m2-tape.md) and annual minute series omit contract IDs.
Different rollover dates can put their prices tens of points apart. Exclude
the Thursday through Wednesday preceding each nominal third Friday of March,
June, September and December, using calendar days 8 through 2 before that Friday.
This fixed window spans **136 of 1,733 scheduled dates** from January 2020
through December 11, 2026. It also applies where the actual expiration shifted
because of a holiday.

We inspected price discrepancies across the archive when designing this rule.
For each cash minute from 09:30 through 15:59, compare the annual close with
the last snapshot strictly before the boundary and at most six seconds old.
On 51 observed full dates the median absolute difference was at least five
points. Eleven had a flat ES feed throughout cash hours. The remaining 40 were
in the excluded calendar window. For example, snapshots were a median 52.50
points higher on December 11, 2023. These full-day statistics are retrospective
diagnostics. They never decide which instants qualify.

## Coverage at the time of a decision

The following counts cover every raw snapshot on the 1,668 observed full
dates, before any signal, publication or horizon requirement. The other 65
scheduled dates have no snapshot file. Each observation receives the first
applicable status. In-session roll dates take precedence over intraday checks.

| Status | Rule | All observations | 09:30–16:00 ET |
| --- | --- | ---: | ---: |
| roll | Excluded calendar window | 3,497,085 | 992,801 |
| closed | Outside a trading segment | 91,652 | 0 |
| stale | No ES price change for at least 30 seconds | 2,455,035 | 127,007 |
| warmup | Less than 20 minutes since a start or interruption | 1,081,718 | 67,922 |
| overlap | Fewer than 10 valid pairs in 15 minutes | 3,629 | 1,237 |
| divergent | Median absolute ES difference over 1.50 points | 9,812 | 8,583 |
| aligned | Passed local checks and the minute comparison | 36,541,452 | 11,146,487 |
| unverified | Passed local checks with no separate ES minute file | 2,094,380 | 611,189 |
| **Total** | | **45,774,763** | **12,955,226** |

Only **aligned** and **unverified** pass. The separate file exists on every
full date through July 31, 2026. Of 87 observed dates without that file, 80
have at least one passing instant. Retaining these dates preserves later
coverage while identifying the missing comparison. Missing an entire file
differs from having too few recent observations in an available file.

* Start a new warmup at the first sample of a segment, after a gap over ten
  seconds or an ES price jump over 0.5%, and when trading resumes after 180
  seconds without a price change.
* At second s, consider the latest 15 whole minutes ending by s minus two
  seconds. Pair their closes with snapshots as above. For the separate
  [one-second sample](m3-sources.md), a bar ending exactly at the boundary
  qualifies. The extra second stamps the time of availability.
* The [event panel](../quant/m5_panel.py) also skips decisions during the first
  two seconds of each minute. The detector reconstructs the preceding completed
  candle at the first new-minute observation. Actual publication times are
  unknown. The regular market grid calculates its own features from observations.
* The panel drops both detector returns anchored to the first evening sample,
  which can still show an old price. It discards the opening move when the first
  half hour of cash trading lacks timely endpoints, has a gap, jump or freeze,
  or spans zero range. The market model starts its session measure at or after
  18:01.

The comparison checks recent price agreement. Both sources could share
upstream errors. It cannot identify the actual contract, correct earlier
references around rolls, recover an intervening move or verify an executable
MES quote. The [partial seconds](m3-sources.md) also have selection limits.
Of 425,244 ES observations on 22 full dates, 310,567 passed on 19 dates.

## Replaying only what was available

Run the [synthetic checks](../tests/test_m5_quality.py) with the research
extra. The [prefix audit](../tools/m5_prefix.py) also requires the archive
extra, private source matrices and saved 2020–23 event and grid tables.

```sh
python -m unittest tests.test_m5_quality
python -m tools.m5_prefix
```

We chose February 6, 2020, November 18, 2021, February 16, 2022 and November
21, 2023 to exercise the open, a rejected opening measurement and three
16:15–16:30 periods after the schedule change. At 19 cutoffs the audit removes
later observations, unreleased ES and NQ minutes, later option slots and
unavailable release times. Replaying these shorter inputs reproduces the
detector history and quality decisions exactly. Earlier reference levels are
rebuilt from prior dates alone.

Separate per-observation checks matched the cleaned and market features for
all 180 candidate times. Of 173 usable times, 61 retained an opening
measurement and five lost one to the opening checks. All **345 saved event
rows** and **977 grid rows** at 493 distinct grid times matched the
corresponding reconstructed decision inputs. Each hold length counts as a
separate row. These checks use only feature columns and cannot establish when
a vendor first published or revised historical data.
