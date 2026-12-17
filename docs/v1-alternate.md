# SPY execution check on a second minute archive

**Four disputed targets reverse the result.** Holding the original 51 entries
fixed from January 3, 2023 through September 30, 2026, net profit of $1,134.74
becomes a loss of $1,152.21 on Alpaca SIP. All 51 paths were available and 47
gave identical net results. The other four trades also lost money on the
[three-second snapshots](v1-snapshot.md). They account for the four largest
absolute differences between matched snapshot and primary minute outcomes.

## What happened at the original exits?

All times are Eastern. Each trade used an eight-minute bracket. The extreme
is the low for the short and the high for the longs. Prices are dollars per
share. The last column includes the eight full minutes starting at entry and
the open at expiry.

| Date and entry | Side | Primary exit minute | Target | Primary extreme | Alpaca same minute | Alpaca entire hold |
|---|---|---|---:|---:|---:|---:|
| 2025-02-03 14:12 | Short | 14:12 | 595.80 | 592.66 | 599.24 | 599.24 |
| 2025-04-23 11:30 | Long | 11:32 | 542.62 | 544.03 | 538.185 | 539.04 |
| 2025-04-23 12:02 | Long | 12:04 | 542.47 | 545.13 | 537.41 | 537.4657 |
| 2025-04-23 12:08 | Long | 12:11 | 543.95 | 545.105 | 536.8952 | 536.8952 |

The two minute archives agree on the other four fields in every disputed
exit minute. On Alpaca none of the four targets was reached, even before
applying the [one-cent penetration requirement](v1-exits.md). All four
positions expired at a loss. The snapshot replay also exited each at expiry.

| Date and entry | Primary net | Alpaca net | Snapshot net |
|---|---:|---:|---:|
| 2025-02-03 14:12 | $341.74 | −$68.26 | −$63.26 |
| 2025-04-23 11:30 | $397.86 | −$22.13 | −$30.13 |
| 2025-04-23 12:02 | $567.86 | −$80.12 | −$93.12 |
| 2025-04-23 12:08 | $731.86 | −$77.12 | −$74.12 |
| **Four trades** | **$2,039.32** | **−$247.63** | **−$260.63** |

This comparison fixes entry times, direction, stop and target distances and
holding limits. It uses each feed's entry reference and the same costs for
100 shares. A longer hold can overlap another scheduled trade. For instance,
the April 23 12:02 position lasts until 12:10 on Alpaca, overlapping the
12:08 entry.

**Recomputing the decisions also produces a loss.** Keeping the annual models
fixed, the alternate replay recalculates signals and bracket distances, then
applies the trading restrictions. It selects 32 trades with net losses of
$1,408.63. Of these, 29 match the original date, decision time, side and exit
policy. This check was prompted by the snapshot discrepancies and reuses the
same market dates. Neither archive establishes which prices were executable.

## Coverage and independence

The [Alpaca SIP export](v1-bars.md#sources-and-cross-checks) supplies raw SPY
prices in dollars and whole-share volume. The primary archive switches to this
same file on April 10, 2026. The two later trades have identical net results
totaling −$108.26. Restricting the fixed comparison to the **49 entries through
April 9** gives $1,243.00 primary and −$1,043.95 Alpaca.

Of 315,922 shared usable minutes before the switch, 307 have a high or low
discrepancy of at least $1. The largest is $33.42. The largest open and close
differences are $0.10 and $0.1323 respectively. A second export from the
same vendor agrees exactly with the Alpaca file on all five fields across
290,550 overlapping minutes starting October 2, 2023. Those two exports
share a vendor and cannot independently establish a fill.

The [reader](../quant/v1_alternate.py) verifies the SHA-256 identity of the
single-symbol Parquet export because the rows lack ticker and adjustment
fields. It requires ordered, timezone-aware minute starts and converts to
New York time. It keeps each scheduled 390-minute XNYS date, stopping at
the first missing, duplicate or invalid bar. No prices are filled.

| Year | Full sessions | Source minutes | Usable minutes |
|---|---:|---:|---:|
| 2023 | 248 | 96,716 | 96,352 |
| 2024 | 249 | 97,110 | 97,110 |
| 2025 | 247 | 96,330 | 96,330 |
| 2026 through September | 187 | 72,930 | 72,930 |
| **Total** | **931** | **363,086** | **362,722** |

Only June 5, 2023 is incomplete. The 09:52–09:55 gap leaves 22 minutes
usable and excludes 364 subsequent bars. The archive begins January 3, 2023.
The saved-model rerun uses late 2022 primary bars to initialize its history.
The alternate archive alone would supply 20 preceding full dates by February 1.

## Reproduce locally

With the research and archive extras installed, use the private inputs
listed in [the source notes](v1-bars.md) and a completed V1 run. Choose a
fresh output directory.

```sh
.venv/bin/python -m unittest tests.test_v1_alternate
.venv/bin/python -m quant.v1_sensitivity artifacts/model1 --data data --out artifacts/v1-crosscheck
```

Compare `fixed-entries.csv` with `rescored.csv`. The first holds the original
decisions fixed. The second runs the saved annual models on the alternate
bars. The `time` field is the decision time, one minute before the scheduled
entry in the tables above. See `checks.json` for the summaries. Keep source
extracts private.
